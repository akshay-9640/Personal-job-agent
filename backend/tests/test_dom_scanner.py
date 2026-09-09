"""Regression test for the generic form scanner (app/automation/dom_utils.py)
against a local fixture (fixture.html) covering the field-association
patterns actually seen across Greenhouse/Lever: label[for], a wrapping
<label>, a sibling label with no for/wrapping (Lever's custom-question
style), a select with options, a radio group that must NOT get merged
with its own option labels, a lone checkbox, and a file input that's
display:none behind a styled upload button.

Run directly: `python tests/test_dom_scanner.py` from backend/, with the
venv active. Not wired into a test runner (no pytest dependency in this
project) -- plain asserts, plain script, matches the rest of the MVP's
minimal-dependency approach.

This isn't theoretical: writing it caught three real bugs before they
reached a live ATS --
  1. Hidden file inputs (display:none behind a styled button, the normal
     pattern for resume uploads) were silently excluded by the visibility
     check, because the file-type exception ran AFTER the display:none
     check instead of before it.
  2. The label-association fallback searched entire ancestor subtrees for
     ANY <label>, which on a real page finds the nearest unrelated
     field's label rather than "no label" -- it needs to search nearby
     siblings only.
  3. A radio/checkbox group's label search could match one of the
     group's own OPTION labels (e.g. "Yes") instead of the actual
     question ("Will you require sponsorship?"), which is the one
     question type this project treats as too risky to get wrong.
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.automation import dom_utils  # noqa: E402
from app.automation.common_fill import fill_scanned_fields  # noqa: E402


class FakeProfile:
    def __init__(self, resume_file_path=""):
        self.full_name = "Akshay Kumar"
        self.email = "akshay@example.com"
        self.phone = "555-123-4567"
        self.linkedin_url = "https://linkedin.com/in/akshay"
        self.location = "Florida, USA"
        self.resume_file_path = resume_file_path


async def main():
    fixture_path = os.path.join(os.path.dirname(__file__), "fixture.html")
    fixture_url = "file://" + os.path.abspath(fixture_path)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto(fixture_url)

        fields = await dom_utils.scan_fields(page)
        assert len(fields) == 9, (
            f"expected 9 fields (name/email/phone/linkedin/salary/hear/"
            f"sponsorship-group/agree/resume), got {len(fields)}: {fields}"
        )

        sponsorship = [f for f in fields if "sponsorship" in f.label.lower()]
        assert len(sponsorship) == 1, "sponsorship Yes/No radios must be ONE grouped field, not two"
        assert sponsorship[0].kind == "radio_group"
        assert sponsorship[0].label == "Will you now or in the future require visa sponsorship?", (
            f"radio group picked up the wrong label: {sponsorship[0].label!r}"
        )

        agree = [f for f in fields if f.kind == "checkbox_group"][0]
        assert agree.label == "I agree to the terms", f"lone checkbox mislabeled: {agree.label!r}"

        salary = [f for f in fields if f.kind == "textarea"][0]
        assert salary.label == "What's your desired salary?", (
            f"sibling-label (Lever-style, no for/wrapping) custom question not found correctly: {salary.label!r}"
        )

        hear = [f for f in fields if f.kind == "select"][0]
        assert "Referral" in hear.options

        resume = [f for f in fields if f.kind == "file"]
        assert len(resume) == 1, "hidden-but-real file input (display:none behind a styled button) must still be detected"

        fake_resume = os.path.abspath(fixture_path)  # any real file works for this check
        profile = FakeProfile(resume_file_path=fake_resume)
        tailored_answers = {
            "What's your desired salary?": "Open to discussing based on the role",
            "How did you hear about us?": "LinkedIn",
        }
        filled, unanswered, _log = await fill_scanned_fields(
            page, fields, profile, tailored_answers, fake_resume
        )

        assert any("sponsorship" in u.lower() for u in unanswered), (
            "sponsorship question must be flagged for manual review, never guessed"
        )
        assert "Full Name*" in filled and "Email" in filled and "LinkedIn URL" in filled

        assert (await page.locator("#full_name_id").input_value()) == "Akshay Kumar"
        assert (await page.locator("#email_id").input_value()) == "akshay@example.com"
        assert (await page.locator("textarea[name='salary_q']").input_value()) == (
            "Open to discussing based on the role"
        )

        await browser.close()

    print("test_dom_scanner: all checks passed")


if __name__ == "__main__":
    asyncio.run(main())
