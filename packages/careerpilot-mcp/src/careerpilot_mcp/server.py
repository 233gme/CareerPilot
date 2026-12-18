"""Единый CareerPilot MCP (T029): интерфейс инструментов Hermes.

Делегирует платформенную логику адаптерам (`adapter_upwork`, `adapter_linkedin`);
собственной бизнес-логики и записей в общие хранилища НЕ содержит (FR-008/FR-010).
Набор инструментов == contracts/mcp-tools.md: 15 Upwork + 4 LinkedIn; имена сохранены;
`linkedin_upwork_search` и поле `filtered` отсутствуют (решение аудита паритета
2026-12-16). Сигнатуры Upwork-инструментов сохранены для паритета вызовов Hermes.
"""
import argparse
import sys
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from adapter_linkedin import platform as li
from adapter_upwork import platform as up
from adapter_linkedin.tools.jobs import JobDetailsParams

mcp = FastMCP(
    name="careerpilot-mcp",
    instructions=(
        "CareerPilot unified MCP: Upwork + LinkedIn job search, filtering, details, "
        "proposals, messages via adapters; no shared-store writes (FR-010)."
    ),
)

# ============================================================================
# Upwork tools (15; сигнатуры сохранены — паритет вызовов Hermes)
# ============================================================================


@mcp.tool()
async def upwork_search_jobs(
    query: Annotated[str, Field(description="Search keywords")],
    category: Annotated[str | None, Field(description="Job category filter")] = None,
    budget_min: Annotated[int | None, Field(description="Minimum budget in USD")] = None,
    budget_max: Annotated[int | None, Field(description="Maximum budget in USD")] = None,
    experience_level: Annotated[
        str | None, Field(description="Experience level: entry, intermediate, or expert")
    ] = None,
    job_type: Annotated[str | None, Field(description="Job type: hourly or fixed")] = None,
    limit: Annotated[int, Field(description="Maximum number of results", ge=1, le=50)] = 20,
    dedup: Annotated[
        bool, Field(description="Skip already-seen URLs (read-only; NO dead_urls writes)")
    ] = True,
) -> list[dict]:
    """Search jobs on Upwork. dedup filters seen URLs WITHOUT recording them."""
    return await up.search_jobs_adapter(
        query, category, budget_min, budget_max, experience_level, job_type, limit, dedup
    )


@mcp.tool()
async def upwork_filter_jobs(job: dict) -> dict:
    """Filter one Upwork job (hard filters + Match). Pending is NOT recorded here."""
    return up.filter_job_decision(job)


@mcp.tool()
async def upwork_get_job_details(
    job_url: Annotated[str, Field(description="Full Upwork job URL or job ID")]
) -> dict:
    """Detailed information about a specific Upwork job posting."""
    return await up.get_job_details_adapter(job_url)


@mcp.tool()
async def upwork_list_job_links(
    query: Annotated[str, Field(description="Search keywords")],
    job_type: Annotated[str | None, Field(description="Job type: hourly or fixed")] = None,
    limit: Annotated[int, Field(description="Maximum number of results", ge=1, le=100)] = 50,
) -> list[dict]:
    """Extract job links from Upwork search results (listing mode)."""
    return await up.list_job_links_adapter(query, job_type, limit)


@mcp.tool()
async def remote_ok_fetch(
    limit: Annotated[int, Field(description="Maximum number of jobs", ge=1, le=100)] = 50,
    tags: Annotated[list[str] | None, Field(description="Filter by tags")] = None,
    filter_jobs: Annotated[bool, Field(description="Apply hard filters + Match")] = False,
) -> list[dict]:
    """Fetch jobs from RemoteOK public API (no browser needed)."""
    return await up.remote_ok_fetch_adapter(limit, tags, filter_jobs)


@mcp.tool()
async def weworkremotely_fetch(
    limit: Annotated[int, Field(description="Maximum number of jobs", ge=1, le=100)] = 50,
    category: Annotated[str | None, Field(description="Filter by category")] = None,
    filter_jobs: Annotated[bool, Field(description="Apply hard filters + Match")] = False,
) -> list[dict]:
    """Fetch jobs from We Work Remotely RSS feed (no browser needed)."""
    return await up.weworkremotely_fetch_adapter(limit, category, filter_jobs)


@mcp.tool()
async def all_remote_boards_fetch(
    limit: Annotated[int, Field(description="Maximum jobs per source", ge=1, le=50)] = 30,
    tags: Annotated[list[str] | None, Field(description="Filter tags (for RemoteOK)")] = None,
) -> dict[str, list[dict]]:
    """Fetch jobs from all remote job boards."""
    return await up.all_remote_boards_fetch_adapter(limit, tags)


@mcp.tool()
async def upwork_get_my_profile() -> dict:
    """Get your Upwork freelancer profile information."""
    return await up.get_my_profile_adapter()


@mcp.tool()
async def upwork_get_connects_balance() -> dict:
    """Get current Upwork Connects balance."""
    return await up.get_connects_balance_adapter()


@mcp.tool()
async def upwork_get_profile_stats() -> dict:
    """Get profile statistics including earnings and work history."""
    return await up.get_profile_stats_adapter()


@mcp.tool()
async def upwork_get_proposals(
    status: Annotated[str, Field(description="Filter by status: active, submitted, archived, or all")] = "active",
    limit: Annotated[int, Field(description="Maximum number of results", ge=1, le=50)] = 20,
) -> list[dict]:
    """Get your submitted proposals on Upwork."""
    return await up.get_proposals_adapter(status, limit)


