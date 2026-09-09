import hashlib
import re
from html import unescape
from typing import Optional

from anthropic import AnthropicError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlmodel import Session, or_, select

from .. import claude_service, greenhouse_client
from ..database import engine, get_session
from ..models import Application, ApplicationStatus, AppSettings, Job, Profile
from ..schemas import GreenhouseBulkImportRequest, GreenhouseImportRequest, JobIn

router = APIRouter(prefix="/jobs", tags=["jobs"])

# (board token, resume fingerprint) -> {greenhouse_job_id: {"country", "fit"}}
_rank_cache: dict[tuple[str, str], dict[int, dict]] = {}


@router.get("", response_model=list[Job])
def list_jobs(q: Optional[str] = None, session: Session = Depends(get_session)):
    query = select(Job)
    if q:
        pattern = f"%{q}%"
        query = query.where(
            or_(
                Job.title.ilike(pattern),
                Job.company.ilike(pattern),
                Job.job_description.ilike(pattern),
            )
        )
    return session.exec(query.order_by(Job.created_at.desc())).all()


@router.post("", response_model=Job)
def add_job(data: JobIn, background_tasks: BackgroundTasks, session: Session = Depends(get_session)):
    job = Job(**data.model_dump())
    session.add(job)
    session.commit()
    session.refresh(job)
    # Every new job starts an Application in draft state.
    session.add(Application(job_id=job.id, status=ApplicationStatus.draft))
    session.commit()
    # Score it automatically (cheap/fast model) so match % is visible without
    # a manual click -- the expensive tailor step stays a deliberate action.
    background_tasks.add_task(_score_new_application, job.id)
    return job


@router.delete("/{job_id}")
def delete_job(job_id: int, session: Session = Depends(get_session)):
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    app_ = session.exec(select(Application).where(Application.job_id == job_id)).first()
    if app_:
        session.delete(app_)
    session.delete(job)
    session.commit()
    return {"ok": True}


def _board_token(session: Session) -> str:
    app_settings = session.get(AppSettings, 1)
    token = app_settings.greenhouse_board_token if app_settings else ""
    if not token:
        raise HTTPException(400, "Set a Greenhouse board token in Settings first")
    return token


@router.get("/greenhouse/board-jobs")
async def greenhouse_board_jobs(session: Session = Depends(get_session)):
    """Lists open postings from the configured Greenhouse board and, when a
    profile exists, ranks every one of them against the resume in a single
    fast-model call (country + title-fit) so the feed can be filtered."""
    token = _board_token(session)
    try:
        raw = await greenhouse_client.list_board_jobs(token)
    except Exception as exc:  # noqa: BLE001 -- surface the real error to the UI
        raise HTTPException(502, f"Could not reach Greenhouse board '{token}': {exc}") from exc

    imported_urls = set(session.exec(select(Job.url)).all())
    jobs = [
        {
            "greenhouse_job_id": j["id"],
            "title": j["title"],
            "location": (j.get("location") or {}).get("name", ""),
            "absolute_url": j["absolute_url"],
            "already_imported": j["absolute_url"] in imported_urls,
            "country": None,
            "fit": None,
        }
        for j in raw
    ]

    profile = session.exec(select(Profile)).first()
    ranked = False
    rank_error = ""
    if profile and jobs:
        # Cache per (board, resume fingerprint): a title's fit only changes
        # when the resume does, so on reload we rank just the new postings.
        fingerprint = hashlib.sha1(f"{profile.base_resume_text}|{profile.target_titles}".encode()).hexdigest()
        cache = _rank_cache.setdefault((token, fingerprint), {})
        todo = [j for j in jobs if j["greenhouse_job_id"] not in cache]
        if todo:
            ranking, errors = await claude_service.rank_board_jobs(profile, todo)
            cache.update(ranking)
            if not errors:
                # Anything the model skipped in a *successful* batch is
                # remembered as unranked, so it isn't re-sent on every reload.
                for j in todo:
                    cache.setdefault(j["greenhouse_job_id"], {"country": None, "fit": None})
            if errors:
                rank_error = f"{len(errors)} ranking batch(es) failed: {errors[0][:200]}"
        for j in jobs:
            r = cache.get(j["greenhouse_job_id"])
            if r:
                j["country"], j["fit"] = r["country"], r["fit"]
        ranked = any(j["fit"] is not None for j in jobs)

    return {
        "board": token,
        "ranked": ranked,
        "rank_error": rank_error,
        "profile_name": profile.full_name if profile else None,
        "jobs": jobs,
    }


