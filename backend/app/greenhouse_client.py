"""Thin wrapper around Greenhouse's public, unauthenticated job-board API.

Every company on Greenhouse has a "board token" -- the slug in
https://boards.greenhouse.io/<token> -- and a read-only JSON API at
https://boards-api.greenhouse.io/v1/boards/<token>/jobs that lists every
open posting. No API key required; this is the same data the public
careers page renders.
"""
import httpx

_BASE = "https://boards-api.greenhouse.io/v1/boards"


async def list_board_jobs(token: str) -> list[dict]:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(f"{_BASE}/{token}/jobs")
        resp.raise_for_status()
        return resp.json().get("jobs", [])


async def get_board_job(token: str, job_id: int) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(f"{_BASE}/{token}/jobs/{job_id}")
        resp.raise_for_status()
        return resp.json()
