"""Best-effort, PARTIAL Playwright automation for Workday postings.

Read this before trusting it with anything: Workday is meaningfully
harder to automate reliably than Greenhouse or Lever, for reasons that
don't go away with more selector-tuning:

  - Each employer runs its own Workday tenant with its own theming and
    custom fields -- there's no single stable DOM structure the way
    Greenhouse/Lever mostly have one.
  - The application is a multi-step wizard (My Information, My
    Experience, Application Questions, Voluntary Disclosures, Review...),
    not a single page. This module fills whatever step is currently
    loaded and then STOPS -- it deliberately does not click "Next" and
    guess its way through subsequent steps blind, because a
    partially-filled step 4 of 6 is a much worse failure mode than an
    honest "I got you through step 1, do the rest yourself."
  - Some tenants require creating a Workday account (with its own
    email/password) before the form is even reachable, which is out of
    scope for this module entirely.
  - Workday's bot-detection and rate-limiting are more aggressive than a
    typical Greenhouse/Lever board.

What this module actually does: opens the posting, scans whatever form
fields are visible on the current step using the same generic scanner as
every other ATS module, fills what it can match, and clearly logs (a) that
this is a partial, single-step fill and (b) whether it detected additional
steps ahead that were NOT touched.

IMPORTANT: fill() never clicks Submit -- and for Workday specifically, it
also never advances past the first step. See ATSAutomation.submit() and
the DRY_RUN / ALLOW_REAL_SUBMIT settings.
"""
import os
from datetime import datetime

from playwright.async_api import async_playwright

from ..config import settings
from . import dom_utils
from .base import ATSAutomation, DetectedField, FillResult
from .common_fill import fill_scanned_fields, match_standard_field

# Workday's own "Next"/"Continue" controls, matched by visible text --
# used only to detect and report that more steps exist, never to click.
_NEXT_STEP_TEXT_CANDIDATES = ["Next", "Continue", "Save and Continue"]


class WorkdayAutomation(ATSAutomation):
    async def detect_questions(self, job_url: str) -> list[DetectedField]:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=settings.browser_headless)
            page = await browser.new_page()
            await page.goto(job_url, wait_until="networkidle")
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
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=settings.browser_headless)
            page = await browser.new_page()
            await page.goto(job_url, wait_until="networkidle")
            log = [
                f"Opened {job_url}",
                "NOTE: Workday support is partial -- this fills only the current "
                "step and does not advance the wizard. See automation/workday.py "
                "module docstring for why.",
            ]

            if credentials and credentials.get("username") and credentials.get("password"):
                log.append(await self._try_login(page, credentials))

            fields = await dom_utils.scan_fields(page)
            filled, unanswered_required, fill_log = await fill_scanned_fields(
                page, fields, profile, tailored_answers, resume_file_path
            )
            log.extend(fill_log)

            more_steps = await self._detect_further_steps(page)
            if more_steps:
                log.append(
                    "This posting looks like a multi-step Workday application "
                    "(found a Next/Continue control). Only the current step was "
                    "filled -- finish the remaining steps by hand on the live page."
                )
                unanswered_required.append(
                    "(multi-step Workday application -- steps beyond this one were not filled)"
                )

            os.makedirs(screenshot_dir, exist_ok=True)
            screenshot_path = os.path.join(
                screenshot_dir, f"workday_{datetime.utcnow():%Y%m%d_%H%M%S}.png"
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
            "Real submission is not implemented for Workday, and given the "
            "multi-step-wizard limitation above, shouldn't be attempted until "
            "someone builds proper multi-step support first."
        )

    async def _try_login(self, page, credentials: dict) -> str:
        """Best-effort sign-in, same "no guessing" spirit as the rest of this
        module: if the tenant's login form doesn't match these common
        patterns, this logs a clear failure instead of silently continuing
        as if it worked."""
        try:
            sign_in_tab = page.get_by_role("button", name="Sign In", exact=False)
            if await sign_in_tab.count() > 0:
                await sign_in_tab.first.click()
                await page.wait_for_timeout(500)

            email_field = page.get_by_label("Email", exact=False)
            password_field = page.get_by_label("Password", exact=False)
            if await email_field.count() == 0 or await password_field.count() == 0:
                return "Workday login: could not find email/password fields -- skipping login, filling as a guest."

            await email_field.first.fill(credentials["username"])
            await password_field.first.fill(credentials["password"])

            submit_button = page.get_by_role("button", name="Sign In", exact=False)
            if await submit_button.count() > 0:
                await submit_button.first.click()
                await page.wait_for_timeout(1500)
                return "Workday login: submitted credentials."
            return "Workday login: filled credentials but found no Sign In button to submit them."
        except Exception as exc:  # noqa: BLE001 -- login is best-effort
            return f"Workday login: failed ({exc}) -- continuing as a guest."

    async def _detect_further_steps(self, page) -> bool:
        for text in _NEXT_STEP_TEXT_CANDIDATES:
            try:
                locator = page.get_by_role("button", name=text, exact=False)
                if await locator.count() > 0:
                    return True
            except Exception:  # noqa: BLE001 -- detection is best-effort
                continue
        return False
