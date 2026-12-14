"""Upwork MCP Server - Main entry point."""

import argparse
import asyncio
import sys
from typing import Annotated
from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .browser.client import get_browser, close_browser, UpworkBrowser
from .browser.auth import login_interactive, check_session, logout
from .tools.jobs import (
    JobSearchParams, 
    JobDetailsParams, 
    search_jobs, 
    get_job_details,
    list_job_links,
)
from .tools.remote_boards import (
    fetch_remoteok,
    fetch_weworkremotely,
    fetch_all_remote_boards,
)
from .tools.profile import get_my_profile, get_connects_balance, get_profile_stats
from .tools.proposals import (
    ProposalsParams,
    SubmitProposalParams,
    get_proposals,
    get_proposal_details,
    submit_proposal,
    withdraw_proposal,
)
from .tools.messages import (
    MessagesParams,
    SendMessageParams,
    get_messages,
    get_conversation_messages,
    send_message,
    get_unread_count,
)
from .tools.contracts import (
    ContractsParams,
    get_contracts,
    get_contract_details,
    get_work_diary,
)
from dedup import DedupStore
from filtering import filter_job, PendingStore

# Initialize FastMCP server
mcp = FastMCP(
    name="upwork-mcp",
    instructions="Upwork MCP Server - Search jobs, manage proposals, messages, and contracts via browser automation",
)


# ============================================================================
# Job Tools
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
    dedup: Annotated[bool, Field(description="Skip URLs already seen (dead_urls.json) and mark results as seen")] = True,
) -> list[dict]:
    """Search for jobs on Upwork matching the specified criteria.

    Returns a list of job summaries with title, budget, client info, and URL.
    With dedup=True (default), already-seen URLs are filtered out and all
    found URLs are recorded in dead_urls.json.
    """
    params = JobSearchParams(
        query=query,
        category=category,
        budget_min=budget_min,
        budget_max=budget_max,
        experience_level=experience_level,
        job_type=job_type,
        limit=limit,
    )
    jobs = await search_jobs(params)
    if dedup:
        store = DedupStore()
        new_jobs = store.filter_new(jobs)
        store.mark_seen([j.get("url", "") for j in jobs if j.get("url")])
        store.save()
        return new_jobs
    return jobs


@mcp.tool()
async def upwork_filter_jobs(job: dict) -> dict:
    """Filter one Upwork job: hard filters (Config/Filters/UPWORK.md, 7 criteria)
    then Match (agent-scored via filtering score CLI). Statuses: pass / skip / pending.
    Pending is not a positive result — re-process via `python -m filtering.cli retry`.
    """
    decision = filter_job(job, source="upwork")
    if decision.status.value == "pending":
        store = PendingStore()
        store.add(job, "upwork", decision.stage, decision.reasons)
    return decision.to_dict()


@mcp.tool()
async def upwork_get_job_details(
    job_url: Annotated[str, Field(description="Full Upwork job URL or job ID")]
) -> dict:
    """Get detailed information about a specific Upwork job posting.

    Returns comprehensive job details including description, client history,
    skills required, and application requirements.
    """
    params = JobDetailsParams(job_url=job_url)
    return await get_job_details(params)


@mcp.tool()
async def upwork_list_job_links(
    query: Annotated[str, Field(description="Search keywords")],
    job_type: Annotated[str | None, Field(description="Job type: hourly or fixed")] = None,
    limit: Annotated[int, Field(description="Maximum number of results", ge=1, le=100)] = 50,
) -> list[dict]:
    """Extract job links from Upwork search results (listing mode).

    Returns list of {title, url} dicts without full details.
    Faster than search_jobs when only links are needed.
    """
    params = JobSearchParams(
        query=query,
        job_type=job_type,
        limit=limit,
    )
    return await list_job_links(params)


# ============================================================================
# Remote Job Boards Tools
# ============================================================================

@mcp.tool()
async def remote_ok_fetch(
    limit: Annotated[int, Field(description="Maximum number of jobs", ge=1, le=100)] = 50,
    tags: Annotated[list[str] | None, Field(description="Filter by tags (e.g., ['backend', 'python'])")] = None,
    filter_jobs: Annotated[bool, Field(description="Apply hard filters + Match (Config/Filters/REMOTEOK.md)")] = False,
) -> list[dict]:
    """Fetch jobs from RemoteOK public API.
    
    Returns jobs with title, company, url, salary, location.
    No browser needed — direct API call.
    With filter_jobs=True returns filtering decisions (pass/skip/pending)
    instead of raw jobs.
    """
    jobs = await fetch_remoteok(limit, tags)
    if filter_jobs:
        from .remote_boards import filter_fetched_jobs
        return filter_fetched_jobs(jobs, "remoteok")
    return jobs


