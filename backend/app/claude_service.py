"""All Claude API calls live here, deliberately isolated from the web and
automation layers so the model-tiering strategy stays in one place.

Two calls per application:
  1. score_match()  -- cheap/fast model, high volume, just a screen.
  2. tailor()        -- quality model, once per application you actually
                         decide to pursue. This is the output a human reads
                         before anything gets submitted.

Both are instructed hard against fabrication: the model may re-emphasize,
reorder, and re-word what's in the base resume/standard answers, but it is
told explicitly not to invent employers, titles, dates, or credentials.
"""
import json

from anthropic import Anthropic

from .config import settings
from .models import Job, Profile

_client: Anthropic | None = None


def _get_client() -> Anthropic:
    global _client
    if _client is None:
        if not settings.anthropic_api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Copy backend/.env.example to "
                "backend/.env and fill it in."
            )
        _client = Anthropic(api_key=settings.anthropic_api_key)
    return _client


SCORE_SYSTEM_PROMPT = """You screen job postings against a candidate's resume.
Return ONLY valid JSON: {"score": <0-100 integer>, "notes": "<1-2 sentence reason>"}.
Score reflects genuine fit (skills/experience overlap), not how well the
resume could be spun -- be honest, including scoring a bad fit low."""

TAILOR_SYSTEM_PROMPT = """You tailor a job application from a candidate's base
resume and standard answers to a specific job posting.

Hard rules:
- Never invent employers, job titles, dates, degrees, or professional
  licenses/certifications that are not already present in the base resume
  or standard answers.
- {emphasis_rule}
- For open-ended application questions, answer using ONLY facts present in
  the base resume / standard answers. If a question asks something the
  provided material doesn't cover, write exactly: "[NEEDS INPUT: <what's
  missing>]" instead of guessing.
- Some questions are marked "(dropdown, options: A / B / C)". For those,
  your answer MUST be copied verbatim from the listed options -- it will
  be used to select that exact option in the real form, so anything else
  fails silently. If none of the options are an honest fit, write
  "[NEEDS INPUT: no matching option among: A / B / C]".
- Keep the tailored resume text the same overall length as the source
  (this is a re-emphasis pass, not a rewrite from scratch).

Return ONLY valid JSON with this shape:
{{
  "tailored_resume_text": "...",
  "tailored_cover_letter": "...",
  "answers": {{"<question text>": "<answer>", ...}}
}}"""

_EMPHASIS_RULES = {
    "honest": (
        "You MAY reorder, re-emphasize, and rephrase existing content to "
        "match the posting's language and keywords -- do not describe any "
        "skill or responsibility the base resume doesn't already state."
    ),
    "aggressive": (
        "You MAY reorder, re-emphasize, and rephrase existing content, and "
        "MAY reasonably highlight adjacent or transferable skills that a "
        "genuine reading of the base resume implies (e.g. resume shows "
        "'built REST APIs in Django' -> may describe as 'backend web "
        "development experience' for a posting that says Flask). This is "
        "still framing existing experience, not fabricating new experience."
    ),
}

RESEARCH_SYSTEM_PROMPT = """You write a short research brief for a candidate
preparing to apply to and interview at a company. Base it only on the
company name and job description given -- do not invent specific facts
(funding rounds, exact headcount, named executives) you aren't given;
speak in reasonable, clearly-hedged generalities where specifics aren't
provided. Cover, briefly: likely company/team culture signals from the
posting's tone and requirements, 3-5 topics or themes likely to come up
in interviews for this role, and 2-3 talking points the candidate could
raise that connect their background to this posting. Plain text, no JSON,
no markdown headers -- short paragraphs and a simple bullet list are fine."""

EXTRACT_PROFILE_SYSTEM_PROMPT = """You extract profile details from resume text.
Return ONLY valid JSON with exactly these keys:
{"full_name": "", "email": "", "phone": "", "linkedin_url": "", "location": "",
 "target_titles": "", "summary": ""}
Rules:
- Copy full_name/email/phone/linkedin_url/location VERBATIM from the resume.
  Leave a field "" if it is not present -- never guess or invent.
- target_titles: 2-4 job titles this person is clearly qualified for based on
  their most recent roles, comma-separated.
- summary: one sentence on their core skills and experience level."""