@mcp.tool()
async def upwork_get_proposal_details(
    proposal_url: Annotated[str, Field(description="URL to the proposal")]
) -> dict:
    """Get detailed information about a specific proposal."""
    return await up.get_proposal_details_adapter(proposal_url)


@mcp.tool()
async def upwork_submit_proposal(
    job_url: Annotated[str, Field(description="Full Upwork job URL")],
    cover_letter: Annotated[str, Field(description="Cover letter content")],
    rate: Annotated[float | None, Field(description="Proposed hourly rate")] = None,
    bid: Annotated[float | None, Field(description="Bid amount (fixed-price)")] = None,
    answers: Annotated[list[str] | None, Field(description="Answers to screening questions")] = None,
) -> dict:
    """Submit a proposal (sensitive: spends Connects)."""
    return await up.submit_proposal_adapter(job_url, cover_letter, rate, bid, answers)


@mcp.tool()
async def upwork_withdraw_proposal(
    proposal_url: Annotated[str, Field(description="URL to the proposal to withdraw")]
) -> dict:
    """Withdraw a submitted proposal."""
    return await up.withdraw_proposal_adapter(proposal_url)


@mcp.tool()
async def upwork_get_messages(
    room_id: Annotated[str | None, Field(description="Specific chat room ID or URL")] = None,
    unread_only: Annotated[bool, Field(description="Only show unread messages")] = False,
    limit: Annotated[int, Field(description="Maximum conversations to return", ge=1, le=50)] = 20,
) -> list[dict]:
    """Get messages from Upwork inbox."""
    return await up.get_messages_adapter(room_id, unread_only, limit)


# ============================================================================
# LinkedIn tools (4; MCP-именование по эндпоинтам :8932; без `filtered`)
# ============================================================================


@mcp.tool()
async def linkedin_search_jobs(
    keywords: Annotated[str, Field(description="Search keywords")],
    location: Annotated[str, Field(description="Location")] = "",
    distance: Annotated[int, Field(description="Radius km")] = 25,
    time_posted: Annotated[str, Field(description="Time posted filter")] = "any",
    job_type: Annotated[str, Field(description="Job type")] = "",
    experience_level: Annotated[str, Field(description="Experience level")] = "",
    work_type: Annotated[str, Field(description="Work type (onsite/hybrid/remote)")] = "",
    easy_apply: Annotated[bool, Field(description="Easy Apply only")] = False,
    limit: Annotated[int, Field(description="Maximum results")] = 20,
    dedup: Annotated[
        bool, Field(description="Skip already-seen URLs (read-only; NO dead_urls writes)")
    ] = True,
) -> dict:
    """Paginated LinkedIn guest-API search. Response has NO `filtered` field."""
    req = {
        "keywords": keywords, "location": location, "distance": distance,
        "time_posted": time_posted, "job_type": job_type,
        "experience_level": experience_level, "work_type": work_type,
        "easy_apply": easy_apply, "limit": limit, "dedup": dedup,
    }
    return await li.search_jobs_adapter(req)


@mcp.tool()
async def linkedin_search_jobs_direct(
    keywords: Annotated[str, Field(description="Search keywords")],
    location: Annotated[str, Field(description="Location")] = "",
    distance: Annotated[int, Field(description="Radius km")] = 25,
    time_posted: Annotated[str, Field(description="Time posted filter")] = "any",
    job_type: Annotated[str, Field(description="Job type")] = "",
    experience_level: Annotated[str, Field(description="Experience level")] = "",
    work_type: Annotated[str, Field(description="Work type")] = "",
    easy_apply: Annotated[bool, Field(description="Easy Apply only")] = False,
    limit: Annotated[int, Field(description="Maximum results")] = 20,
    dedup: Annotated[bool, Field(description="Read-only seen filter")] = True,
) -> dict:
    """Single-page LinkedIn guest-API search. Response has NO `filtered` field."""
    req = {
        "keywords": keywords, "location": location, "distance": distance,
        "time_posted": time_posted, "job_type": job_type,
        "experience_level": experience_level, "work_type": work_type,
        "easy_apply": easy_apply, "limit": limit, "dedup": dedup,
    }
    return await li.search_jobs_direct_adapter(req)


@mcp.tool()
async def linkedin_get_job_details(
    job_url: Annotated[str, Field(description="LinkedIn job URL or ID")]
) -> dict:
    """Detailed LinkedIn job information."""
    return await li.get_job_details_adapter(JobDetailsParams(job_url=job_url))


@mcp.tool()
async def linkedin_filter_job(job: Annotated[dict, Field(description="Job dict")]) -> dict:
    """Hard-filter one LinkedIn job (Config/Filters/LINKEDIN.md + Match)."""
    return li.filter_job_adapter(job)


# ============================================================================
# CLI entry point
# ============================================================================


def main() -> None:
    parser = argparse.ArgumentParser(prog="careerpilot-mcp")
    parser.add_argument("--http", action="store_true", help="serve over streamable-HTTP")
    parser.add_argument("--port", type=int, default=8933, help="HTTP port (default 8933)")
    args = parser.parse_args()
    if args.http:
        mcp.settings.host = "127.0.0.1"
        mcp.settings.port = args.port
        print(f"CareerPilot MCP (streamable-HTTP) on http://127.0.0.1:{args.port}/mcp",
              file=sys.stderr)
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()