"""LinkedIn job parser tests (mock HTML).

T046: перенесено из packages/linkedin-mcp/tests/test_jobs.py; sys.path-хак на legacy
`../src` удалён, импорт адаптирован к adapter_linkedin.tools.jobs; print-отчёт
заменён эквивалентными assert-проверками тех же полей (семантика сохранена).
"""

from adapter_linkedin.tools.jobs import _parse_html

# Mock LinkedIn search results HTML (legacy format)
MOCK_HTML = """
<div class="base-search-card__info">
    <div class="base-search-card__title">
        <a href="https://www.linkedin.com/jobs/view/3456789012" class="base-card__full-link">
            <h3>Senior Backend Developer</h3>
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
            <h3>Full-Stack Engineer</h3>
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
        "title": "Senior Backend Developer",
        "url": "https://www.linkedin.com/jobs/view/3456789012",
        "company": "Stripe",
        "location": "San Francisco, CA (Remote)",
        "posted_datetime": "2024-12-07",
    },
    {
        "title": "Full-Stack Engineer",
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
    """Test parsing mock LinkedIn HTML (все поля каждого job'а)."""
    jobs = _parse_html(MOCK_HTML, 10)
    assert len(jobs) == len(EXPECTED_JOBS)
    for i, (job, expected) in enumerate(zip(jobs, EXPECTED_JOBS)):
        assert job.title == expected["title"], f"#{i+1} title"
        assert job.url == expected["url"], f"#{i+1} url"
        assert job.company == expected["company"], f"#{i+1} company"
        assert job.location == expected["location"], f"#{i+1} location"
        assert job.posted_datetime == expected["posted_datetime"], f"#{i+1} posted"