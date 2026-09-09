import json

from anthropic import AnthropicError
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlmodel import Session, select

from .. import claude_service
from ..automation import get_automation
from ..config import settings
from ..crypto import decrypt
from ..database import engine, get_session
from ..email_service import send_email
from ..models import (
    AppSettings,
    Application,
    ApplicationStatus,
    Job,
    Profile,
    WorkdayCredential,
)
from ..schemas import SubmitRequest

router = APIRouter(prefix="/applications", tags=["applications"])


def _get_application_and_job(job_id: int, session: Session) -> tuple[Application, Job]:
    job = session.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    application = session.exec(
        select(Application).where(Application.job_id == job_id)
    ).first()
    if not application:
        raise HTTPException(404, "Application not found for this job")
    return application, job


def _get_profile(session: Session) -> Profile:
    profile = session.exec(select(Profile)).first()
    if not profile:
        raise HTTPException(400, "Set up your profile first (PUT /profile)")
    return profile


@router.get("/{job_id}", response_model=Application)
def get_application(job_id: int, session: Session = Depends(get_session)):
    application, _ = _get_application_and_job(job_id, session)
    return application


# ---------------------------------------------------------------------------
# Tailor: draft -> tailoring (background) -> tailored | failed
# ---------------------------------------------------------------------------


@router.post("/{job_id}/tailor", response_model=Application)
async def tailor_application(
    job_id: int, background_tasks: BackgroundTasks, session: Session = Depends(get_session)
):
    """Score the match, then generate a tailored resume/cover letter/answers.
    Runs in the background so the request returns immediately; poll
    GET /applications/{id} (or refresh the job list) to see the result."""
    application, job = _get_application_and_job(job_id, session)
    _get_profile(session)  # fail fast, synchronously, if there's nothing to tailor from

    app_settings = session.get(AppSettings, 1)
    mode = app_settings.resume_optimization_mode if app_settings else "honest"

    application.status = ApplicationStatus.tailoring
    application.error_message = ""
    session.add(application)
    session.commit()
    session.refresh(application)

    background_tasks.add_task(_run_tailor, job_id, mode)
    return application


def _run_tailor(job_id: int, mode: str) -> None:
    with Session(engine, expire_on_commit=False) as session:
        application, job = _get_application_and_job(job_id, session)
        profile = session.exec(select(Profile)).first()
        automation = get_automation(job.ats)
        try:
            try:
                import asyncio

                detected_fields = asyncio.run(automation.detect_questions(job.url))
                questions = [
                    {"label": f.label, "kind": f.kind, "options": f.options}
                    for f in detected_fields
                    if f.kind in ("text", "textarea", "select")
                ]
            except Exception:  # noqa: BLE001 -- detection failing shouldn't block tailoring
                questions = []

            score = claude_service.score_match(profile, job)
            tailored = claude_service.tailor(profile, job, questions, mode=mode)

            application.match_score = score.get("score")
            application.match_notes = score.get("notes", "")
            application.tailored_resume_text = tailored.get("tailored_resume_text", "")
            application.tailored_cover_letter = tailored.get("tailored_cover_letter", "")
            application.tailored_answers_json = json.dumps(tailored.get("answers", {}))
            application.status = ApplicationStatus.tailored
        except (RuntimeError, AnthropicError) as exc:
            application.status = ApplicationStatus.failed
            application.error_message = str(exc)
        session.add(application)
        session.commit()


# ---------------------------------------------------------------------------
# Fill: tailored/filled -> filling (background) -> filled | failed
# ---------------------------------------------------------------------------


@router.post("/{job_id}/fill", response_model=Application)
async def fill_application(
    job_id: int, background_tasks: BackgroundTasks, session: Session = Depends(get_session)
):
    """Runs Playwright against the real job posting and fills the form.
    Never clicks submit -- see automation/base.py and settings.dry_run."""
    application, job = _get_application_and_job(job_id, session)
    _get_profile(session)

    if application.status not in (ApplicationStatus.tailored, ApplicationStatus.filled):
        raise HTTPException(400, "Tailor the application before filling it")

    application.status = ApplicationStatus.filling
    application.error_message = ""
    session.add(application)
    session.commit()
    session.refresh(application)

    background_tasks.add_task(_run_fill, job_id)
    return application