async def _import_one(token: str, greenhouse_job_id: int, session: Session) -> Job | None:
    """Returns the new Job, or None if that posting was already imported."""
    detail = await greenhouse_client.get_board_job(token, greenhouse_job_id)
    url = detail["absolute_url"]
    if session.exec(select(Job).where(Job.url == url)).first():
        return None
    # The whole board belongs to one company (identified by the token) --
    # Greenhouse's job payload doesn't repeat the company name per posting.
    job = Job(
        company=token.replace("-", " ").title(),
        title=detail["title"],
        url=url,
        ats="greenhouse",
        job_description=_html_to_text(detail.get("content", "")),
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    session.add(Application(job_id=job.id, status=ApplicationStatus.draft))
    session.commit()
    return job


@router.post("/greenhouse/import", response_model=Job)
async def greenhouse_import(
    req: GreenhouseImportRequest, background_tasks: BackgroundTasks, session: Session = Depends(get_session)
):
    token = _board_token(session)
    try:
        job = await _import_one(token, req.greenhouse_job_id, session)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Could not fetch job {req.greenhouse_job_id}: {exc}") from exc
    if job is None:
        raise HTTPException(409, "That posting is already in your jobs")
    background_tasks.add_task(_score_new_application, job.id)
    return job


@router.post("/greenhouse/import-bulk")
async def greenhouse_import_bulk(
    req: GreenhouseBulkImportRequest, background_tasks: BackgroundTasks, session: Session = Depends(get_session)
):
    """Import everything currently shown in the filtered feed in one go.
    Each new job is auto-scored in the background like a single import."""
    token = _board_token(session)
    imported, skipped, failed = 0, 0, 0
    for gh_id in req.greenhouse_job_ids:
        try:
            job = await _import_one(token, gh_id, session)
        except Exception:  # noqa: BLE001 -- one bad posting shouldn't abort the batch
            failed += 1
            continue
        if job is None:
            skipped += 1
            continue
        imported += 1
        background_tasks.add_task(_score_new_application, job.id)
    return {"imported": imported, "skipped_already_imported": skipped, "failed": failed}


def _html_to_text(html_content: str) -> str:
    """Greenhouse job descriptions come back as HTML-*escaped* HTML
    (`&lt;h2&gt;...`), so entities must be decoded before tags can be
    stripped. Claude works better (and cheaper, token-wise) on plain text,
    and it's what should show up anywhere this gets displayed/searched."""
    text = unescape(html_content)
    text = re.sub(r"<li[^>]*>", "\n- ", text, flags=re.I)
    text = re.sub(r"<(br|/p|/div|/h[1-6])\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = unescape(text)  # second pass: `&amp;nbsp;` -> `&nbsp;` -> space
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _score_new_application(job_id: int) -> None:
    """Runs automatically after a job is added/imported -- cheap/fast-model
    match scoring only, so a % is visible immediately without the user
    taking any action. The expensive tailor (resume/cover letter rewrite)
    stays a separate, deliberate step."""
    with Session(engine, expire_on_commit=False) as session:
        job = session.get(Job, job_id)
        application = session.exec(select(Application).where(Application.job_id == job_id)).first()
        profile = session.exec(select(Profile)).first()
        if not job or not application:
            return
        if not profile:
            application.match_notes = "Set up your Profile to enable automatic match scoring."
            session.add(application)
            session.commit()
            return
        try:
            score = claude_service.score_match(profile, job)
            application.match_score = score.get("score")
            application.match_notes = score.get("notes", "")
        except (RuntimeError, AnthropicError) as exc:
            application.match_notes = f"Auto-scoring failed: {exc}"
        session.add(application)
        session.commit()
