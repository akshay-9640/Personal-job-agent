"""Common interface every ATS automation module implements, so
routers/applications.py doesn't need to know which site it's talking to."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class DetectedField:
    """One form field/question the automation layer found on the page.

    kind is one of: "text" | "textarea" | "select" | "file" |
    "radio_group" | "checkbox_group".

    radio_group/checkbox_group are intentionally never auto-filled by any
    automation module -- these are exactly the shape of question ATS forms
    use for things like "Are you legally authorized to work?" / "Will you
    require sponsorship?", and guessing wrong on one of those is a much
    worse failure than just asking a human to fill it in. They always show
    up in FillResult.unanswered_required regardless of the `required` flag
    below, so they surface in the dashboard for manual completion.

    selector is a Playwright locator string built at detection time from a
    marker attribute the scanner stamps onto the live DOM element -- never
    built from the label text, since label text can contain characters
    (quotes, etc.) that would break a naive CSS/text selector.
    """
    label: str
    kind: str
    required: bool = False
    options: list[str] = field(default_factory=list)
    selector: str = ""


@dataclass
class FillResult:
    screenshot_path: str
    log: list[str]
    filled_questions: list[str]  # labels that were successfully answered
    unanswered_required: list[str]  # required fields we couldn't fill -- blocks submit


class ATSAutomation(ABC):
    """One instance per job application attempt."""

    @abstractmethod
    async def detect_questions(self, job_url: str) -> list[DetectedField]:
        """Open the posting and return the open-ended/custom questions on
        it, so the tailoring step can generate answers for exactly what's
        being asked before we ever touch the form."""

    @abstractmethod
    async def fill(
        self,
        job_url: str,
        profile,
        tailored_answers: dict,
        resume_file_path: str,
        screenshot_dir: str,
        credentials: Optional[dict] = None,
    ) -> FillResult:
        """Fill the form. MUST NOT click submit -- that's a separate,
        explicitly-gated step (see submit()).

        credentials, when given, is {"username": str, "password": str} --
        currently only meaningful to WorkdayAutomation, which logs in
        before filling whatever step is currently loaded. Every other ATS
        module ignores this argument."""

    @abstractmethod
    async def submit(self, job_url: str) -> bool:
        """Click the actual submit button. Only ever called when
        settings.allow_real_submit is True AND the caller passed
        confirm=True. Returns whether it believes submission succeeded."""
