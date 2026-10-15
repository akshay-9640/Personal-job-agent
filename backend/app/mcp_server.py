"""MCP server: drive the job agent from Claude Desktop, Claude Code or any MCP client.

Two ways to connect:
  - Local (stdio), from the backend/ directory:   python -m app.mcp_server
  - Hosted (Streamable HTTP) at https://<your-host>/mcp with
    "Authorization: Bearer <MCP_TOKEN>". Disabled unless MCP_TOKEN is set.

The tools call the same router functions the dashboard uses, so behavior
matches the UI. Deliberately NOT exposed: filling or submitting forms (they
drive a real browser against real employers), stored credentials, settings,
email, and deletes. Those stay human-only in the dashboard.
"""
from __future__ import annotations

import hmac
import json
from typing import Literal, TypedDict

import anyio
from anthropic import AnthropicError
from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlmodel import Session, select

from .config import settings
from .database import engine, init_db
from .models import Application, ApplicationStatus, AppSettings, Contact, Job, Profile
from .routers import applications as applications_router
from .routers import dashboard as dashboard_router
from .routers import jobs as jobs_router

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
# Calls Claude (costs a little) and may open the posting page to read its questions.
AI = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)

ATS = Literal["greenhouse", "lever", "workday"]

mcp = MCPServer(
    name="job-agent",
    title="Personal Job Agent",
    version="1.0.0",
    instructions=(
        "Tools for one person's job search: their saved jobs, application pipeline, AI match "
        "scores and tailored application drafts. Typical flow: list_jobs or add_job, then "
        "tailor_application, then get_application to read the draft. Tailoring never invents "
        "experience; it only re-emphasizes the user's own resume. Filling and submitting real "
        "application forms is not available here: the user does that from the dashboard."
    ),
)


class JobSummary(TypedDict):
    job_id: int
    company: str
    title: str
    ats: str
    url: str
    status: str
    match_score: int | None
    added: str


class ApplicationDraft(TypedDict):
    job_id: int
    company: str
    title: str
    status: str
    match_score: int | None
    match_notes: str
    tailored_resume: str
    cover_letter: str
    answers: dict
    unanswered_required_fields: list
    research_notes: str
    error: str


class PipelineStats(TypedDict):
    total_jobs: int
    by_status: dict
    in_progress: int
    avg_match_score: float | None
    submitted_this_week: int


class ProfileInfo(TypedDict):
    full_name: str
    location: str
    target_titles: str
    preferred_countries: list
    remote_ok: bool
    resume_words: int
    has_resume_file: bool


class ContactRow(TypedDict):
    contact_id: int
    name: str
    company: str
    role: str
    relationship: str
    status: str
    notes: str


class Research(TypedDict):
    research_notes: str


def _session() -> Session:
    return Session(engine, expire_on_commit=False)


def _http_to_tool_error(exc: HTTPException) -> ToolError:
    return ToolError(str(exc.detail))


def _summary(job: Job, app_: Application | None) -> JobSummary:
    status = app_.status.value if app_ and hasattr(app_.status, "value") else (app_.status if app_ else "draft")
    return {"job_id": job.id, "company": job.company, "title": job.title, "ats": job.ats, "url": job.url,
            "status": status, "match_score": app_.match_score if app_ else None,
            "added": job.created_at.date().isoformat()}


def _draft(job_id: int) -> ApplicationDraft:
    with _session() as s:
        try:
            app_, job = applications_router._get_application_and_job(job_id, s)
        except HTTPException as exc:
            raise _http_to_tool_error(exc) from None
        return {
            "job_id": job.id, "company": job.company, "title": job.title,
            "status": app_.status.value if hasattr(app_.status, "value") else app_.status,
            "match_score": app_.match_score, "match_notes": app_.match_notes,
            "tailored_resume": app_.tailored_resume_text, "cover_letter": app_.tailored_cover_letter,
            "answers": json.loads(app_.tailored_answers_json or "{}"),
            "unanswered_required_fields": json.loads(app_.unanswered_required_json or "[]"),
            "research_notes": app_.research_notes, "error": app_.error_message,
        }


# ------------------------------------------------------------------ read tools

