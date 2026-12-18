"""Job search and details tools for Upwork MCP."""

import re
import asyncio
import urllib.parse
from pydantic import BaseModel, Field
from shared_browser.cloudflare import with_cloudflare_retry
from ..browser.client import get_upwork_session
from .utils import (
    extract_jsonld,
    check_cloudflare,
    validate_url,
    extract_job_links,
)


class JobSearchParams(BaseModel):
    """Parameters for job search."""
    query: str = Field(description="Search keywords")
    experience_level: str | None = Field(
        default=None,
        description="Experience level: entry, intermediate, or expert"
    )
    job_type: str | None = Field(
        default=None,
        description="Job type: hourly or fixed"
    )
    limit: int = Field(default=10, ge=1, le=50, description="Maximum number of results")


class JobDetailsParams(BaseModel):
    """Parameters for getting job details."""
    job_url: str = Field(description="Full Upwork job URL or job ID")


def parse_budget(text: str) -> dict:
    """Parse an Upwork budget string into structured fields (D6 fix, 2026-12-12).

    'Hourly: $10-$40'  -> {'budget_type': 'hourly', 'hourly_range': {'min': 10.0, 'max': 40.0}}
    'Hourly: $30'      -> {'budget_type': 'hourly', 'hourly_range': {'min': 30.0, 'max': 30.0}}
    'Fixed: $500'      -> {'budget_type': 'fixed', 'fixed_amount': 500.0}
    'Fixed-price'      -> {'budget_type': 'fixed', 'fixed_amount': None}
    Unrecognised/empty -> {} (caller keeps raw text only)
    """
    if not text:
        return {}
    low = text.lower()
    amounts = [float(m.replace(",", "")) for m in re.findall(r"\$([\d,]+(?:\.\d+)?)", text)]
    if "fixed" in low:
        return {"budget_type": "fixed", "fixed_amount": amounts[0] if amounts else None}
    if "hourly" in low or "/hr" in low or "/hour" in low:
        if len(amounts) >= 2:
            return {
                "budget_type": "hourly",
                "hourly_range": {"min": min(amounts[0], amounts[1]), "max": max(amounts[0], amounts[1])},
            }
        if amounts:
            return {"budget_type": "hourly", "hourly_range": {"min": amounts[0], "max": amounts[0]}}
        return {"budget_type": "hourly"}
    return {}


def parse_spendings(text: str) -> bool | None:
    """Client spendings widget → hire_history proxy (D5 fix, 2026-12-12).

    '$9K+ spent' -> True (past spend implies at least one hire)
    '$0 spent'   -> False
    unparseable  -> None (→ Unknown in the filter, never a silent pass)
    """
    if not text:
        return None
    m = re.search(r"\$([\d,.]+)\s*([KMB]?)", text, re.IGNORECASE)
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    mult = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get(m.group(2).upper(), 1)
    return value * mult > 0


def parse_proposals_tier(text: str) -> dict | None:
    """Proposals tier widget → structured range (D5 fix, 2026-12-12).

    '10 to 15'      -> {'min': 10, 'max': 15}
    'More than 20'  -> {'more_than': 20}
    '20+'           -> {'more_than': 20}
    unrecognised    -> None
    """
    if not text:
        return None
    low = text.lower().strip()
    m = re.match(r"(\d+)\s*to\s*(\d+)", low)
    if m:
        return {"min": int(m.group(1)), "max": int(m.group(2))}
    m = re.match(r"more than\s*(\d+)", low) or re.match(r"(\d+)\s*\+", low)
    if m:
        return {"more_than": int(m.group(1))}
    return None


