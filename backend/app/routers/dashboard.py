from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from ..database import get_session
from ..models import Application, ApplicationStatus, Job

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_IN_PROGRESS = (
    ApplicationStatus.tailoring,
    ApplicationStatus.filling,
    ApplicationStatus.submitting,
)


@router.get("/stats")
def get_stats(session: Session = Depends(get_session)):
    total_jobs = session.exec(select(func.count()).select_from(Job)).one()

    by_status = {s.value: 0 for s in ApplicationStatus}
    for status, count in session.exec(
        select(Application.status, func.count()).group_by(Application.status)
    ).all():
        by_status[status.value if hasattr(status, "value") else status] = count

    in_progress = sum(by_status.get(s.value, 0) for s in _IN_PROGRESS)

    scores = session.exec(
        select(Application.match_score).where(Application.match_score.is_not(None))
    ).all()
    avg_match_score = round(sum(scores) / len(scores), 1) if scores else None

    week_ago = datetime.utcnow() - timedelta(days=7)
    submitted_this_week = session.exec(
        select(func.count())
        .select_from(Application)
        .where(Application.status == ApplicationStatus.submitted)
        .where(Application.updated_at >= week_ago)
    ).one()

    return {
        "total_jobs": total_jobs,
        "by_status": by_status,
        "in_progress": in_progress,
        "avg_match_score": avg_match_score,
        "submitted_this_week": submitted_this_week,
    }