@mcp.tool(title="Pipeline overview", annotations=READ)
def pipeline_overview() -> PipelineStats:
    """Counts of saved jobs and applications by status, average match score, and how many
    were submitted in the last 7 days."""
    with _session() as s:
        return dashboard_router.get_stats(s)


@mcp.tool(title="List jobs", annotations=READ)
def list_jobs(search: str | None = None, status: str | None = None, min_score: int | None = None,
              limit: int = 25) -> list[JobSummary]:
    """Saved jobs with their application status and match score, newest first.

    Args:
        search: Text to match in the company, title or description.
        status: Only this status: draft, tailoring, tailored, filling, filled, submitted, rejected or failed.
        min_score: Only jobs whose match score is at least this (0-100).
        limit: Maximum rows to return (1-100).
    """
    if status and status not in {s.value for s in ApplicationStatus}:
        raise ToolError(f"Unknown status {status!r}.")
    limit = max(1, min(limit, 100))
    with _session() as s:
        jobs = jobs_router.list_jobs(search, s)
        apps = {a.job_id: a for a in s.exec(select(Application)).all()}
    rows = [_summary(j, apps.get(j.id)) for j in jobs]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if min_score is not None:
        rows = [r for r in rows if (r["match_score"] or 0) >= min_score]
    return rows[:limit]


@mcp.tool(title="Get application draft", annotations=READ)
def get_application(job_id: int) -> ApplicationDraft:
    """Everything prepared for one job: match score and reasoning, tailored resume, cover
    letter, answers to the posting's questions, required fields still needing the user,
    and the company research brief if one was generated.

    Args:
        job_id: The job's id from list_jobs.
    """
    return _draft(job_id)


@mcp.tool(title="Profile summary", annotations=READ)
def profile_summary() -> ProfileInfo:
    """The user's profile basics and job preferences (not the full resume text)."""
    with _session() as s:
        p = s.exec(select(Profile)).first()
        if not p:
            raise ToolError("No profile yet. The user needs to set one up in the dashboard first.")
        return {"full_name": p.full_name, "location": p.location, "target_titles": p.target_titles,
                "preferred_countries": json.loads(p.preferred_countries or "[]"), "remote_ok": p.remote_ok,
                "resume_words": len(p.base_resume_text.split()), "has_resume_file": bool(p.resume_file_path)}


@mcp.tool(title="List networking contacts", annotations=READ)
def list_contacts(company: str | None = None) -> list[ContactRow]:
    """Networking contacts, optionally only at one company.

    Args:
        company: Company name to filter by (case-insensitive).
    """
    with _session() as s:
        contacts = s.exec(select(Contact)).all()
    rows = [{"contact_id": c.id, "name": c.name, "company": c.company, "role": c.role_title, "relationship": c.relationship,
             "status": c.status, "notes": c.notes} for c in contacts]
    return [r for r in rows if not company or r["company"].lower() == company.lower()]


# ------------------------------------------------------------------ write tools

@mcp.tool(title="Add a job", annotations=WRITE)
async def add_job(company: str, title: str, url: str, job_description: str, ats: ATS = "greenhouse") -> JobSummary:
    """Save a job posting and score how well it matches the user's resume (fast model).

    Args:
        company: Employer name.
        title: Job title.
        url: The posting URL on the employer's ATS (Greenhouse, Lever or Workday).
        job_description: The full job description text.
        ats: Which applicant tracking system hosts the posting.
    """
    if not url.startswith(("https://", "http://")):
        raise ToolError("url must be a full http(s) link to the posting.")
    with _session() as s:
        job = Job(company=company.strip(), title=title.strip(), url=url.strip(), ats=ats,
                  job_description=job_description.strip())
        s.add(job)
        s.commit()
        s.refresh(job)
        s.add(Application(job_id=job.id, status=ApplicationStatus.draft))
        s.commit()
        job_id = job.id
    await anyio.to_thread.run_sync(jobs_router._score_new_application, job_id)
    with _session() as s:
        job = s.get(Job, job_id)
        app_ = s.exec(select(Application).where(Application.job_id == job_id)).first()
        return _summary(job, app_)


