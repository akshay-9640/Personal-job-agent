"""Database tables.

One Profile (you). Many Jobs (postings you're considering). Each Job has
at most one Application, which moves through a small state machine:

    draft -> tailoring -> tailored -> filling -> filled -> submitting -> submitted
                                                                      \\-> rejected
    (any step) -> failed

tailoring/filling/submitting are transient "AI is working on this right
now" states set immediately when a background task starts, so the
dashboard/tracker can show a live in-progress count without a job queue.
"""
from datetime import datetime
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


class ApplicationStatus(str, Enum):
    draft = "draft"              # job saved, not tailored yet
    tailoring = "tailoring"      # Claude is scoring/drafting right now
    tailored = "tailored"        # Claude has generated a resume/answers draft
    filling = "filling"          # Playwright is filling the form right now
    filled = "filled"            # Playwright has filled the form (dry run) + screenshotted
    submitting = "submitting"    # real submit is running right now
    submitted = "submitted"      # actually submitted on the job site
    rejected = "rejected"        # you decided to skip this one
    failed = "failed"            # a background step raised; see error_message


class Profile(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    full_name: str
    email: str
    phone: str = ""
    linkedin_url: str = ""
    location: str = ""
    # Free-text base resume (plain text or markdown). The tailoring step
    # rewrites/emphasizes from this -- it never invents experience that
    # isn't already in here.
    base_resume_text: str
    # Answers you're comfortable reusing across applications, e.g. work
    # authorization status. Stored as free text; the tailoring prompt is
    # instructed to use these verbatim rather than guessing.
    standard_answers: str = ""
    resume_file_path: str = ""  # path to a PDF/DOCX to actually upload, if any

    # Job-search preferences -- drive the Greenhouse feed filters/ranking.
    preferred_countries: str = "[]"  # JSON list, e.g. ["United States", "India"]
    remote_ok: bool = True
    target_titles: str = ""          # comma-separated, e.g. "Backend Engineer, Platform Engineer"


class Job(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company: str
    title: str
    url: str  # boards.greenhouse.io/... posting URL
    ats: str = "greenhouse"  # which automation module handles this
    job_description: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Application(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: int = Field(foreign_key="job.id")
    status: ApplicationStatus = ApplicationStatus.draft

    match_score: Optional[int] = None       # 0-100, from the fast model
    match_notes: str = ""

    tailored_resume_text: str = ""
    tailored_cover_letter: str = ""
    tailored_answers_json: str = "{}"       # {"question text": "answer"}

    research_notes: str = ""                # Claude-generated company/role research brief
    error_message: str = ""                 # set when a background step fails
    unanswered_required_json: str = "[]"    # required fields the fill step couldn't confidently fill

    screenshot_path: str = ""
    fill_log: str = ""                      # human-readable log of what was filled/skipped

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class AppSettings(SQLModel, table=True):
    """Singleton row (id is always 1), same pattern as Profile."""
    id: Optional[int] = Field(default=1, primary_key=True)

    # "honest" (default): re-emphasize/rephrase base resume only.
    # "aggressive": may reasonably infer adjacent/transferable skills, but
    # still never fabricate employers/dates/degrees. See claude_service.py.
    resume_optimization_mode: str = "honest"

    # Public Greenhouse job-board token, e.g. "acme" for
    # https://boards.greenhouse.io/acme -- no API key needed, it's a
    # public read-only board API.
    greenhouse_board_token: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password_encrypted: str = ""
    notify_email: str = ""
    email_notifications_enabled: bool = False

    portfolio_public: bool = False
    portfolio_slug: str = ""


class WorkdayCredential(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company_name: str  # matched case-insensitively against Job.company
    username: str
    password_encrypted: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Contact(SQLModel, table=True):
    """A networking contact / potential referral."""
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    company: str = ""
    role_title: str = ""
    linkedin_url: str = ""
    email: str = ""
    relationship: str = ""  # e.g. "former colleague", "recruiter", "alum"
    status: str = "not_contacted"  # not_contacted / reached_out / replied / referred
    notes: str = ""
    job_id: Optional[int] = Field(default=None, foreign_key="job.id")
    created_at: datetime = Field(default_factory=datetime.utcnow)
