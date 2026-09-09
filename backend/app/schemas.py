"""Request/response shapes, kept separate from the DB models so the API
contract doesn't accidentally change every time a table column does."""
from typing import Optional

from pydantic import BaseModel


class ProfileIn(BaseModel):
    full_name: str
    email: str
    phone: str = ""
    linkedin_url: str = ""
    location: str = ""
    base_resume_text: str
    standard_answers: str = ""
    resume_file_path: str = ""
    preferred_countries: list[str] = []
    remote_ok: bool = True
    target_titles: str = ""


class GreenhouseBulkImportRequest(BaseModel):
    greenhouse_job_ids: list[int]


class JobIn(BaseModel):
    company: str
    title: str
    url: str
    ats: str = "greenhouse"
    job_description: str


class TailorResult(BaseModel):
    match_score: int
    match_notes: str
    tailored_resume_text: str
    tailored_cover_letter: str
    tailored_answers: dict


class SubmitRequest(BaseModel):
    confirm: bool = False  # must be explicitly true; a second, human click


class AppSettingsIn(BaseModel):
    resume_optimization_mode: str = "honest"  # "honest" | "aggressive"
    greenhouse_board_token: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""  # write-only; "" on PUT leaves the stored password unchanged
    notify_email: str = ""
    email_notifications_enabled: bool = False
    portfolio_public: bool = False
    portfolio_slug: str = ""


class TestEmailRequest(BaseModel):
    to: str


class WorkdayCredentialIn(BaseModel):
    company_name: str
    username: str
    password: str


class ContactIn(BaseModel):
    name: str
    company: str = ""
    role_title: str = ""
    linkedin_url: str = ""
    email: str = ""
    relationship: str = ""
    status: str = "not_contacted"
    notes: str = ""
    job_id: Optional[int] = None


class GreenhouseImportRequest(BaseModel):
    greenhouse_job_id: int


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
