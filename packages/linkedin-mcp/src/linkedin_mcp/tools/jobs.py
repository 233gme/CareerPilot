"""LinkedIn job search and details tools."""

import re
import asyncio
from html import unescape
from typing import Any
from pydantic import BaseModel, Field
from shared_browser.cloudflare import with_cloudflare_retry
from ..browser.client import get_browser


class JobSearchParams(BaseModel):
    """Parameters for LinkedIn job search."""
    keywords: str = Field(description="Job title or keywords to search for")
    location: str = Field(default="", description="Location (optional)")
    distance: int = Field(default=25, ge=1, le=100, description="Search radius in miles")
    time_posted: str = Field(
        default="any",
        description="Time filter: past_hour, past_24_hours, past_week, past_month, any"
    )
    job_type: str = Field(
        default="",
        description="Job type: full_time, part_time, contract, temporary, internship"
    )
    experience_level: str = Field(
        default="",
        description="Experience: entry, associate, mid_senior, director, executive"
    )
    work_type: str = Field(
        default="",
        description="Work type: on_site, remote, hybrid"
    )
    easy_apply: bool = Field(default=False, description="Only easy apply jobs")
    limit: int = Field(default=20, ge=1, le=100, description="Maximum number of results")


class JobDetailsParams(BaseModel):
    """Parameters for getting job details."""
    job_url: str = Field(description="Full LinkedIn job URL or job ID")


class JobSummary(BaseModel):
    """Job listing from search results."""
    title: str
    url: str
    company: str
    location: str
    country: str | None = None
    posted: str | None = None
    posted_datetime: str | None = None
    time: str | None = None  # relative text ('2 days ago') — filter contract
    seniority: str | None = None
    employment_type: str | None = None
    skills: list[str] = []
    description: str | None = None
    applies: int | None = None


async def _search_jobs_impl(params: JobSearchParams) -> list[dict]:
    """Search for jobs on LinkedIn.

    Uses LinkedIn's guest API endpoint via the browser session.
    Returns a list of job summaries.
    """
    browser = get_browser()
    page = await browser.get_page()

    # Build search URL
    query_params = {"keywords": params.keywords}
    if params.location:
        query_params["location"] = params.location
    query_params["distance"] = str(params.distance)
    query_params["f_TPR"] = _time_filter(params.time_posted)
    if params.job_type:
        query_params["f_JT"] = params.job_type
    if params.experience_level:
        query_params["f_E"] = params.experience_level
    if params.work_type:
        query_params["f_WT"] = params.work_type
    if params.easy_apply:
        query_params["f_EA"] = "1"

    # Start URL for search
    start_url = (
        f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?"
        f"{_urlencode(query_params)}"
    )

    await page.goto(start_url, wait_until="domcontentloaded", timeout=15000)
    await asyncio.sleep(2)

    # Parse results from the page
    jobs = await _parse_search_page(page, params.limit)

    return [job.model_dump() for job in jobs]


_DESC_END_MARKERS = (
    "Show more", "Meet the hiring team", "People you can reach",
    "Similar jobs", "Seniority level", "Easy Apply", "Show all",
)


def _plain_text(html: str) -> str:
    """Strip scripts/styles/tags and collapse whitespace."""
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def parse_details_html(html: str, url: str = "") -> dict:
    """Parse a LinkedIn guest job page into a job dict.

    LinkedIn serves the guest page with obfuscated CSS class names
    (b9rjxk...), so semantic selectors are unusable. Extraction is
    anchor-based: <title> tag, aria-label="Company, X", and plain-text
    sections ("About the job" ... next section marker).
    """
    job: dict[str, Any] = {"url": url}

    m = re.search(r"<title>(.*?)</title>", html, re.S)
    if m:
        title = unescape(m.group(1)).split(" | ")[0].strip()
        if title:
            job["title"] = title

    m = re.search(r'aria-label="Company,\s*([^"]+?)"', html)
    if m:
        job["company"] = unescape(m.group(1)).strip().rstrip(".")

    text = _plain_text(html)

    m = re.search(r"((?:Reposted |Posted )?\d+\s*(?:hour|day|week)s?\s*ago)", text, re.I)
    if m:
        job["time"] = m.group(1)

    m = re.search(r"((?:Over )?[\d,]+\s*applicants)", text, re.I)
    if m:
        job["applicants_text"] = m.group(1)

    head = text.split("About the job")[0]
    for fmt in ("Remote", "On-site", "Hybrid"):
        if re.search(rf"\b{fmt}\b", head):
            job["work_type"] = fmt
            break
    for et in ("Full-time", "Part-time", "Contract", "Temporary"):
        if re.search(rf"\b{et}\b", head):
            job["employment_type"] = et
            break

    i = text.find("About the job")
    if i >= 0:
        rest = text[i + len("About the job"):]
        ends = [e for e in (rest.find(mk) for mk in _DESC_END_MARKERS) if e > 0]
        desc = (rest[: min(ends)] if ends else rest[:8000]).strip()
        if desc:
            job["description"] = desc[:8000]

    return job