@mcp.tool()
async def weworkremotely_fetch(
    limit: Annotated[int, Field(description="Maximum number of jobs", ge=1, le=100)] = 50,
    category: Annotated[str | None, Field(description="Filter by category (e.g., 'programming')")] = None,
    filter_jobs: Annotated[bool, Field(description="Apply hard filters + Match (Config/Filters/WE_WORK_REMOTELY.md)")] = False,
) -> list[dict]:
    """Fetch jobs from We Work Remotely RSS feed.
    
    Returns jobs with title, company, url, location.
    No browser needed — direct RSS parse.
    With filter_jobs=True returns filtering decisions (pass/skip/pending)
    instead of raw jobs.
    """
    jobs = await fetch_weworkremotely(limit, category)
    if filter_jobs:
        from .remote_boards import filter_fetched_jobs
        return filter_fetched_jobs(jobs, "weworkremotely")
    return jobs


@mcp.tool()
async def all_remote_boards_fetch(
    limit: Annotated[int, Field(description="Maximum jobs per source", ge=1, le=50)] = 30,
    tags: Annotated[list[str] | None, Field(description="Filter tags (for RemoteOK)")] = None,
) -> dict[str, list[dict]]:
    """Fetch jobs from all remote job boards (RemoteOK, WWR, Remote.com).
    
    Returns dict with source names as keys and job lists as values.
    """
    return await fetch_all_remote_boards(limit, tags)


# ============================================================================
# Profile Tools
# ============================================================================


@mcp.tool()
async def upwork_get_my_profile() -> dict:
    """Get your Upwork freelancer profile information.

    Returns profile data including name, title, hourly rate, JSS score,
    availability status, and skill tags.
    """
    return await get_my_profile()


@mcp.tool()
async def upwork_get_connects_balance() -> dict:
    """Get current Upwork Connects balance.

    Returns the number of available connects.
    """
    return await get_connects_balance()


@mcp.tool()
async def upwork_get_profile_stats() -> dict:
    """Get profile statistics including earnings and work history.

    Returns stats like total earnings, hours worked, jobs completed.
    """
    return await get_profile_stats()


# ============================================================================
# Proposal Tools
# ============================================================================


@mcp.tool()
async def upwork_get_proposals(
    status: Annotated[
        str, Field(description="Filter by status: active, submitted, archived, or all")
    ] = "active",
    limit: Annotated[int, Field(description="Maximum number of results", ge=1, le=50)] = 20,
) -> list[dict]:
    """Get your submitted proposals on Upwork.

    Returns a list of proposals with job title, status, bid amount, and dates.
    """
    params = ProposalsParams(status=status, limit=limit)
    return await get_proposals(params)


@mcp.tool()
async def upwork_get_proposal_details(
    proposal_url: Annotated[str, Field(description="URL to the proposal")]
) -> dict:
    """Get detailed information about a specific proposal.

    Returns details including cover letter, bid, and any messages.
    """
    return await get_proposal_details(proposal_url)


@mcp.tool()
async def upwork_submit_proposal(
    job_url: Annotated[str, Field(description="Full Upwork job URL")],
    cover_letter: Annotated[str, Field(description="Cover letter content")],
    rate: Annotated[float | None, Field(description="Proposed hourly rate (for hourly jobs)")] = None,
    bid: Annotated[float | None, Field(description="Bid amount (for fixed-price jobs)")] = None,
    answers: Annotated[list[str] | None, Field(description="Answers to screening questions")] = None,
) -> dict:
    """Submit a proposal to an Upwork job.

    IMPORTANT: This is a sensitive action that will spend Connects.
    Make sure the cover letter and rate/bid are correct before submitting.

    Returns submission status and connects used.
    """
    params = SubmitProposalParams(
        job_url=job_url,
        cover_letter=cover_letter,
        rate=rate,
        bid=bid,
        answers=answers,
    )
    return await submit_proposal(params)


@mcp.tool()
async def upwork_withdraw_proposal(
    proposal_url: Annotated[str, Field(description="URL to the proposal to withdraw")]
) -> dict:
    """Withdraw a submitted proposal.

    Returns withdrawal status.
    """
    return await withdraw_proposal(proposal_url)


# ============================================================================
# Message Tools
# ============================================================================


@mcp.tool()
async def upwork_get_messages(
    room_id: Annotated[str | None, Field(description="Specific chat room ID or URL")] = None,
    unread_only: Annotated[bool, Field(description="Only show unread messages")] = False,
    limit: Annotated[int, Field(description="Maximum conversations to return", ge=1, le=50)] = 20,
) -> list[dict]:
    """Get messages from Upwork inbox.

    Returns a list of conversations with last message, sender info, and unread status.
    """
    params = MessagesParams(room_id=room_id, unread_only=unread_only, limit=limit)
    return await get_messages(params)


