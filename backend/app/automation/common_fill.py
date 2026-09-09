"""Shared fill logic used by every ATS module.

Every ATS's form boils down to the same three buckets once you have a
scanned field list: standard profile fields (name/email/phone/...), the
resume upload, and open-ended questions Claude already drafted answers
for. This is that loop, factored out once instead of tri-plicated across
greenhouse.py / lever.py / workday.py.

Radio/checkbox groups are deliberately excluded from auto-fill entirely
(see DetectedField's docstring in base.py) -- they always land in
unanswered_required for manual completion, regardless of the module.
"""
import os

from . import dom_utils
from .base import DetectedField, FillResult

STANDARD_FIELD_ALIASES = {
    "first name": "first_name",
    "last name": "last_name",
    "full name": "full_name",
    "email": "email",
    "phone": "phone",
    "linkedin": "linkedin_url",
    "location": "location",
    "current location": "location",
}


def match_standard_field(label: str) -> str | None:
    lower = label.lower()
    for alias, key in STANDARD_FIELD_ALIASES.items():
        if alias in lower:
            return key
    return None


def value_for_standard_field(key: str, profile) -> str:
    if key == "first_name":
        return profile.full_name.split(" ")[0] if profile.full_name else ""
    if key == "last_name":
        parts = profile.full_name.split(" ")
        return parts[-1] if len(parts) > 1 else ""
    return getattr(profile, key, "") or ""


async def fill_scanned_fields(
    page,
    fields: list[DetectedField],
    profile,
    tailored_answers: dict,
    resume_file_path: str,
) -> tuple[list[str], list[str], list[str]]:
    """Returns (filled_labels, unanswered_required, log_lines)."""
    filled: list[str] = []
    unanswered_required: list[str] = []
    log: list[str] = []

    for f in fields:
        if f.kind in ("radio_group", "checkbox_group"):
            unanswered_required.append(
                f"{f.label} (radio/checkbox -- always left for manual review)"
            )
            log.append(f"Skipped '{f.label}': radio/checkbox group, needs manual review")
            continue

        standard_key = match_standard_field(f.label)
        try:
            if standard_key:
                value = value_for_standard_field(standard_key, profile)
                if value:
                    await dom_utils.fill_field(page, f, value)
                    filled.append(f.label)
                    log.append(f"Filled '{f.label}' from profile")
                elif f.required:
                    unanswered_required.append(f.label)
            elif f.kind == "file" and "resume" in f.label.lower():
                if resume_file_path and os.path.exists(resume_file_path):
                    await dom_utils.fill_field(page, f, resume_file_path)
                    filled.append(f.label)
                    log.append(f"Uploaded resume for '{f.label}'")
                elif f.required:
                    unanswered_required.append(f.label)
            else:
                answer = tailored_answers.get(f.label)
                if answer and not str(answer).startswith("[NEEDS INPUT"):
                    await dom_utils.fill_field(page, f, answer)
                    filled.append(f.label)
                    log.append(f"Filled '{f.label}' from tailored answers")
                elif f.required:
                    unanswered_required.append(f.label)
                    log.append(f"MISSING required field: '{f.label}'")
        except Exception as exc:  # noqa: BLE001 -- log and keep going, don't abort the whole fill
            log.append(f"Failed to fill '{f.label}': {exc}")
            if f.required:
                unanswered_required.append(f.label)

    return filled, unanswered_required, log
