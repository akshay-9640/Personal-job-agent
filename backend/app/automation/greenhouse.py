"""Playwright automation for boards.greenhouse.io postings.

Greenhouse is the best-supported ATS here: the embedded application form
loads on the posting URL itself (no separate apply page) and its fields
are real, semantically-labeled HTML controls, which is what
dom_utils.scan_fields() is built to read.

This is a genuine best-effort implementation, not a guarantee: Greenhouse
boards are themeable per-company, and some postings use custom widgets
(ranking lists, multi-file uploads) the generic scanner won't recognize.
Anything it can't confidently fill shows up in FillResult.unanswered_required
instead of being silently skipped.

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


class GreenhouseAutomation(ATSAutomation):
    async def detect_questions(self, job_url: str) -> list[DetectedField]:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=settings.browser_headless)
            page = await browser.new_page()
            await page.goto(job_url, wait_until="networkidle")
            fields = await dom_utils.scan_fields(page)
            await browser.close()
        # Standard profile fields don't need a Claude-generated answer;
        # everything else (including radio/checkbox groups, so the
        # tailoring step can at least explain what they're asking) does.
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
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=settings.browser_headless)
            page = await browser.new_page()
            await page.goto(job_url, wait_until="networkidle")
            log = [f"Opened {job_url}"]

            fields = await dom_utils.scan_fields(page)
            filled, unanswered_required, fill_log = await fill_scanned_fields(
                page, fields, profile, tailored_answers, resume_file_path
            )
            log.extend(fill_log)

            os.makedirs(screenshot_dir, exist_ok=True)
            screenshot_path = os.path.join(
                screenshot_dir, f"greenhouse_{datetime.utcnow():%Y%m%d_%H%M%S}.png"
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
