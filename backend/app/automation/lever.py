"""Playwright automation for jobs.lever.co postings.

Lever separates the posting page from the application form: the actual
form lives at "<posting_url>/apply", not on the posting page itself. This
module normalizes whatever URL it's given (with or without a trailing
"/apply") before doing anything else.

Field structure is otherwise handled the same generic way as Greenhouse --
see dom_utils.scan_fields() and common_fill.py. Lever forms commonly
include several yes/no radio questions (work authorization, sponsorship)
which, per the project-wide rule, are always left for manual review rather
than auto-answered.

IMPORTANT: fill() never clicks Submit. See ATSAutomation.submit() and the
DRY_RUN / ALLOW_REAL_SUBMIT settings.
"""
import os
from datetime import datetime

from playwright.async_api import async_playwright

from ..config import settings
from . import dom_utils
from .base import ATSAutomation, DetectedField, FillResult
from .common_fill import fill_scanned_fields, match_standard_field


def _apply_url(job_url: str) -> str:
    url = job_url.rstrip("/")
    return url if url.endswith("/apply") else f"{url}/apply"


class LeverAutomation(ATSAutomation):
    async def detect_questions(self, job_url: str) -> list[DetectedField]:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=settings.browser_headless)
            page = await browser.new_page()
            await page.goto(_apply_url(job_url), wait_until="networkidle")
            fields = await dom_utils.scan_fields(page)
            await browser.close()
        return [f for f in fields if not match_standard_field(f.label)]

    async def fill(
        self,
        job_url: str,
        profile,
        tailored_answers: dict,
        resume_file_path: str,
        screenshot_dir: str,
        credentials: dict | None = None,
    ) -> FillResult:
        apply_url = _apply_url(job_url)
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=settings.browser_headless)
            page = await browser.new_page()
            await page.goto(apply_url, wait_until="networkidle")
            log = [f"Opened {apply_url}"]

            fields = await dom_utils.scan_fields(page)
            filled, unanswered_required, fill_log = await fill_scanned_fields(
                page, fields, profile, tailored_answers, resume_file_path
            )
            log.extend(fill_log)

            os.makedirs(screenshot_dir, exist_ok=True)
            screenshot_path = os.path.join(
                screenshot_dir, f"lever_{datetime.utcnow():%Y%m%d_%H%M%S}.png"
            )
            await page.screenshot(path=screenshot_path, full_page=True)
            log.append(f"Screenshot saved to {screenshot_path}")
            log.append("DRY RUN: submit button was NOT clicked.")

            await browser.close()

        return FillResult(
            screenshot_path=screenshot_path,
            log=log,
            filled_questions=filled,
            unanswered_required=unanswered_required,
        )

    async def submit(self, job_url: str) -> bool:
        raise NotImplementedError(
            "Real submission is intentionally not wired up yet. Flip this "
            "on deliberately once fill quality is trustworthy."
        )