@mcp.tool(title="Add a networking contact", annotations=WRITE)
def add_contact(name: str, company: str = "", role_title: str = "", relationship: str = "", notes: str = "") -> ContactRow:
    """Save a person to reach out to about a role.

    Args:
        name: Contact's name.
        company: Where they work.
        role_title: Their role.
        relationship: How the user knows them, e.g. "former colleague" or "recruiter".
        notes: Anything worth remembering.
    """
    with _session() as s:
        c = Contact(name=name.strip(), company=company, role_title=role_title, relationship=relationship, notes=notes)
        s.add(c)
        s.commit()
        s.refresh(c)
        return {"contact_id": c.id, "name": c.name, "company": c.company, "role": c.role_title,
                "relationship": c.relationship, "status": c.status, "notes": c.notes}


# ------------------------------------------------------------------ AI tools

@mcp.tool(title="Tailor an application", annotations=AI)
async def tailor_application(job_id: int) -> ApplicationDraft:
    """Score the match and draft a tailored resume, cover letter and answers for one job,
    using only facts from the user's own resume. Takes up to a minute.

    Args:
        job_id: The job's id from list_jobs.
    """
    with _session() as s:
        try:
            app_, _ = applications_router._get_application_and_job(job_id, s)
            applications_router._get_profile(s)
        except HTTPException as exc:
            raise _http_to_tool_error(exc) from None
        app_settings = s.get(AppSettings, 1)
        mode = app_settings.resume_optimization_mode if app_settings else "honest"
        app_.status = ApplicationStatus.tailoring
        app_.error_message = ""
        s.add(app_)
        s.commit()
    # _run_tailor manages its own event loop for the page-question scan, so it runs in a thread.
    await anyio.to_thread.run_sync(applications_router._run_tailor, job_id, mode)
    draft = _draft(job_id)
    if draft["status"] == "failed":
        raise ToolError(f"Tailoring failed: {draft['error']}")
    return draft


@mcp.tool(title="Research the company", annotations=AI)
async def research_company(job_id: int) -> Research:
    """Generate (and save) a short research brief on the company and role for one job.

    Args:
        job_id: The job's id from list_jobs.
    """
    def run():
        with _session() as s:
            return applications_router.research_application(job_id, s)
    try:
        return await anyio.to_thread.run_sync(run)
    except HTTPException as exc:
        raise _http_to_tool_error(exc) from None
    except AnthropicError as exc:
        raise ToolError(f"Claude API error: {exc}") from None


@mcp.prompt(title="Weekly job-search review")
def weekly_review() -> str:
    """Review the pipeline and suggest next steps."""
    return ("Use pipeline_overview and list_jobs to review my job search. Point out strong matches "
            "(score 75+) that are not tailored yet, anything that failed, and what I should do next. "
            "Keep it to a short list.")


# ------------------------------------------------------------------ HTTP mounting

class BearerAuth:
    """ASGI wrapper: /mcp requires 'Authorization: Bearer <MCP_TOKEN>'."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            given = headers.get(b"authorization", b"").decode()
            expected = f"Bearer {settings.mcp_token}"
            if not settings.mcp_token or not hmac.compare_digest(given.encode(), expected.encode()):
                body = json.dumps({"detail": "MCP over HTTP needs a valid bearer token" if settings.mcp_token
                                   else "MCP over HTTP is disabled (set MCP_TOKEN)"}).encode()
                await send({"type": "http.response.start", "status": 401 if settings.mcp_token else 404,
                            "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def http_app():
    """The Streamable HTTP ASGI app, served at exactly /mcp (see main.py). Call
    mcp.session_manager.run() in the host app's lifespan: this sub-app's own lifespan does not run."""
    hosts = [h.strip() for h in settings.mcp_allowed_hosts.split(",") if h.strip()]
    security = None
    if hosts:
        security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts + ["127.0.0.1:*", "localhost:*"],
            allowed_origins=[f"https://{h}" for h in hosts] + ["http://127.0.0.1:*", "http://localhost:*"],
        )
    return BearerAuth(mcp.streamable_http_app(streamable_http_path="/mcp", transport_security=security))


if __name__ == "__main__":
    init_db()
    mcp.run()  # stdio, for Claude Desktop / Claude Code on the same machine
