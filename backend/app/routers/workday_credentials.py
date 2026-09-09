from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from .. import crypto
from ..database import get_session
from ..models import WorkdayCredential
from ..schemas import WorkdayCredentialIn

router = APIRouter(prefix="/workday-credentials", tags=["workday-credentials"])


@router.get("")
def list_credentials(session: Session = Depends(get_session)):
    rows = session.exec(select(WorkdayCredential)).all()
    # Never return the password, even encrypted -- no client needs it.
    return [
        {"id": r.id, "company_name": r.company_name, "username": r.username}
        for r in rows
    ]


@router.post("")
def add_credential(data: WorkdayCredentialIn, session: Session = Depends(get_session)):
    row = WorkdayCredential(
        company_name=data.company_name,
        username=data.username,
        password_encrypted=crypto.encrypt(data.password),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return {"id": row.id, "company_name": row.company_name, "username": row.username}


@router.delete("/{credential_id}")
def delete_credential(credential_id: int, session: Session = Depends(get_session)):
    row = session.get(WorkdayCredential, credential_id)
    if not row:
        raise HTTPException(404, "Credential not found")
    session.delete(row)
    session.commit()
    return {"ok": True}