BOARD_COUNTRIES = [
    "United States", "Canada", "United Kingdom", "Ireland", "Germany", "France",
    "Netherlands", "Spain", "Poland", "India", "Singapore", "Japan", "Australia",
    "Brazil", "Mexico", "Remote", "Other",
]

RANK_BOARD_SYSTEM_PROMPT = """You screen a list of job postings (title + location only)
for one candidate. For EVERY posting return one entry [id, country, fit]:
- country: exactly one of: {countries}. Infer it from the location text
  (e.g. "San Francisco, CA" -> "United States", "Bengaluru" -> "India",
  "Dublin" -> "Ireland"). Use "Remote" only when the location says remote
  with no country; "Other" if unclear.
- fit: integer 0-100 -- how plausibly the TITLE matches the candidate's
  background and target titles. Be strict: a different job function (e.g.
  sales vs engineering) scores under 20; same function/adjacent seniority
  scores 60+.
Return ONLY valid JSON: {{"jobs": [[id, "country", fit], ...]}} with one entry
for every id you were given, nothing else."""

ASSISTANT_SYSTEM_PROMPT = """You are a job-search assistant helping the user
manage their application pipeline. You're given a summary of their profile
and current pipeline as context. Answer conversationally and concisely.
Never invent specific numbers, companies, or statuses beyond what's in the
provided context -- if asked something the context doesn't cover, say so."""


def score_match(profile: Profile, job: Job) -> dict:
    client = _get_client()
    resp = client.messages.create(
        model=settings.claude_model_fast,
        max_tokens=300,
        system=SCORE_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": (
                    f"RESUME:\n{profile.base_resume_text}\n\n"
                    f"JOB TITLE: {job.title} at {job.company}\n"
                    f"JOB DESCRIPTION:\n{job.job_description}"
                ),
            }
        ],
    )
    return _parse_json_response(resp)


def tailor(
    profile: Profile, job: Job, application_questions: list[dict], mode: str = "honest"
) -> dict:
    """application_questions: list of {"label": str, "kind": str, "options": list[str]}
    as produced by routers/applications.py from the automation module's
    detect_questions(). "options" is only meaningful for kind == "select".

    mode: "honest" (default) or "aggressive" -- see AppSettings.resume_optimization_mode
    and _EMPHASIS_RULES above."""
    client = _get_client()
    lines = []
    for q in application_questions:
        if q.get("kind") == "select" and q.get("options"):
            opts = " / ".join(q["options"])
            lines.append(f"- {q['label']} (dropdown, options: {opts})")
        else:
            lines.append(f"- {q['label']}")
    questions_block = "\n".join(lines) if lines else "(no open-ended questions detected on this form yet)"
    system_prompt = TAILOR_SYSTEM_PROMPT.format(
        emphasis_rule=_EMPHASIS_RULES.get(mode, _EMPHASIS_RULES["honest"])
    )
    resp = client.messages.create(
        model=settings.claude_model_quality,
        max_tokens=4000,
        system=system_prompt,
        messages=[
            {
                "role": "user",
                "content": (
                    f"BASE RESUME:\n{profile.base_resume_text}\n\n"
                    f"STANDARD ANSWERS (use verbatim where relevant, e.g. work "
                    f"authorization):\n{profile.standard_answers}\n\n"
                    f"JOB TITLE: {job.title} at {job.company}\n"
                    f"JOB DESCRIPTION:\n{job.job_description}\n\n"
                    f"APPLICATION FORM QUESTIONS TO ANSWER:\n{questions_block}"
                ),
            }
        ],
    )
    return _parse_json_response(resp)


