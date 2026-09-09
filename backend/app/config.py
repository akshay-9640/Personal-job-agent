"""Central settings, loaded from environment / .env file.

Nothing here is hosted anywhere -- this is a local-only MVP by design
(see the DRY_RUN / ALLOW_REAL_SUBMIT rails below).
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""

    # Model tiering: cheap/fast model for high-volume steps (match scoring,
    # question parsing), quality model reserved for the one step a human
    # actually reads before it goes out the door.
    claude_model_fast: str = "claude-haiku-4-5-20251001"
    claude_model_quality: str = "claude-sonnet-5"

    database_url: str = "sqlite:///./app.db"

    # Used to encrypt credentials (Workday login, SMTP password) at rest.
    # See backend/.env.example for how to generate one.
    secret_key: str = ""

    # Safety rails. See backend/.env.example for what these mean.
    dry_run: bool = True
    allow_real_submit: bool = False
    browser_headless: bool = False

    screenshots_dir: str = "screenshots"


settings = Settings()
