# Personal Job Agent

A local, web-based MVP of an AI job-application agent (the kind of thing
[Tsenta](https://tsenta.com) does, but self-hosted and yours). Add a
Greenhouse job posting, let Claude tailor your resume/cover letter/answers
against it, watch Playwright fill the real application form, review a
screenshot, then submit by hand.

**Nothing auto-submits by default.** `DRY_RUN`/`ALLOW_REAL_SUBMIT` in
`.env` control that, see `backend/.env.example` for exactly what each
flag does and why the defaults are what they are.

## Why it's built this way

The hard part of this problem isn't the AI, Claude tailoring a resume is
cheap and reliable. It's reliably filling arbitrary web forms across ATS
platforms. That needs a real browser engine (Playwright), which is a
server-side capability, not something that runs natively on a phone, so
this ships as a local web app with a FastAPI backend, not a native app.

Supported ATS platforms: **Greenhouse** and **Lever** are fully
implemented on a shared, generic form scanner (`automation/dom_utils.py`)
that reads real label/input associations from the live DOM rather than
hardcoding each site's wrapper class names, which aren't documented and
change without notice. **Workday** is intentionally partial, see
`automation/workday.py`'s module docstring for exactly why (per-tenant
theming, multi-step wizards, heavier bot detection); it fills whatever
step is currently loaded and stops, rather than guessing its way through
a wizard blind. Ashby/SmartRecruiters/etc. can be added the same way, by
implementing the `ATSAutomation` interface in `automation/base.py`.

One rule applies across every ATS module: **radio/checkbox questions are
never auto-answered.** This is exactly the shape ATS forms use for "Are
you legally authorized to work?" / "Will you require sponsorship?",
questions where a wrong guess is a much worse outcome than asking you to
fill in one field by hand. They always surface in the dashboard under
"needs your manual attention," regardless of whether the form marks them
required.

## Setup

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

cp .env.example .env
# edit .env: paste your ANTHROPIC_API_KEY (console.anthropic.com)

uvicorn app.main:app --reload
```

Open **http://localhost:8000**. That's the whole app, backend and
dashboard served from one process.

## Host it privately

The same app runs as a **private, single-user instance** on any server with Docker. Set
`APP_PASSWORD` and everything except `/health` sits behind a sign-in page; your Claude key stays
on the server, so nobody else can use it.

```bash
cp backend/.env.example .env
# fill in ANTHROPIC_API_KEY, SECRET_KEY, a long APP_PASSWORD, and (optional) MCP_TOKEN
docker compose up -d          # http://localhost:8000
```

- **Data** (SQLite database and fill screenshots) lives on the `/data` volume and survives
  restarts and redeploys.
- **Browser automation** runs headless Chromium inside the container.
- **Any Docker host works** (Railway, Render with a persistent disk, Fly.io, or a small VPS):
  build from the `Dockerfile`, mount a volume at `/data`, set the variables from `.env`, and
  serve it over HTTPS (`COOKIE_SECURE=true` is the image default).
- **Sign-in** uses an HTTP-only, signed session cookie, with a limit of 10 failed attempts per
  15 minutes per address.

## Use it from Claude (MCP)

An MCP server is built in, so Claude Desktop, Claude Code or any MCP client can work with your
pipeline: "add this posting", "which strong matches haven't I tailored yet?", "tailor job 12",
"show me the cover letter".

| Tool | What it does |
|---|---|
| `pipeline_overview` | Counts by status, average match score, submitted this week |
| `list_jobs` | Saved jobs, filterable by text, status and minimum match score |
| `get_application` | Score, tailored resume, cover letter, answers, fields still needing you |
| `profile_summary`, `list_contacts` | Your preferences and networking contacts |
| `add_job`, `add_contact` | Save a posting (scored automatically) or a contact |
| `tailor_application`, `research_company` | The Claude steps, same as the dashboard buttons |

Plus a `weekly_review` prompt. **Not exposed on purpose:** filling or submitting real application
forms, stored credentials, settings, email and deletes. Those stay in the dashboard, with you.

**Local (stdio):** add to Claude Desktop's `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "job-agent": {
      "command": "/absolute/path/to/Personal-job-agent/backend/.venv/bin/python",
      "args": ["/absolute/path/to/Personal-job-agent/backend/mcp_stdio.py"]
    }
  }
}
```

**Hosted (Streamable HTTP):** set `MCP_TOKEN` and `MCP_ALLOWED_HOSTS`, then point your client at
`https://<your-host>/mcp` with the header `Authorization: Bearer <MCP_TOKEN>`.