def research_company(company: str, job_description: str) -> str:
    client = _get_client()
    resp = client.messages.create(
        model=settings.claude_model_quality,
        max_tokens=1200,
        system=RESEARCH_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"COMPANY: {company}\n\nJOB DESCRIPTION:\n{job_description}",
            }
        ],
    )
    return "".join(block.text for block in resp.content if block.type == "text")


def extract_profile_from_resume(resume_text: str) -> dict:
    """Fast model: pulls contact fields + target titles out of raw resume
    text so the user doesn't have to type them. Never guesses -- missing
    fields come back "" and the UI asks the user for them."""
    client = _get_client()
    resp = client.messages.create(
        model=settings.claude_model_fast,
        max_tokens=600,
        system=EXTRACT_PROFILE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"RESUME:\n{resume_text[:12000]}"}],
    )
    return _parse_json_response(resp)


RANK_BATCH_SIZE = 100  # big boards (Stripe: 600+ roles) overflow a single response, so rank in slices


def _rank_batch(profile: Profile, jobs: list[dict]) -> dict[int, dict]:
    """One fast-model call over a slice of a job board (title + location
    only): classifies each posting's country and gives a rough title-fit
    score against the candidate. This is the cheap coarse filter; the
    precise description-level score happens per job on import (score_match)."""
    client = _get_client()
    lines = "\n".join(f"{j['greenhouse_job_id']} | {j['title']} | {j['location'] or 'unspecified'}" for j in jobs)
    candidate = (
        f"Name: {profile.full_name}\n"
        f"Target titles: {profile.target_titles or 'not specified'}\n"
        f"Resume excerpt:\n{profile.base_resume_text[:2500]}"
    )
    resp = client.messages.create(
        model=settings.claude_model_fast,
        max_tokens=3000,
        system=RANK_BOARD_SYSTEM_PROMPT.format(countries=", ".join(BOARD_COUNTRIES)),
        messages=[{"role": "user", "content": f"CANDIDATE:\n{candidate}\n\nPOSTINGS (id | title | location):\n{lines}"}],
    )
    parsed = _parse_json_response(resp)
    result: dict[int, dict] = {}
    for entry in parsed.get("jobs", []):
        try:
            job_id, country, fit = entry
            result[int(job_id)] = {"country": str(country), "fit": max(0, min(100, int(fit)))}
        except (TypeError, ValueError):
            continue
    return result


async def rank_board_jobs(profile: Profile, jobs: list[dict]) -> tuple[dict[int, dict], list[str]]:
    """Ranks a whole board by running _rank_batch over 100-posting slices
    concurrently (each in a worker thread, since the SDK client is sync).
    One bad slice doesn't sink the rest: returns (merged ranking, errors)."""
    import asyncio

    chunks = [jobs[i : i + RANK_BATCH_SIZE] for i in range(0, len(jobs), RANK_BATCH_SIZE)]

    async def run(chunk: list[dict]):
        try:
            return await asyncio.to_thread(_rank_batch, profile, chunk), None
        except (RuntimeError, AnthropicError) as exc:
            return {}, str(exc)

    merged: dict[int, dict] = {}
    errors: list[str] = []
    for ranking, err in await asyncio.gather(*(run(c) for c in chunks)):
        merged.update(ranking)
        if err:
            errors.append(err)
    return merged, errors


def chat(message: str, context: str) -> str:
    client = _get_client()
    resp = client.messages.create(
        model=settings.claude_model_quality,
        max_tokens=1000,
        system=ASSISTANT_SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"CONTEXT:\n{context}\n\nUSER MESSAGE:\n{message}",
            }
        ],
    )
    return "".join(block.text for block in resp.content if block.type == "text")


def _parse_json_response(resp) -> dict:
    text = "".join(block.text for block in resp.content if block.type == "text")
    try:
        return json.loads(_strip_code_fence(text))
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Claude did not return valid JSON. Raw response:\n{text}"
        ) from exc


def _strip_code_fence(text: str) -> str:
    """Despite being told to return ONLY JSON, the model sometimes wraps it
    in a ```json ... ``` fence anyway -- strip one off if present."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.split("\n")[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines)
