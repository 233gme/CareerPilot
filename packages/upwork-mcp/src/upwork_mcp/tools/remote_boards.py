"""Remote job boards provider.

Fetches jobs from remote job aggregators (RemoteOK, We Work Remotely, etc).
These sources have public APIs/RSS feeds — no browser automation needed.
"""

import asyncio
import json
import re
import ssl
import xml.etree.ElementTree as ET
from typing import Any
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

from shared_browser.cloudflare import is_cloudflare_html, with_cloudflare_retry
from .utils import validate_url

# SSL context that skips verification (for local/controlled environments)
SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE


# ============================================================================
# RemoteOK API
# ============================================================================

REMOTEOK_API = "https://remoteok.com/api"


async def _fetch_remoteok_impl(limit: int = 50, tags: list[str] | None = None) -> list[dict]:
    """Fetch jobs from RemoteOK public API.
    
    Args:
        limit: Maximum number of jobs to return
        tags: Filter by tags (e.g., ['react', 'typescript'])
    
    Returns:
        List of job dicts with title, company, url, salary, location
    """
    try:
        req = Request(REMOTEOK_API, headers={"User-Agent": "HR-Agent/1.0"})
        with urlopen(req, timeout=30, context=SSL_CONTEXT) as resp:
            data = json.loads(resp.read().decode())
        
        if not isinstance(data, list):
            return []
        
        # First element is metadata, skip it
        jobs = data[1:] if data and isinstance(data[0], dict) and 'last_updated' in data[0] else data
        
        results = []
        for job in jobs:
            if not isinstance(job, dict):
                continue
            
            # Filter by tags if specified
            if tags:
                job_tags = [t.lower() for t in job.get('tags', [])]
                if not any(tag.lower() in job_tags for tag in tags):
                    continue
            
            salary_min = job.get('salary_min', 0)
            salary_max = job.get('salary_max', 0)
            
            salary = None
            if salary_min and salary_max and salary_min > 0:
                salary = f"${salary_min:,}-${salary_max:,}/year"
            elif salary_min and salary_min > 0:
                salary = f"${salary_min:,}+/year"
            
            results.append({
                'title': job.get('position', ''),
                'company': job.get('company', ''),
                'url': job.get('url', ''),
                'location': job.get('location', ''),
                'salary': salary,
                'tags': job.get('tags', []),
                'source': 'remoteok',
                'date': job.get('date', ''),
            })
            
            if len(results) >= limit:
                break
        
        return results
        
    except HTTPError as e:
        if e.code in (403, 503):
            return [{'error': f'RemoteOK Cloudflare/HTTP {e.code}', 'code': 'cloudflare'}]
        return [{'error': f'RemoteOK fetch failed: {str(e)}'}]
    except Exception as e:
        return [{'error': f'RemoteOK fetch failed: {str(e)}'}]


# ============================================================================
# We Work Remotely RSS
# ============================================================================

WWR_RSS = "https://weworkremotely.com/remote-jobs.rss"


async def _fetch_weworkremotely_impl(limit: int = 50, category: str | None = None) -> list[dict]:
    """Fetch jobs from We Work Remotely RSS feed.
    
    Args:
        limit: Maximum number of jobs to return
        category: Filter by category (e.g., 'programming', 'design')
    
    Returns:
        List of job dicts
    """
    try:
        req = Request(WWR_RSS, headers={"User-Agent": "HR-Agent/1.0"})
        with urlopen(req, timeout=30, context=SSL_CONTEXT) as resp:
            xml_text = resp.read().decode()
    except HTTPError as e:
        if e.code in (403, 503):
            return [{'error': f'WWR Cloudflare/HTTP {e.code}', 'code': 'cloudflare'}]
        return []
    except Exception:
        return []

    if is_cloudflare_html(xml_text):
        return [{'error': 'WWR Cloudflare challenge page', 'code': 'cloudflare'}]

    return _parse_wwr(xml_text, limit, category)


