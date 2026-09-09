import re

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from .. import crypto
from ..database import get_session
from ..email_service import send_email
from ..models import AppSettings
from ..schemas import AppSettingsIn, TestEmailRequest

router = APIRouter(prefix="/settings", tags=["settings"])


def _normalize_board_token(value: str) -> str:
    """Accept whatever the user pastes -- 'stripe',
    'https://boards.greenhouse.io/stripe', 'https://job-boards.greenhouse.io/stripe/jobs/123',
    or even the API URL -- and keep only the board slug."""
    value = (value or "").strip()
    match = re.search(r"greenhouse\.io/(?:v1/boards/)?([^/?#\s]+)", value)
    if match:
        return match.group(1)
    return value.strip("/").split("/")[0]


def _get_or_create(session: Session) -> AppSettings:
    existing = session.get(AppSettings, 1)
    if existing:
        return existing
    settings_row = AppSettings(id=1)
    session.add(settings_row)
    session.commit()
    session.refresh(settings_row)
    return settings_row


@router.get("")
def get_settings(session: Session = Depends(get_session)):
    row = _get_or_create(session)
    data = row.model_dump()
    data["smtp_password_set"] = bool(row.smtp_password_encrypted)
    del data["smtp_password_encrypted"]
    return data


@router.put("")
def update_settings(data: AppSettingsIn, session: Session = Depends(get_session)):
    row = _get_or_create(session)
    updates = data.model_dump()
    updates["greenhouse_board_token"] = _normalize_board_token(updates["greenhouse_board_token"])
    incoming_password = updates.pop("smtp_password")
    for k, v in updates.items():
        setattr(row, k, v)
    if incoming_password:  # "" means "leave the stored password alone"
        row.smtp_password_encrypted = crypto.encrypt(incoming_password)
    session.add(row)
    session.commit()
    session.refresh(row)
    response = row.model_dump()
    response["smtp_password_set"] = bool(row.smtp_password_encrypted)
    del response["smtp_password_encrypted"]
    return response


@router.post("/test-email")
def send_test_email(req: TestEmailRequest, session: Session = Depends(get_session)):
    row = _get_or_create(session)
    try:
        send_email(row, req.to, "Personal Job Agent test email", "This is a test notification.")
    except Exception as exc:  # noqa: BLE001 -- surface SMTP errors verbatim to the UI
        raise HTTPException(502, f"Failed to send: {exc}") from exc
    return {"sent": True}
