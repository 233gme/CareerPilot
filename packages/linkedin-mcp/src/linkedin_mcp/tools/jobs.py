"""LinkedIn job search and details tools."""

import re
import asyncio
from typing import Any
from pydantic import BaseModel, Field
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
    posted: str | None = None
    posted_datetime: str | None = None
    seniority: str | None = None
    employment_type: str | None = None
    skills: list[str] = []
    description: str | None = None
    applies: int | None = None


async def search_jobs(params: JobSearchParams) -> list[dict]:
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


async def get_job_details(params: JobDetailsParams) -> dict:
    """Get detailed information about a specific LinkedIn job posting."""
    browser = get_browser()
    page = await browser.get_page()

    # Normalize URL
    url = params.job_url
    if not url.startswith("http"):
        url = f"https://www.linkedin.com/jobs/view/{url}"

    await page.goto(url, wait_until="domcontentloaded", timeout=15000)
    await asyncio.sleep(3)

    # Extract job details
    job = {
        "url": url,
        "title": await browser.extract_text("h1", ""),
        "company": await browser.extract_text("a[data-control-name] > h2, .job-details-jobs-card-primary-title", ""),
    }

    # Full description
    desc = await browser.extract_text("[data-test-full-description]", "")
    if not desc:
        desc = await browser.extract_text(".jobs-box__html-content-rich", "")
    if desc:
        job["description"] = desc

    # Additional details
    criteria_items = await browser.extract_texts("li.description__job-criteria-item")
    for item in criteria_items:
        if "Seniority level" in item:
            job["seniority"] = _extract_value(item)
        elif "Employment type" in item:
            job["employment_type"] = _extract_value(item)
        elif "Job function" in item:
            job["job_function"] = _extract_value(item)
        elif "Industries" in item:
            job["industries"] = _extract_value(item)
        elif "Applicants" in item:
            job["applicants"] = _extract_applicants(item)

    # Skills
    skills = await browser.extract_texts("[data-test-job-required-skills-tag]")
    if skills:
        job["skills"] = skills

    return job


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


def _extract_value(item: str) -> str:
    """Extract the value after the colon from a criteria item."""
    if ":" in item:
        return item.split(":", 1)[1].strip()
    return item.strip()


def _extract_applicants(text: str) -> int:
    """Extract number of applicants from text."""
    match = re.search(r"(\d[\d,]*)\s+applicant", text)
    if match:
        return int(match.group(1).replace(",", ""))
    return None


async def _parse_search_page(page, limit: int) -> list[JobSummary]:
    """Parse job listings from a LinkedIn search page."""
    content = await page.content()
    return _parse_html(content, limit)


def _parse_html(html: str, limit: int) -> list[JobSummary]:
    """Parse job listings from LinkedIn HTML response.

    Handles both legacy CSS classes and SDUI (hashed classes).
    """
    from bs4 import BeautifulSoup

    jobs = []
    soup = BeautifulSoup(html, "lxml")

    # Legacy selector: cards from search results
    cards = soup.select("div.base-search-card__info")

    if not cards:
        # SDUI fallback: look for any card-like structure
        cards = soup.select("li, div.card, div[class*='card']")[:limit * 2]

    seen_urls = set()

    for card in cards[:limit]:
        try:
            # Extract link
            link_el = card.find("a", href=True)
            if not link_el:
                continue

            href = link_el.get("href", "")
            if not href or "/jobs/view/" not in href:
                continue

            # Clean URL
            job_id_match = re.search(r"jobs/view/(\d+)", href)
            if not job_id_match:
                continue
            job_id = job_id_match.group(1)
            if job_id in seen_urls:
                continue
            seen_urls.add(job_id)

            url = f"https://www.linkedin.com/jobs/view/{job_id}"

            # Extract title - h3 anywhere in card
            title_el = card.find("h3")
            if not title_el:
                title_el = card.find("span", class_="title")
            title = title_el.get_text(strip=True) if title_el else ""

            # Extract company - h4 subtitle
            company_el = card.find("h4")
            if not company_el:
                company_el = card.find("span", class_="subtitle")
            company = company_el.get_text(strip=True) if company_el else ""

            # Extract location - span inside location div
            loc_el = card.find("span", class_="location")
            if not loc_el:
                loc_el = card.find("li", class_="location")
            if not loc_el:
                # Try the location div (legacy LinkedIn format)
                loc_div = card.find("div", class_="base-search-card__location")
                if loc_div:
                    loc_el = loc_div.find("span")
            location = loc_el.get_text(strip=True) if loc_el else ""

            # Extract posted time
            posted = None
            posted_datetime = None
            time_el = card.find("time")
            if time_el:
                posted_datetime = time_el.get("datetime")
                posted = posted_datetime

            # Extract seniority/employment type
            seniority = None
            employment_type = None

            # Extract applies count
            applies = None

            job = JobSummary(
                title=title,
                url=url,
                company=company,
                location=location,
                posted=posted,
                posted_datetime=posted_datetime,
                seniority=seniority,
                employment_type=employment_type,
                applies=applies,
            )
            jobs.append(job)

            if len(jobs) >= limit:
                break

        except Exception:
            continue

    return jobs


# Pagination helper for the guest API
async def search_jobs_paginated(params: JobSearchParams) -> list[dict]:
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


# Module-level instances
default_search_jobs = search_jobs
default_get_job_details = get_job_details
