from html import escape

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select

from ..database import get_session
from ..models import AppSettings, Profile

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


@router.get("/{slug}", response_class=HTMLResponse)
def public_portfolio(slug: str, session: Session = Depends(get_session)):
    app_settings = session.get(AppSettings, 1)
    if not app_settings or not app_settings.portfolio_public or app_settings.portfolio_slug != slug:
        raise HTTPException(404)

    profile = session.exec(select(Profile)).first()
    if not profile:
        raise HTTPException(404)

    name = escape(profile.full_name)
    location = escape(profile.location or "")
    email = escape(profile.email or "")
    linkedin = escape(profile.linkedin_url or "", quote=True)
    resume = escape(profile.base_resume_text)

    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<title>{name}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    max-width: 720px; margin: 40px auto; padding: 0 20px; color: #16181d; }}
  h1 {{ margin-bottom: 4px; }}
  .meta {{ color: #5f6570; margin-bottom: 24px; }}
  pre {{ white-space: pre-wrap; font: inherit; }}
</style></head>
<body>
  <h1>{name}</h1>
  <p class="meta">
    {location}
    {f' &middot; <a href="{linkedin}">LinkedIn</a>' if linkedin else ""}
    {f' &middot; {email}' if email else ""}
  </p>
  <pre>{resume}</pre>
</body></html>"""