async def _search_jobs_impl(params: JobSearchParams) -> list[dict]:
    """Search for jobs on Upwork matching the specified criteria.

    Returns a list of job summaries with title, budget, and URL.
    """
    session = get_upwork_session()
    page = await session.page()

    # Build search URL
    base_url = "https://www.upwork.com/nx/find-work/best-matches"
    query_params = {"q": params.query}

    if params.job_type:
        query_params["t"] = "0" if params.job_type.lower() == "hourly" else "1"

    if params.experience_level:
        level_map = {"entry": "1", "intermediate": "2", "expert": "3"}
        level = level_map.get(params.experience_level.lower())
        if level:
            query_params["contractor_tier"] = level

    url = f"{base_url}?{urllib.parse.urlencode(query_params)}"
    
    # SSRF validation
    ssrf_error = validate_url(url)
    if ssrf_error:
        return [{"error": ssrf_error["error"], "code": ssrf_error["code"]}]
    
    await page.goto(url, wait_until="domcontentloaded")
    await asyncio.sleep(2)
    
    # Cloudflare detection
    cf_error = await check_cloudflare(page)
    if cf_error:
        return [cf_error]

    jobs = []

    # Get job sections (each section contains one job)
    sections = await page.query_selector_all("section")

    for section in sections[:params.limit * 2]:  # Check more sections
        try:
            job = {}

            # Get title from h3 or h4 link
            title_link = await section.query_selector("h3 a, h4 a")
            if not title_link:
                continue

            title = await title_link.text_content()
            href = await title_link.get_attribute("href")

            if not title or not href or "/jobs/" not in href:
                continue

            job["title"] = title.strip()
            job["url"] = f"https://www.upwork.com{href}" if href.startswith("/") else href

            # Get description snippet
            desc_el = await section.query_selector("p, [data-test='job-description-text']")
            if desc_el:
                desc = await desc_el.text_content()
                if desc:
                    job["description"] = desc.strip()[:300]

            # Get budget/rate info
            for sel in ["strong", "span"]:
                els = await section.query_selector_all(sel)
                for el in els:
                    text = await el.text_content()
                    if text and ("$" in text or "hourly" in text.lower() or "fixed" in text.lower()):
                        job["budget"] = text.strip()
                        # D6 fix (2026-12-12): structured budget fields for the
                        # filtering contract (hourly_range / fixed_amount)
                        job.update(parse_budget(text.strip()))
                        break
                if "budget" in job:
                    break

            # D5 fix (2026-12-12): client widgets from the listing tile
            client = {}
            pay_el = await section.query_selector("[data-test='payment-verification-status']")
            if pay_el:
                pay_text = (await pay_el.text_content() or "").lower()
                client["payment_verified"] = "verified" in pay_text and "not" not in pay_text
            country_el = await section.query_selector("[data-test='client-country']")
            if country_el:
                country = (await country_el.text_content() or "").strip()
                if country:
                    client["location"] = country
            spend_el = await section.query_selector("[data-test='client-spendings']")
            if spend_el:
                hire = parse_spendings(await spend_el.text_content() or "")
                if hire is not None:
                    client["hire_history"] = hire
            if client:
                job["client"] = client

            tier_el = await section.query_selector("[data-test='proposals-tier']")
            if tier_el:
                tier = parse_proposals_tier(await tier_el.text_content() or "")
                if tier:
                    job["proposals_tier"] = tier

            # Get skills
            skill_els = await section.query_selector_all("button, [class*='skill'], [class*='token']")
            skills = []
            for el in skill_els[:8]:
                text = await el.text_content()
                if text and len(text.strip()) > 1 and len(text.strip()) < 30:
                    skills.append(text.strip())
            if skills:
                job["skills"] = skills

            # Get posted time
            time_els = await section.query_selector_all("span, small")
            for el in time_els:
                text = await el.text_content()
                if text and ("ago" in text.lower() or "posted" in text.lower()):
                    job["posted"] = text.strip()
                    break

            jobs.append(job)

            if len(jobs) >= params.limit:
                break

        except Exception:
            continue

    if not jobs:
        # Soft-block heuristic (user decision 2026-12-13): a live Upwork
        # search returning zero cards is suspicious (soft-block without CF
        # markers); surface it as a block marker so the guard notifies via
        # Telegram and retries like a challenge.
        return [
            {
                "error": "Upwork returned 0 cards on a live search (suspected soft-block)",
                "code": "soft_block",
            }
        ]
    return jobs