def _run_fill(job_id: int) -> None:
    import asyncio

    with Session(engine, expire_on_commit=False) as session:
        application, job = _get_application_and_job(job_id, session)
        profile = session.exec(select(Profile)).first()
        automation = get_automation(job.ats)
        answers = json.loads(application.tailored_answers_json)

        credentials = None
        if job.ats == "workday":
            cred = session.exec(
                select(WorkdayCredential).where(
                    WorkdayCredential.company_name.ilike(job.company)
                )
            ).first()
            if cred:
                credentials = {"username": cred.username, "password": decrypt(cred.password_encrypted)}

        try:
            result = asyncio.run(
                automation.fill(
                    job_url=job.url,
                    profile=profile,
                    tailored_answers=answers,
                    resume_file_path=profile.resume_file_path,
                    screenshot_dir=settings.screenshots_dir,
                    credentials=credentials,
                )
            )
            application.screenshot_path = result.screenshot_path
            application.fill_log = "\n".join(result.log)
            application.unanswered_required_json = json.dumps(result.unanswered_required)
            application.status = ApplicationStatus.filled

            app_settings = session.get(AppSettings, 1)
            if (
                app_settings
                and app_settings.email_notifications_enabled
                and result.unanswered_required
                and app_settings.notify_email
            ):
                try:
                    send_email(
                        app_settings,
                        app_settings.notify_email,
                        f"Action needed: {job.title} at {job.company}",
                        "These fields need your manual attention before you submit:\n\n"
                        + "\n".join(result.unanswered_required),
                    )
                except Exception:  # noqa: BLE001 -- notification failure shouldn't fail the fill
                    pass
        except Exception as exc:  # noqa: BLE001
            application.status = ApplicationStatus.failed
            application.error_message = str(exc)

        session.add(application)
        session.commit()


# ---------------------------------------------------------------------------
# Submit: filled -> submitting (background) -> submitted | failed
# ---------------------------------------------------------------------------


@router.post("/{job_id}/submit", response_model=Application)
async def submit_application(
    job_id: int,
    req: SubmitRequest,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
):
    """Actually clicks Submit on the job site. Gated three ways: the global
    ALLOW_REAL_SUBMIT setting, the application having been filled and
    reviewed already, and an explicit confirm=true in the request body."""
    if not settings.allow_real_submit:
        raise HTTPException(
            403,
            "Real submission is disabled (ALLOW_REAL_SUBMIT=false in .env). "
            "This is the default on purpose -- flip it only after you trust "
            "the fill quality.",
        )
    if not req.confirm:
        raise HTTPException(400, "Set confirm=true to actually submit")

    application, job = _get_application_and_job(job_id, session)
    if application.status != ApplicationStatus.filled:
        raise HTTPException(400, "Fill (and review the screenshot) before submitting")

    application.status = ApplicationStatus.submitting
    application.error_message = ""
    session.add(application)
    session.commit()
    session.refresh(application)

    background_tasks.add_task(_run_submit, job_id)
    return application


def _run_submit(job_id: int) -> None:
    import asyncio

    with Session(engine, expire_on_commit=False) as session:
        application, job = _get_application_and_job(job_id, session)
        automation = get_automation(job.ats)
        try:
            submitted = asyncio.run(automation.submit(job.url))
            application.status = (
                ApplicationStatus.submitted if submitted else ApplicationStatus.failed
            )
            if not submitted:
                application.error_message = "Automation reported submission did not succeed."
        except Exception as exc:  # noqa: BLE001
            application.status = ApplicationStatus.failed
            application.error_message = str(exc)
        session.add(application)
        session.commit()


@router.post("/{job_id}/reject", response_model=Application)
def reject_application(job_id: int, session: Session = Depends(get_session)):
    application, _ = _get_application_and_job(job_id, session)
    application.status = ApplicationStatus.rejected
    session.add(application)
    session.commit()
    session.refresh(application)
    return application


@router.post("/{job_id}/research")
def research_application(job_id: int, session: Session = Depends(get_session)):
    """Generates (and caches) a Claude company/role research brief for this job."""
    application, job = _get_application_and_job(job_id, session)
    try:
        brief = claude_service.research_company(job.company, job.job_description)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    except AnthropicError as exc:
        raise HTTPException(502, f"Claude API error: {exc}") from exc
    application.research_notes = brief
    session.add(application)
    session.commit()
    return {"research_notes": brief}
