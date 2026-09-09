from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..database import get_session
from ..models import Contact
from ..schemas import ContactIn

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.get("", response_model=list[Contact])
def list_contacts(session: Session = Depends(get_session)):
    return session.exec(select(Contact).order_by(Contact.created_at.desc())).all()


@router.post("", response_model=Contact)
def add_contact(data: ContactIn, session: Session = Depends(get_session)):
    contact = Contact(**data.model_dump())
    session.add(contact)
    session.commit()
    session.refresh(contact)
    return contact


@router.put("/{contact_id}", response_model=Contact)
def update_contact(contact_id: int, data: ContactIn, session: Session = Depends(get_session)):
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(404, "Contact not found")
    for k, v in data.model_dump().items():
        setattr(contact, k, v)
    session.add(contact)
    session.commit()
    session.refresh(contact)
    return contact


@router.delete("/{contact_id}")
def delete_contact(contact_id: int, session: Session = Depends(get_session)):
    contact = session.get(Contact, contact_id)
    if not contact:
        raise HTTPException(404, "Contact not found")
    session.delete(contact)
    session.commit()
    return {"ok": True}
