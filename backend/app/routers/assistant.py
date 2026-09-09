from anthropic import AnthropicError
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, func, select

from .. import claude_service
from ..database import get_session
from ..models import Application, ApplicationStatus, Job, Profile
from ..schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/assistant", tags=["assistant"])


def _build_context(session: Session) -> str:
    profile = session.exec(select(Profile)).first()
    total_jobs = session.exec(select(func.count()).select_from(Job)).one()
    by_status = {}
    for status, count in session.exec(
        select(Application.status, func.count()).group_by(Application.status)
    ).all():
        by_status[status.value if hasattr(status, "value") else status] = count

    lines = [f"Total jobs tracked: {total_jobs}", f"Applications by status: {by_status}"]
    if profile:
        lines.append(f"Candidate: {profile.full_name}, location: {profile.location or 'unspecified'}")
    else:
        lines.append("No profile has been set up yet.")
    return "\n".join(lines)


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, session: Session = Depends(get_session)):
    context = _build_context(session)
    try:
        reply = claude_service.chat(req.message, context)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    except AnthropicError as exc:
        raise HTTPException(502, f"Claude API error: {exc}") from exc
    return {"reply": reply}