@mcp.tool()
async def upwork_get_conversation(
    room_id: Annotated[str, Field(description="Chat room ID or URL")],
    limit: Annotated[int, Field(description="Maximum messages to return", ge=1, le=100)] = 50,
) -> dict:
    """Get all messages in a specific conversation.

    Returns conversation details with full message history.
    """
    return await get_conversation_messages(room_id, limit)


@mcp.tool()
async def upwork_send_message(
    room_id: Annotated[str, Field(description="Chat room ID or URL")],
    message: Annotated[str, Field(description="Message content to send")],
) -> dict:
    """Send a message in an Upwork conversation.

    Returns send status.
    """
    params = SendMessageParams(room_id=room_id, message=message)
    return await send_message(params)


@mcp.tool()
async def upwork_get_unread_count() -> dict:
    """Get count of unread messages.

    Returns total unread message count.
    """
    return await get_unread_count()


# ============================================================================
# Contract Tools
# ============================================================================


@mcp.tool()
async def upwork_get_contracts(
    status: Annotated[str, Field(description="Filter by status: active, ended, or all")] = "active",
    limit: Annotated[int, Field(description="Maximum number of results", ge=1, le=50)] = 20,
) -> list[dict]:
    """Get your Upwork contracts.

    Returns a list of contracts with client name, job title, status, and earnings.
    """
    params = ContractsParams(status=status, limit=limit)
    return await get_contracts(params)


@mcp.tool()
async def upwork_get_contract_details(
    contract_url: Annotated[str, Field(description="URL to the contract")]
) -> dict:
    """Get detailed information about a specific contract.

    Returns full contract details including milestones, hours logged, and feedback.
    """
    return await get_contract_details(contract_url)


@mcp.tool()
async def upwork_get_work_diary(
    contract_url: Annotated[str, Field(description="URL to the contract")],
    week_offset: Annotated[int, Field(description="0 for current week, 1 for last week, etc.")] = 0,
) -> dict:
    """Get work diary entries for a contract.

    Returns work diary with daily hours and earnings.
    """
    return await get_work_diary(contract_url, week_offset)


# ============================================================================
# Session Tools
# ============================================================================


@mcp.tool()
async def upwork_check_session() -> dict:
    """Check if the current Upwork session is valid.

    Returns session status and whether re-login is needed.
    """
    browser = get_browser()
    try:
        await browser.start()
        logged_in = await browser.is_logged_in()
        return {
            "logged_in": logged_in,
            "message": "Session is valid" if logged_in else "Session expired. Run 'uvx upwork-mcp --login' to authenticate.",
        }
    except Exception as e:
        return {"logged_in": False, "error": str(e)}


@mcp.tool()
async def upwork_close_session() -> dict:
    """Close browser session and cleanup resources.

    Call this when you're done using Upwork tools to free up resources.
    """
    await close_browser()
    return {"status": "closed", "message": "Browser session closed successfully"}


# ============================================================================
# CLI Entry Point
# ============================================================================


def main():
    """Main entry point for CLI."""
    parser = argparse.ArgumentParser(
        description="Upwork MCP Server - Browser automation for Upwork",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  upwork-mcp --login        Open browser for manual login
  upwork-mcp --check        Check if session is valid
  upwork-mcp --logout       Clear saved session
  upwork-mcp                Start MCP server (stdio, default)
  upwork-mcp --http         Start MCP server over streamable-HTTP (:8931/mcp)
        """,
    )

    parser.add_argument(
        "--login",
        action="store_true",
        help="Open browser for manual login to Upwork",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check if current session is valid",
    )
    parser.add_argument(
        "--logout",
        action="store_true",
        help="Clear saved session",
    )
    parser.add_argument(
        "--no-headless",
        action="store_true",
        help="Show browser window (for debugging)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30000,
        help="Page timeout in milliseconds (default: 30000)",
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="Serve MCP over streamable-HTTP instead of stdio",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8931,
        help="Port for --http mode (default: 8931)",
    )

    args = parser.parse_args()

    if args.login:
        asyncio.run(login_interactive())
        return

    if args.check:
        async def check():
            result = await check_session()
            if result:
                print("✓ Session is valid")
            else:
                print("✗ Session expired or invalid")
                print("  Run 'uvx upwork-mcp --login' to authenticate")

        asyncio.run(check())
        return

    if args.logout:
        asyncio.run(logout())
        return

    # Initialize browser with settings
    browser = UpworkBrowser(
        headless=not args.no_headless,
        timeout=args.timeout,
    )

    if args.http:
        transport = "streamable-http"
        mcp.settings.host = "127.0.0.1"
        mcp.settings.port = args.port
        print(
            f"Upwork MCP (streamable-HTTP) on http://127.0.0.1:{args.port}/mcp",
            file=sys.stderr,
        )
    else:
        transport = "stdio"

    # Run MCP server
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