async def _get_job_details_impl(params: JobDetailsParams) -> dict:
    """Get detailed information about a specific Upwork job posting.

    Returns comprehensive job details including description, client history,
    skills required, and application requirements.
    """
    session = get_upwork_session()
    page = await session.page()

    # Normalize URL
    url = params.job_url
    if not url.startswith("http"):
        url = f"https://www.upwork.com/jobs/{url}"
    
    # SSRF validation
    ssrf_error = validate_url(url)
    if ssrf_error:
        return {"error": ssrf_error["error"], "code": ssrf_error["code"]}

    # D7 fix (2026-12-12): Upwork job pages are heavy/lazy — networkidle may
    # never fire (30s timeout in E2E pre-flight). Use domcontentloaded + an
    # explicit content wait instead.
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    try:
        await page.wait_for_selector(
            "h1, h2, [data-test='description'], section", timeout=15000
        )
    except Exception:
        pass  # fall through to sleep-based wait; parsers tolerate partial render
    await asyncio.sleep(2)
    
    # Cloudflare detection
    cf_error = await check_cloudflare(page)
    if cf_error:
        return cf_error

    job = {"url": url}
    
    # JSON-LD extraction (structured data)
    jsonld = await extract_jsonld(page)
    if jsonld:
        job["jsonld"] = jsonld
        # Use JSON-LD data if available
        if jsonld.get("title") and not job.get("title"):
            job["title"] = jsonld["title"]
        if jsonld.get("description") and not job.get("description"):
            job["description"] = jsonld["description"]
        if jsonld.get("datePosted"):
            job["date_posted"] = jsonld["datePosted"]

    # Title
    title_el = await page.query_selector("h1, h2")
    if title_el:
        job["title"] = (await title_el.text_content() or "").strip()

    # Full description
    desc_el = await page.query_selector("[data-test='description'], .description, article p")
    if desc_el:
        job["description"] = (await desc_el.text_content() or "").strip()

    # Get all text blocks to find budget, experience, etc.
    all_text = await page.query_selector_all("p, span, div")
    for el in all_text:
        text = await el.text_content()
        if not text:
            continue
        text = text.strip()

        # Budget
        if "$" in text and len(text) < 50 and not job.get("budget"):
            job["budget"] = text

        # Experience level
        if any(x in text.lower() for x in ["entry level", "intermediate", "expert"]):
            if not job.get("experience_level"):
                job["experience_level"] = text

        # Project length
        if any(x in text.lower() for x in ["less than", "1 to 3", "3 to 6", "more than"]):
            if "month" in text.lower() and not job.get("project_length"):
                job["project_length"] = text

    # Skills
    skill_els = await page.query_selector_all("[class*='skill'], [class*='token'], button")
    skills = []
    for el in skill_els[:15]:
        text = await el.text_content()
        if text and 2 < len(text.strip()) < 30:
            skills.append(text.strip())
    if skills:
        job["skills"] = list(set(skills))[:10]

    # Client info
    client = {}
    client_section = await page.query_selector("[data-test='client-info'], [class*='client']")
    if client_section:
        client_text = await client_section.text_content()
        if client_text:
            # Look for location, rating, etc.
            if "Payment" in client_text and "verified" in client_text.lower():
                client["payment_verified"] = True
            # Extract spending info
            spent_match = re.search(r"\$[\d,]+[KMB]?\+?\s*(spent|total)", client_text, re.I)
            if spent_match:
                client["total_spent"] = spent_match.group(0)

    if client:
        job["client"] = client

    # Connects required
    connects_els = await page.query_selector_all("span, div")
    for el in connects_els:
        text = await el.text_content()
        if text and "connect" in text.lower():
            numbers = re.findall(r"\d+", text)
            if numbers:
                job["connects_required"] = int(numbers[0])
                break

    return job


async def _list_job_links_impl(params: JobSearchParams) -> list[dict]:
    """Extract job links from Upwork search results (listing mode).
    
    Returns list of {title, url} dicts without full details.
    Faster than search_jobs when only links are needed.
    """
    session = get_upwork_session()
    page = await session.page()

    # Build search URL
    base_url = "https://www.upwork.com/nx/find-work/best-matches"
    query_params = {"q": params.query}

    if params.job_type:
        query_params["t"] = "0" if params.job_type.lower() == "hourly" else "1"

    url = f"{base_url}?{urllib.parse.urlencode(query_params)}"
    
    # SSRF validation
    ssrf_error = validate_url(url)
    if ssrf_error:
        return [{"error": ssrf_error["error"], "code": ssrf_error["code"]}]
    
    await page.goto(url, wait_until="domcontentloaded")
    await asyncio.sleep(2)
    
    # Cloudflare detection
    cf_error = await check_cloudflare(page)
    if cf_error:
        return [cf_error]
    
    # Extract job links
    return await extract_job_links(page, limit=params.limit)


# ============================================================================
# Public tool wrappers — unified Cloudflare guard (workflow rule 2026-12-12):
# notify via Telegram + retry twice within 5 minutes + move on if not cleared.
# Same algorithm for every platform (shared_browser.cloudflare).
# ============================================================================


async def search_jobs(params: JobSearchParams) -> list[dict]:
    return await with_cloudflare_retry(
        lambda: _search_jobs_impl(params), source="upwork"
    )


async def get_job_details(params: JobDetailsParams) -> dict:
    return await with_cloudflare_retry(
        lambda: _get_job_details_impl(params), source="upwork"
    )


async def list_job_links(params: JobSearchParams) -> list[dict]:
    return await with_cloudflare_retry(
        lambda: _list_job_links_impl(params), source="upwork"
    )
