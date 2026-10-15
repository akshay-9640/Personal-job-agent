import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import auth
from .config import settings
from .database import init_db
from .mcp_server import http_app as mcp_http_app
from .mcp_server import mcp
from .routers import (
    applications,
    assistant,
    contacts,
    dashboard,
    jobs,
    portfolio,
    profile,
    settings as settings_router,
    workday_credentials,
)

if settings.auth_enabled and not settings.secret_key:
    raise RuntimeError("APP_PASSWORD is set but SECRET_KEY is empty: the login cookie needs it to be signed.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    os.makedirs(settings.screenshots_dir, exist_ok=True)
    # The /mcp sub-app is mounted, so its own lifespan never runs: run its session manager here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Personal Job Agent", version="0.2.0", lifespan=lifespan)

# Same-origin by default: the dashboard is served by this app. Add origins only if
# a separate front end needs to call the API.
origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"])
app.add_middleware(auth.AuthMiddleware)

app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(jobs.router)
app.include_router(applications.router)
app.include_router(dashboard.router)
app.include_router(settings_router.router)
app.include_router(workday_credentials.router)
app.include_router(contacts.router)
app.include_router(assistant.router)
app.include_router(portfolio.router)  # public, no-auth -- must stay before the frontend mount below


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/session")
def session_info():
    """Lets the dashboard know whether to show a sign-out button."""
    return {"auth": settings.auth_enabled}


# MCP over Streamable HTTP at exactly /mcp, behind its own bearer token (see mcp_server.py).
# A route, not a mount: Mount("/mcp") would not match the bare /mcp URL clients use.
app.router.add_route("/mcp", mcp_http_app(), include_in_schema=False)

# So the dashboard can show the dry-run fill screenshots (behind the login when hosted).
os.makedirs(settings.screenshots_dir, exist_ok=True)
app.mount("/screenshots", StaticFiles(directory=settings.screenshots_dir), name="screenshots")

# Serves frontend/index.html at /. Mounted last: it's a catch-all root mount,
# so any route registered after this line would be unreachable.
app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