async def _get_job_details_impl(params: JobDetailsParams) -> dict:
    """Get detailed information about a specific LinkedIn job posting."""
    browser = get_browser()
    page = await browser.get_page()

    # Normalize URL
    url = params.job_url
    if not url.startswith("http"):
        url = f"https://www.linkedin.com/jobs/view/{url}"

    await page.goto(url, wait_until="domcontentloaded", timeout=15000)
    await asyncio.sleep(3)

    html = await page.content()
    return parse_details_html(html, url)


def _time_filter(time_posted: str) -> str:
    """Convert time filter to LinkedIn API parameter."""
    mapping = {
        "past_hour": "r86400",
        "past_24_hours": "r86400",
        "past_week": "r604800",
        "past_month": "r2592000",
        "any": "",
    }
    return mapping.get(time_posted, "")


def _urlencode(params: dict) -> str:
    """Simple URL encoder."""
    from urllib.parse import urlencode
    return urlencode(params)


async def _parse_search_page(page, limit: int) -> list[JobSummary]:
    """Parse job listings from a LinkedIn search page."""
    content = await page.content()
    return _parse_html(content, limit)


def _parse_html(html: str, limit: int) -> list[JobSummary]:
    """Parse job listings from LinkedIn HTML response.

    D1 fix (2026-12-12): guest-API cards are `div.base-search-card` inside
    `li > div.base-card`; the job link is `a.base-card__full-link` (a SIBLING
    of the info block, and the href uses /jobs/view/<slug>-<id>, not a bare
    id). Title h3.base-search-card__title, company h4 subtitle, location
    span.job-search-card__location, date time.job-search-card__listdate.
    Legacy/SDUI fallbacks kept for older markup.
    """
    from bs4 import BeautifulSoup

    jobs = []
    soup = BeautifulSoup(html, "lxml")

    # Primary selector: guest-API job cards
    cards = soup.select("div.base-search-card")

    if not cards:
        # Legacy selector: cards from search results
        cards = soup.select("div.base-search-card__info")

    if not cards:
        # SDUI fallback: look for any card-like structure
        cards = soup.select("li, div.card, div[class*='card']")[:limit * 2]

    seen_urls = set()

    for card in cards[:limit]:
        try:
            # Extract link: prefer the full-link anchor (D1)
            link_el = card.select_one("a.base-card__full-link")
            if not link_el:
                link_el = card.find("a", href=True)
            if not link_el:
                continue

            href_attr = link_el.get("href", "")
            href = href_attr if isinstance(href_attr, str) else (
                " ".join(href_attr) if href_attr else ""
            )
            if not href or "/jobs/view/" not in href:
                continue

            # Clean URL — id is the TRAILING digit group of the slug segment
            # (href form: /jobs/view/<title-slug>-<id>?tracking...)
            segment = href.split("/jobs/view/", 1)[1].split("?", 1)[0].split("#", 1)[0]
            job_id_match = re.search(r"(\d+)\s*$", segment) or re.search(r"(\d{6,})", href)
            if not job_id_match:
                continue
            job_id = job_id_match.group(1)
            if job_id in seen_urls:
                continue
            seen_urls.add(job_id)

            url = f"https://www.linkedin.com/jobs/view/{job_id}"

            # Extract title — h3 in card, sr-only span inside full-link as fallback
            title_el = card.select_one("h3.base-search-card__title") or card.find("h3")
            if not title_el and link_el:
                title_el = link_el.select_one("span.sr-only")
            title = title_el.get_text(strip=True) if title_el else ""

            # Extract company — h4 subtitle link, plain h4 as fallback
            company_el = card.select_one("h4.base-search-card__subtitle a") or card.find("h4")
            if not company_el:
                company_el = card.find("span", class_="subtitle")
            company = company_el.get_text(strip=True) if company_el else ""

            # Extract location — guest API span, legacy variants as fallback
            loc_el = card.select_one("span.job-search-card__location")
            if not loc_el:
                loc_el = card.find("span", class_="location")
            if not loc_el:
                loc_el = card.find("li", class_="location")
            if not loc_el:
                loc_div = card.find("div", class_="base-search-card__location")
                if loc_div:
                    loc_el = loc_div.find("span")
            location = loc_el.get_text(strip=True) if loc_el else ""

            # Country heuristic (D1): guest cards show country or
            # 'City, State, Country' — last comma segment is the country.
            country = None
            if location:
                parts = [p.strip() for p in location.split(",") if p.strip()]
                country = parts[-1] if parts else None

            # Extract posted time — <time datetime=...> + relative text
            posted = None
            posted_datetime = None
            relative = None
            time_el = card.select_one("time.job-search-card__listdate") or card.find("time")
            if time_el:
                posted_datetime = time_el.get("datetime")
                relative = " ".join(time_el.get_text().split())
                posted = relative or posted_datetime

            job = JobSummary(
                title=title,
                url=url,
                company=company,
                location=location,
                country=country,
                posted=posted,
                posted_datetime=posted_datetime,
                time=relative,
            )
            jobs.append(job)

            if len(jobs) >= limit:
                break

        except Exception:
            continue

    return jobs