def _parse_wwr(xml_text: str, limit: int, category: str | None) -> list[dict]:
    """Parse WWR RSS XML into job dicts (split out for testability, D4 fix).

    D4 fix (2026-12-12): the feed carries a <region> element ('Anywhere in the
    World') which the hard filter requires; previously location was scraped
    from a 'Location:' line in the description that the feed does not contain,
    so every job ended up Unknown → Pending.
    """
    root = ET.fromstring(xml_text)
    channel = root.find('channel')
    if channel is None:
        return []

    results = []
    for item in channel.findall('item'):
        title = item.findtext('title', '')
        link = item.findtext('link', '')
        description = item.findtext('description', '')
        pub_date = item.findtext('pubDate', '')
        category_el = item.findtext('category', '')
        region = (item.findtext('region', '') or '').strip()

        # Filter by category if specified
        if category and category.lower() not in (category_el or '').lower():
            continue

        # Clean title (often "Company: Job Title")
        if ':' in title:
            company, job_title = title.split(':', 1)
            company = company.strip()
            job_title = job_title.strip()
        else:
            company = ''
            job_title = title

        # Location: RSS <region> first (D4), description 'Location:' as fallback
        location = region
        if not location:
            loc_match = re.search(r'Location:\s*([^<\n]+)', description)
            if loc_match:
                location = loc_match.group(1).strip()

        # Description: strip HTML from the RSS description (Match needs text;
        # truncated to keep report/match payloads small)
        desc_text = ""
        if description:
            from bs4 import BeautifulSoup

            desc_text = " ".join(BeautifulSoup(description, "lxml").get_text(" ").split())[:2000]

        results.append({
            'title': job_title,
            'company': company,
            'url': link,
            'location': location,
            'region': region,
            'category': category_el,
            'source': 'weworkremotely',
            'date': pub_date,
            'description': desc_text,
        })

        if len(results) >= limit:
            break

    return results


# ============================================================================
# Combined fetch
# ============================================================================

async def fetch_all_remote_boards(
    limit: int = 30,
    tags: list[str] | None = None,
    sources: list[str] | None = None,
) -> dict[str, list[dict]]:
    """Fetch jobs from all remote job boards.
    
    Args:
        limit: Maximum jobs per source
        tags: Filter tags (for RemoteOK)
        sources: List of sources to fetch (default: all)
    
    Returns:
        Dict with source names as keys and job lists as values
    """
    sources = sources or ['remoteok', 'weworkremotely']
    results = {}
    
    tasks = []
    if 'remoteok' in sources:
        tasks.append(('remoteok', fetch_remoteok(limit, tags)))
    if 'weworkremotely' in sources:
        tasks.append(('weworkremotely', fetch_weworkremotely(limit)))
    
    for name, coro in tasks:
        try:
            results[name] = await coro
        except Exception as e:
            results[name] = [{'error': str(e)}]
    
    return results


def filter_fetched_jobs(jobs: list[dict], source: str) -> list[dict]:
    """Apply the multi-level filtering pipeline to fetched remote-board jobs.

    source: 'remoteok' or 'weworkremotely' (rules from Config/Filters/*.md).
    Returns a list of decision dicts (status: pass / skip / pending).
    Pending entries are also recorded in Config/pending.json for retry.
    """
    from filtering import filter_job, PendingStore

    decisions = []
    for job in jobs:
        if not isinstance(job, dict) or job.get("error"):
            continue
        decision = filter_job(job, source=source)
        if decision.status.value == "pending":
            PendingStore().add(job, source, decision.stage, decision.reasons)
        decisions.append(decision.to_dict())
    return decisions


# ============================================================================
# Public fetch wrappers — unified Cloudflare guard (workflow rule 2026-12-12):
# notify via Telegram + retry twice within 5 minutes + move on if not cleared.
# Same algorithm for every platform (shared_browser.cloudflare).
# ============================================================================


async def fetch_remoteok(limit: int = 50, tags: list[str] | None = None) -> list[dict]:
    return await with_cloudflare_retry(
        lambda: _fetch_remoteok_impl(limit, tags), source="remoteok"
    )


async def fetch_weworkremotely(limit: int = 50, category: str | None = None) -> list[dict]:
    return await with_cloudflare_retry(
        lambda: _fetch_weworkremotely_impl(limit, category), source="weworkremotely"
    )
