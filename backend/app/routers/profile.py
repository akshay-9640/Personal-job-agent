import json

from anthropic import AnthropicError
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlmodel import Session, select

from .. import claude_service, resume_parser
from ..database import get_session
from ..models import Job, Profile
from ..schemas import ProfileIn
from .jobs import _score_new_application

router = APIRouter(prefix="/profile", tags=["profile"])

# What an application form will actually need from the person. If any of
# these are blank we don't guess -- we ask, with the reason why.
_REQUIRED_DETAILS = [
    ("email", "Email address", "Every application form asks for it."),
    ("phone", "Phone number", "Most ATS forms mark it required."),
    ("location", "Current location", "Forms ask for city/country; also used for job matching."),
    ("standard_answers", "Work authorization & sponsorship", "ATS forms always ask -- we never guess these on your behalf."),
    ("preferred_countries", "Where you want to work", "Filters the job boards to countries you'd actually take a job in."),
]


def _missing_details(profile: Profile | None) -> list[dict]:
    if not profile:
        return [{"field": f, "label": l, "why": w} for f, l, w in _REQUIRED_DETAILS]
    missing = []
    for field, label, why in _REQUIRED_DETAILS:
        value = getattr(profile, field, "")
        if field == "preferred_countries":
            value = "" if value in ("", "[]") else value
        if not (value or "").strip():
            missing.append({"field": field, "label": label, "why": why})
    return missing


def _rescore_all(session: Session, background_tasks: BackgroundTasks) -> None:
    # A changed resume changes every match score, so re-score the whole
    # pipeline automatically rather than leaving stale numbers around.
    for job_id in session.exec(select(Job.id)).all():
        background_tasks.add_task(_score_new_application, job_id)


@router.get("", response_model=Profile | None)
def get_profile(session: Session = Depends(get_session)):
    return session.exec(select(Profile)).first()


@router.get("/completeness")
def get_completeness(session: Session = Depends(get_session)):
    profile = session.exec(select(Profile)).first()
    return {"has_profile": profile is not None, "missing": _missing_details(profile)}


@router.put("", response_model=Profile)
def upsert_profile(data: ProfileIn, background_tasks: BackgroundTasks, session: Session = Depends(get_session)):
    values = data.model_dump()
    values["preferred_countries"] = json.dumps(values["preferred_countries"])
    existing = session.exec(select(Profile)).first()
    if existing:
        for k, v in values.items():
            setattr(existing, k, v)
        profile = existing
    else:
        profile = Profile(**values)
    session.add(profile)
    session.commit()
    session.refresh(profile)
    _rescore_all(session, background_tasks)
    return profile


@router.post("/resume")
async def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    """Upload a PDF/DOCX/TXT resume: extracts the text, has Claude pull out
    contact details + target titles, saves what it found (merging over any
    existing profile), and returns the list of details still needed."""
    data = await file.read()
    text = resume_parser.extract_text(file.filename or "", data)
    if not text:
        raise HTTPException(400, "Couldn't read any text from that file. Try a PDF, DOCX, or TXT.")
    try:
        extracted = claude_service.extract_profile_from_resume(text)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    except AnthropicError as exc:
        raise HTTPException(502, f"Claude API error: {exc}") from exc

    found = {
        k: (extracted.get(k) or "").strip()
        for k in ("full_name", "email", "phone", "linkedin_url", "location", "target_titles")
    }
    existing = session.exec(select(Profile)).first()
    if existing:
        for k, v in found.items():
            if v:  # only overwrite with something real; never blank out a field the user typed
                setattr(existing, k, v)
        existing.base_resume_text = text
        profile = existing
    else:
        profile = Profile(base_resume_text=text, **found)
    session.add(profile)
    session.commit()
    session.refresh(profile)
    _rescore_all(session, background_tasks)

    return {
        "profile": profile,
        "found": [k for k, v in found.items() if v],
        "missing": _missing_details(profile),
        "resume_chars": len(text),
    }
