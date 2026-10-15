"""Central settings, loaded from environment / .env file.

Runs two ways: locally with no login (the original MVP), or hosted as a
private, single-user instance behind APP_PASSWORD (see backend/.env.example
and the Dockerfile). The DRY_RUN / ALLOW_REAL_SUBMIT rails apply to both.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""

    # Model tiering: cheap/fast model for high-volume steps (match scoring,
    # question parsing), quality model reserved for the one step a human
    # actually reads before it goes out the door.
    claude_model_fast: str = "claude-haiku-4-5-20251001"
    claude_model_quality: str = "claude-sonnet-5"

    database_url: str = "sqlite:///./app.db"

    # Used to encrypt credentials (Workday login, SMTP password) at rest, and
    # to sign the login session cookie when APP_PASSWORD is set.
    # See backend/.env.example for how to generate one.
    secret_key: str = ""

    # Safety rails. See backend/.env.example for what these mean.
    dry_run: bool = True
    allow_real_submit: bool = False
    browser_headless: bool = False

    screenshots_dir: str = "screenshots"
    frontend_dir: str = str(REPO_ROOT / "frontend")

    # --- Hosting (all optional for local use) -------------------------------
    # Set APP_PASSWORD to require a login for everything except /health,
    # /login and the public /portfolio page. Required when hosted.
    app_password: str = ""
    session_hours: int = 12
    # Mark the session cookie Secure (HTTPS only). Turn on when hosted behind HTTPS.
    cookie_secure: bool = False
    # Comma-separated origins allowed to call the API from another site.
    # Empty = same-origin only (the dashboard is served by this app itself).
    allowed_origins: str = ""

    # --- MCP ---------------------------------------------------------------
    # Bearer token for the MCP endpoint at /mcp. Empty = /mcp is disabled
    # (local stdio MCP via `python -m app.mcp_server` still works).
    mcp_token: str = ""
    # Host names the MCP endpoint accepts (DNS-rebinding protection), e.g.
    # "jobs.example.com". Empty = localhost only.
    mcp_allowed_hosts: str = ""

    @property
    def auth_enabled(self) -> bool:
        return bool(self.app_password)


settings = Settings()