## Tests

```bash
cd backend
python -m pytest -q                 # sign-in, sessions, MCP tools (offline, Claude stubbed)
python tests/test_dom_scanner.py    # form scanner against a real browser
```

## Using it

1. **Profile**: paste your base resume as plain text and your standard
   answers (e.g. work authorization status). The tailoring prompt is
   instructed to never invent anything beyond what's here, it only
   re-emphasizes and rephrases.
2. **Add a job**: paste the posting URL, pick the ATS (Greenhouse, Lever,
   or Workday), and the job description.
3. **Tailor with AI**: two Claude calls, a cheap match score (Haiku) and
   a quality tailoring pass (Sonnet) that rewrites your resume/cover
   letter and drafts answers to whatever custom questions are on that
   specific posting.
4. **Fill (dry run)**: Playwright opens the real posting, fills every
   field it can match, and screenshots the result. It never clicks
   Submit. Any required field it couldn't confidently fill is flagged in
   red so you catch it before applying.
5. **You submit by hand** by opening the same posting yourself (the
   dry-run fill doesn't persist across page loads on Greenhouse's end,
   review the screenshot for correctness, then fill/submit the live page).

## What's deliberately not built yet

- **Real auto-submit**: every ATS module's `submit()` raises
  `NotImplementedError` on purpose. Wire it up once you trust fill
  quality across real postings, and read the relevant ATS/employer's
  ToS first.
- **Multi-step Workday wizards**: only the first step gets filled; see
  `automation/workday.py`.
- **Job discovery/scraping**: you add jobs by hand right now. A crawler
  over company career pages is the natural next step, but it's a
  separate, larger piece of work (and each source has its own scraping
  legality/ToS considerations, LinkedIn/Indeed "Easy Apply" flows in
  particular are contractually off-limits to bots, which is why this
  targets ATS pages directly instead; JobRight and similar aggregators
  are only ever a discovery source, since applying still lands on
  LinkedIn or the employer's own ATS one way or another).
- **Ashby / SmartRecruiters / iCIMS / etc.**: not implemented yet. Same
  interface, new file, per ATS, `automation/lever.py` is the shortest
  one to copy from as a template.
- **Resume file generation**: `resume_file_path` in your profile should
  point at an actual PDF/DOCX you maintain yourself for now; the
  tailored resume *text* Claude generates is for your review, not yet
  auto-converted into the uploaded file.

## Project layout

```
backend/app/
  main.py            FastAPI app, mounts routers + serves frontend/
  config.py           env-driven settings incl. the DRY_RUN safety rails
  models.py            Profile / Job / Application tables (SQLite)
  claude_service.py   all Anthropic API calls, model-tiered
  automation/
    base.py            ATSAutomation interface every ATS module implements
    dom_utils.py        generic label/field scanner shared by every module
    common_fill.py       shared fill loop (standard fields / resume / answers)
    greenhouse.py, lever.py, workday.py
  routers/             profile.py, jobs.py, applications.py
  tests/
    test_dom_scanner.py  regression test for the scanner, run: python tests/test_dom_scanner.py
frontend/index.html   single-file dashboard (no build step)
```

## Cost

Match scoring runs on Haiku (cheap, fast); the resume/cover-letter rewrite
runs on Sonnet, once per job you actually pursue, not per job in your
list. Current pricing is at
[docs.claude.com/en/docs/about-claude/models](https://docs.claude.com/en/docs/about-claude/models).
At the volumes here (tens of applications/day), API spend should stay in
the cents-to-low-dollars range per day.
