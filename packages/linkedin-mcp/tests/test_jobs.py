"""Тесты LinkedIn job parser (mock HTML)."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from linkedin_mcp.tools.jobs import _parse_html
from bs4 import BeautifulSoup


# Mock LinkedIn search results HTML (legacy format)
MOCK_HTML = """
<div class="base-search-card__info">
    <div class="base-search-card__title">
        <a href="https://www.linkedin.com/jobs/view/3456789012" class="base-card__full-link">
            <h3>Senior React Developer</h3>
        </a>
    </div>
    <div class="base-search-card__subtitle">
        <h4>Stripe</h4>
    </div>
    <div class="base-search-card__location">
        <span>San Francisco, CA (Remote)</span>
    </div>
    <time datetime="2024-12-07">Posted 2 hours ago</time>
</div>

<div class="base-search-card__info">
    <div class="base-search-card__title">
        <a href="https://www.linkedin.com/jobs/view/3456789013" class="base-card__full-link">
            <h3>Full-Stack Engineer (Next.js)</h3>
        </a>
    </div>
    <div class="base-search-card__subtitle">
        <h4>Vercel</h4>
    </div>
    <div class="base-search-card__location">
        <span>Remote</span>
    </div>
    <time datetime="2024-12-06">Posted 1 day ago</time>
</div>

<div class="base-search-card__info">
    <div class="base-search-card__title">
        <a href="https://www.linkedin.com/jobs/view/3456789014" class="base-card__full-link">
            <h3>Python Developer - FastAPI</h3>
        </a>
    </div>
    <div class="base-search-card__subtitle">
        <h4>Shopify</h4>
    </div>
    <div class="base-search-card__location">
        <span>Ottawa, ON</span>
    </div>
    <time datetime="2024-12-05">Posted 2 days ago</time>
</div>
"""


EXPECTED_JOBS = [
    {
        "title": "Senior React Developer",
        "url": "https://www.linkedin.com/jobs/view/3456789012",
        "company": "Stripe",
        "location": "San Francisco, CA (Remote)",
        "posted_datetime": "2024-12-07",
    },
    {
        "title": "Full-Stack Engineer (Next.js)",
        "url": "https://www.linkedin.com/jobs/view/3456789013",
        "company": "Vercel",
        "location": "Remote",
        "posted_datetime": "2024-12-06",
    },
    {
        "title": "Python Developer - FastAPI",
        "url": "https://www.linkedin.com/jobs/view/3456789014",
        "company": "Shopify",
        "location": "Ottawa, ON",
        "posted_datetime": "2024-12-05",
    },
]


def test_parse_mock_html():
    """Test parsing mock LinkedIn HTML."""
    print("=" * 60)
    print("TEST: LinkedIn Job Parser (Mock HTML)")
    print("=" * 60)
    print()

    jobs = _parse_html(MOCK_HTML, 10)

    all_ok = True
    for i, (job, expected) in enumerate(zip(jobs, EXPECTED_JOBS)):
        title_ok = job.title == expected["title"]
        url_ok = job.url == expected["url"]
        company_ok = job.company == expected["company"]
        location_ok = job.location == expected["location"]
        datetime_ok = job.posted_datetime == expected["posted_datetime"]

        status = "✅" if all([title_ok, url_ok, company_ok, location_ok, datetime_ok]) else "❌"
        if not (title_ok and url_ok and company_ok and location_ok and datetime_ok):
            all_ok = False

        print(f"{status} #{i+1} {job.title}:")
        if not title_ok:
            print(f"    title: {job.title} (expected: {expected['title']})")
        if not url_ok:
            print(f"    url: {job.url} (expected: {expected['url']})")
        if not company_ok:
            print(f"    company: {job.company} (expected: {expected['company']})")
        if not location_ok:
            print(f"    location: {job.location} (expected: {expected['location']})")
        if not datetime_ok:
            print(f"    posted: {job.posted_datetime} (expected: {expected['posted_datetime']})")
        print()

    if all_ok:
        print("✅ ALL TESTS PASSED")
    else:
        print("❌ SOME TESTS FAILED")

    return all_ok


if __name__ == "__main__":
    try:
        ok = test_parse_mock_html()
        sys.exit(0 if ok else 1)
    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