# Pagination helper for the guest API
async def _search_jobs_paginated_impl(params: JobSearchParams) -> list[dict]:
    """Search jobs with pagination support.

    LinkedIn guest API returns 10 jobs per request.
    We iterate through pages until we reach the limit or no more results.
    """
    browser = get_browser()
    page = await browser.get_page()

    all_jobs = []
    seen_ids = set()
    page_num = 0

    while len(all_jobs) < params.limit:
        query_params = {"keywords": params.keywords}
        if params.location:
            query_params["location"] = params.location
        query_params["distance"] = str(params.distance)
        query_params["f_TPR"] = _time_filter(params.time_posted)
        if params.job_type:
            query_params["f_JT"] = params.job_type
        if params.experience_level:
            query_params["f_E"] = params.experience_level
        if params.work_type:
            query_params["f_WT"] = params.work_type
        if params.easy_apply:
            query_params["f_EA"] = "1"

        url = (
            f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?"
            f"{_urlencode(query_params)}&start={page_num * 10}"
        )

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=15000)
            await asyncio.sleep(2)
        except Exception:
            break

        content = await page.content()
        jobs = _parse_html(content, params.limit - len(all_jobs))

        # Filter out already seen
        new_jobs = []
        for job in jobs:
            job_id_match = re.search(r"jobs/view/(\d+)", job.url)
            if job_id_match and job_id_match.group(1) not in seen_ids:
                seen_ids.add(job_id_match.group(1))
                new_jobs.append(job)

        if not new_jobs:
            break

        all_jobs.extend(new_jobs)
        page_num += 1

        # Safety limit: don't go beyond 10 pages
        if page_num >= 10:
            break

    return [job.model_dump() for job in all_jobs]


# ============================================================================
# Public tool wrappers — unified Cloudflare guard (workflow rule 2026-12-12):
# notify via Telegram + retry twice within 5 minutes + move on if not cleared.
# Same algorithm for every platform (shared_browser.cloudflare).
# ============================================================================


async def search_jobs(params: JobSearchParams) -> list[dict]:
    return await with_cloudflare_retry(
        lambda: _search_jobs_impl(params), source="linkedin"
    )


async def get_job_details(params: JobDetailsParams) -> dict:
    return await with_cloudflare_retry(
        lambda: _get_job_details_impl(params), source="linkedin"
    )


async def search_jobs_paginated(params: JobSearchParams) -> list[dict]:
    return await with_cloudflare_retry(
        lambda: _search_jobs_paginated_impl(params), source="linkedin"
    )


# Module-level instances (after wrappers, so they point at the guarded versions)
default_search_jobs = search_jobs
default_get_job_details = get_job_details
