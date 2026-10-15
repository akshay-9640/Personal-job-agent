"""Hosting (login) and MCP tests. Offline: temp SQLite, Claude and the browser stubbed out.

    cd backend && python -m pytest -q
"""
import json
import time

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from sqlmodel import Session, select

from app import auth, claude_service
from app.config import settings
from app.database import engine, init_db
from app.main import app
from app.mcp_server import mcp
from app.models import Application, Profile
from app.routers import applications as applications_router

PASSWORD = "correct horse battery staple"


@pytest.fixture(scope="module")
def client():
    # One TestClient for the module: the MCP session manager can only start once per process.
    with TestClient(app) as c:
        yield c


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setattr(settings, "app_password", PASSWORD)
    auth._attempts.clear()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def stub_ai(monkeypatch):
    """Stand-ins for Claude and for the posting-page question scan."""
    monkeypatch.setattr(claude_service, "score_match", lambda profile, job: {"score": 82, "notes": "Strong LLM agent overlap."})
    monkeypatch.setattr(claude_service, "tailor", lambda profile, job, questions, mode="honest": {
        "tailored_resume_text": "Tailored resume", "tailored_cover_letter": "Dear team", "answers": {"Why us?": "Agents."}})
    monkeypatch.setattr(claude_service, "research_company", lambda company, jd: f"Brief on {company}.")

    class NoQuestions:
        async def detect_questions(self, url):
            return []
    monkeypatch.setattr(applications_router, "get_automation", lambda ats: NoQuestions())


@pytest.fixture
def profile():
    init_db()
    with Session(engine) as s:
        if not s.exec(select(Profile)).first():
            s.add(Profile(full_name="Test User", email="t@example.com", base_resume_text="Python LangGraph RAG " * 20,
                          target_titles="AI Engineer"))
            s.commit()


# ------------------------------------------------------------------ hosting / login

def test_local_mode_needs_no_login(client):
    assert client.get("/jobs").status_code == 200
    assert client.get("/session").json() == {"auth": False}


def test_hosted_mode_blocks_api_and_redirects_browsers(client, hosted):
    assert client.get("/jobs").status_code == 401
    assert client.get("/screenshots/anything.png").status_code == 401
    r = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert client.get("/health").status_code == 200  # stays public for uptime checks


def test_login_flow_and_cookie(client, hosted):
    assert client.post("/login", data={"password": "wrong"}, follow_redirects=False).status_code == 401
    r = client.post("/login", data={"password": PASSWORD, "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert client.get("/jobs").status_code == 200  # TestClient keeps the cookie
    client.post("/logout")
    client.cookies.clear()
    assert client.get("/jobs").status_code == 401


def test_login_never_redirects_off_site(client, hosted):
    for target in ("//evil.example", "https://evil.example", "javascript:alert(1)"):
        r = client.post("/login", data={"password": PASSWORD, "next": target}, follow_redirects=False)
        assert r.headers["location"] == "/"
    client.cookies.clear()


def test_login_rate_limit(client, hosted):
    for _ in range(auth.MAX_ATTEMPTS):
        client.post("/login", data={"password": "nope"})
    assert client.post("/login", data={"password": PASSWORD}).status_code == 429
    auth._attempts.clear()


def test_tampered_or_expired_cookie_is_rejected(hosted):
    good = auth.make_token()
    assert auth.valid_token(good)
    expires, sig = good.split(".")
    assert not auth.valid_token(f"{int(expires) + 999}.{sig}")
    assert not auth.valid_token(auth.make_token(now=time.time() - 10 * 24 * 3600))
    assert not auth.valid_token("garbage")


def test_mcp_http_requires_bearer_token(client, monkeypatch):
    assert client.post("/mcp").status_code == 404  # disabled without MCP_TOKEN
    monkeypatch.setattr(settings, "mcp_token", "s3cret")
    assert client.post("/mcp").status_code == 401
    assert client.post("/mcp", headers={"Authorization": "Bearer wrong"}).status_code == 401


# ------------------------------------------------------------------ MCP tools (in-process client)

def result(r):
    assert not r.is_error, r.content
    sc = r.structured_content
    return sc["result"] if isinstance(sc, dict) and set(sc) == {"result"} else sc


@pytest.mark.anyio
async def test_mcp_exposes_safe_tools_only():
    async with Client(mcp) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert names == {"pipeline_overview", "list_jobs", "get_application", "profile_summary", "list_contacts",
                     "add_job", "add_contact", "tailor_application", "research_company"}
    for forbidden in ("fill", "submit", "credential", "password", "setting", "email", "delete"):
        assert not any(forbidden in n for n in names)


@pytest.mark.anyio
async def test_mcp_job_flow_end_to_end(stub_ai, profile):
    async with Client(mcp) as c:
        job = result(await c.call_tool("add_job", {"company": "Northwind", "title": "AI Engineer",
                                                   "url": "https://example.com/j/1", "job_description": "LLM agents"}))
        assert job["match_score"] == 82 and job["status"] == "draft"  # scored on add

        draft = result(await c.call_tool("tailor_application", {"job_id": job["job_id"]}))
        assert draft["status"] == "tailored" and draft["cover_letter"] == "Dear team"
        assert draft["answers"] == {"Why us?": "Agents."}

        assert result(await c.call_tool("research_company", {"job_id": job["job_id"]})) == {"research_notes": "Brief on Northwind."}
        listed = result(await c.call_tool("list_jobs", {"min_score": 80, "status": "tailored"}))
        assert [j["job_id"] for j in listed] == [job["job_id"]]
        stats = result(await c.call_tool("pipeline_overview", {}))
        assert stats["by_status"]["tailored"] >= 1
        assert result(await c.call_tool("profile_summary", {}))["full_name"] == "Test User"


@pytest.mark.anyio
async def test_mcp_bad_input_and_failures_are_clear(stub_ai, profile, monkeypatch):
    async with Client(mcp) as c:
        bad = await c.call_tool("add_job", {"company": "X", "title": "Y", "url": "ftp://x", "job_description": "z"})
        assert bad.is_error and "http(s)" in bad.content[0].text
        missing = await c.call_tool("get_application", {"job_id": 99999})
        assert missing.is_error and "not found" in missing.content[0].text.lower()

        def boom(*a, **k):
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        monkeypatch.setattr(claude_service, "tailor", boom)
        job = result(await c.call_tool("add_job", {"company": "Z", "title": "T", "url": "https://example.com/j/2",
                                                   "job_description": "d"}))
        failed = await c.call_tool("tailor_application", {"job_id": job["job_id"]})
        assert failed.is_error and "ANTHROPIC_API_KEY" in failed.content[0].text
    with Session(engine) as s:
        app_ = s.exec(select(Application).where(Application.job_id == job["job_id"])).first()
        assert app_.status.value == "failed"
