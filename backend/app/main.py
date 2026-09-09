import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import init_db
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

app = FastAPI(title="Personal Job Agent", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local-only MVP; tighten before this ever leaves your machine
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profile.router)
app.include_router(jobs.router)
app.include_router(applications.router)
app.include_router(dashboard.router)
app.include_router(settings_router.router)
app.include_router(workday_credentials.router)
app.include_router(contacts.router)
app.include_router(assistant.router)
app.include_router(portfolio.router)  # public, no-auth -- must stay before the frontend mount below


@app.on_event("startup")
def on_startup():
    init_db()
    os.makedirs(settings.screenshots_dir, exist_ok=True)


@app.get("/health")
def health():
    return {"status": "ok"}


# So the dashboard can show the dry-run fill screenshots.
os.makedirs(settings.screenshots_dir, exist_ok=True)
app.mount("/screenshots", StaticFiles(directory=settings.screenshots_dir), name="screenshots")

# Serves frontend/index.html at http://localhost:8000/. Mounted last: it's
# a catch-all root mount, so any route registered after this line would be
# unreachable.
app.mount("/", StaticFiles(directory="../frontend", html=True), name="frontend")
