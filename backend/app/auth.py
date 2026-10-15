"""Single-user login for the hosted app.

When APP_PASSWORD is set, every request needs a valid session cookie except
/health, /login and the public /portfolio page. The cookie is an expiry
timestamp signed with HMAC-SHA256 (keyed from SECRET_KEY), so there is no
server-side session store and nothing to leak but a signature. /mcp is not
covered here: it has its own bearer token (see mcp_server.py).
"""
from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque
from html import escape
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings

COOKIE = "jobagent_session"
PUBLIC_PREFIXES = ("/health", "/login", "/logout", "/portfolio/", "/mcp")
MAX_ATTEMPTS, WINDOW_S = 10, 15 * 60

router = APIRouter(tags=["auth"])
_attempts: dict[str, deque] = defaultdict(deque)


def _key() -> bytes:
    return hashlib.sha256(b"jobagent-session:" + settings.secret_key.encode()).digest()


def make_token(now: float | None = None) -> str:
    expires = int((now or time.time()) + settings.session_hours * 3600)
    sig = hmac.new(_key(), str(expires).encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def valid_token(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    expires, sig = token.split(".", 1)
    expected = hmac.new(_key(), expires.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected) and expires.isdigit() and int(expires) > time.time()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "?")


def _too_many(ip: str) -> bool:
    q = _attempts[ip]
    now = time.time()
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    return len(q) >= MAX_ATTEMPTS


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not settings.auth_enabled or path.startswith(PUBLIC_PREFIXES) or valid_token(request.cookies.get(COOKIE)):
            return await call_next(request)
        wants_html = request.method == "GET" and "text/html" in request.headers.get("accept", "")
        if wants_html:
            return RedirectResponse(f"/login?next={quote(path)}", status_code=303)
        return JSONResponse({"detail": "Not signed in"}, status_code=401)


def _safe_next(target: str) -> str:
    # Only same-site paths: never redirect to another host after login.
    return target if target.startswith("/") and not target.startswith("//") else "/"


LOGIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in | Job Agent</title>
<style>
  :root {{ --bg:#f4f6f9; --card:#fff; --ink:#0a2540; --muted:rgba(10,37,64,.68); --line:rgba(10,37,64,.14); --navy:#003366; --bad:#cf222e; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; min-height:100vh; display:grid; place-items:center; background:var(--bg); color:var(--ink);
         font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; padding:16px; }}
  form {{ width:100%; max-width:360px; background:var(--card); border:1px solid var(--line); border-radius:16px; padding:28px; }}
  h1 {{ font-size:22px; letter-spacing:-.02em; margin:0 0 4px; }}
  p {{ color:var(--muted); margin:0 0 20px; font-size:14px; }}
  label {{ display:block; font-size:13px; font-weight:600; margin-bottom:6px; }}
  input {{ width:100%; padding:11px 12px; border:1px solid var(--line); border-radius:10px; font:inherit; color:var(--ink); }}
  input:focus {{ outline:none; border-color:var(--navy); }}
  button {{ width:100%; margin-top:16px; padding:11px; border:0; border-radius:10px; background:var(--navy); color:#fff;
           font:600 15px system-ui,sans-serif; cursor:pointer; transition:transform .1s ease-out; }}
  button:active {{ transform:scale(.98); }}
  .err {{ color:var(--bad); font-size:14px; margin:12px 0 0; }}
</style></head><body>
<form method="post" action="/login">
  <h1>Job Agent</h1>
  <p>Private instance. Sign in to continue.</p>
  <input type="hidden" name="next" value="{next}">
  <label for="pw">Password</label>
  <input id="pw" name="password" type="password" autocomplete="current-password" autofocus required>
  <button type="submit">Sign in</button>
  {error}
</form></body></html>"""


@router.get("/login", response_class=HTMLResponse)
def login_page(next: str = "/"):
    if not settings.auth_enabled:
        return RedirectResponse("/", status_code=303)
    return LOGIN_PAGE.format(next=escape(_safe_next(next)), error="")


@router.post("/login")
def login(request: Request, password: str = Form(""), next: str = Form("/")):
    if not settings.auth_enabled:
        return RedirectResponse("/", status_code=303)
    ip = _client_ip(request)
    if _too_many(ip):
        return HTMLResponse(LOGIN_PAGE.format(next=escape(_safe_next(next)),
                                              error='<p class="err">Too many attempts. Try again in 15 minutes.</p>'),
                            status_code=429)
    if not hmac.compare_digest(password.encode(), settings.app_password.encode()):
        _attempts[ip].append(time.time())
        return HTMLResponse(LOGIN_PAGE.format(next=escape(_safe_next(next)),
                                              error='<p class="err">Wrong password.</p>'), status_code=401)
    _attempts.pop(ip, None)
    resp = RedirectResponse(_safe_next(next), status_code=303)
    resp.set_cookie(COOKIE, make_token(), max_age=settings.session_hours * 3600, httponly=True,
                    secure=settings.cookie_secure, samesite="lax", path="/")
    return resp


@router.post("/logout")
def logout():
    resp = RedirectResponse("/login" if settings.auth_enabled else "/", status_code=303)
    resp.delete_cookie(COOKIE, path="/")
    return resp
