"""LinkedIn MCP HTTP server."""

import sys
import os
import asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Any

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from linkedin_mcp.tools.filter import default_filter, LinkedInFilterResult
from linkedin_mcp.tools.jobs import (
    JobSearchParams,
    JobDetailsParams,
    search_jobs,
    search_jobs_paginated,
    get_job_details,
)
from dedup import DedupStore


app = FastAPI(title="LinkedIn MCP Server", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Request/Response Models ---

class SearchRequest(BaseModel):
    keywords: str
    location: str = ""
    distance: int = 25
    time_posted: str = "any"
    job_type: str = ""
    experience_level: str = ""
    work_type: str = ""
    easy_apply: bool = False
    limit: int = 20
    dedup: bool = True


def _apply_dedup(jobs: list[dict], enabled: bool) -> list[dict]:
    """Filter out seen URLs and record all found URLs in dead_urls.json."""
    if not enabled:
        return jobs
    store = DedupStore()
    new_jobs = store.filter_new(jobs)
    store.mark_seen([j.get("url", "") for j in jobs if j.get("url")])
    store.save()
    return new_jobs


class FilterRequest(BaseModel):
    job: dict


class SearchUpworkRequest(BaseModel):
    query: str
    experience_level: str | None = None
    job_type: str | None = None
    limit: int = 10


class SearchResponse(BaseModel):
    success: bool
    data: list[dict]
    error: str | None = None
    filtered: list[dict] = []


class FilterResponse(BaseModel):
    success: bool
    data: list[dict]
    error: str | None = None


class UpworkSearchResponse(BaseModel):
    success: bool
    data: list[dict]
    error: str | None = None


# --- Endpoints ---

@app.get("/health")
async def health():
    return {"status": "ok", "service": "linkedin-mcp"}


@app.post("/jobs/search")
async def api_search_jobs(req: SearchRequest):
    """Search LinkedIn jobs with filters."""
    try:
        search_params = JobSearchParams(
            keywords=req.keywords,
            location=req.location,
            distance=req.distance,
            time_posted=req.time_posted,
            job_type=req.job_type,
            experience_level=req.experience_level,
            work_type=req.work_type,
            easy_apply=req.easy_apply,
            limit=req.limit,
        )
        jobs = await search_jobs_paginated(search_params)
        return SearchResponse(success=True, data=_apply_dedup(jobs, req.dedup))
    except Exception as e:
        return SearchResponse(success=False, data=[], error=str(e))


@app.post("/jobs/search-direct")
async def api_search_jobs_direct(req: SearchRequest):
    """Search LinkedIn jobs without pagination (single page)."""
    try:
        search_params = JobSearchParams(
            keywords=req.keywords,
            location=req.location,
            distance=req.distance,
            time_posted=req.time_posted,
            job_type=req.job_type,
            experience_level=req.experience_level,
            work_type=req.work_type,
            easy_apply=req.easy_apply,
            limit=req.limit,
        )
        jobs = await search_jobs(search_params)
        return SearchResponse(success=True, data=_apply_dedup(jobs, req.dedup))
    except Exception as e:
        return SearchResponse(success=False, data=[], error=str(e))


@app.post("/jobs/details")
async def api_get_job_details(req: JobDetailsParams):
    """Get detailed job information."""
    try:
        job = await get_job_details(req)
        return {"success": True, "data": job}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/jobs/filter")
async def api_filter_jobs(req: FilterRequest):
    """Filter a job using 5-Point Check."""
    try:
        result = default_filter.filter(req.job)
        return {
            "success": True,
            "data": {
                "url": result.url,
                "score": result.score,
                "passed": result.passed,
                "checks": result.checks.model_dump(),
                "skip_reason": result.skip_reason,
                "hook_text": result.hook_text,
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/upwork/search")
async def api_search_upwork(req: SearchUpworkRequest):
    """Search Upwork jobs — placeholder (needs upwork-mcp running separately)."""
    return UpworkSearchResponse(success=False, data=[], error="upwork-mcp server required")


# --- Main ---

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8932)
