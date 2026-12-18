"""D1 fix tests: LinkedIn guest-API card parsing (real markup shapes).

T046: перенесено из packages/linkedin-mcp/tests/test_parse.py; импорт адаптирован
к adapter_linkedin.tools.jobs (D1 покрытие сохранено).
"""

from adapter_linkedin.tools.jobs import _parse_html

# Replica of the guest-API card markup observed live 2026-12-12
GUEST_CARD = """
<li>
  <div class="base-card relative w-full base-card--link base-search-card base-search-card--link job-search-card"
       data-entity-urn="urn:li:jobPosting:4499718434">
    <a class="base-card__full-link absolute top-0" data-tracking-control-name="public_jobs_jserp-result_search-card"
       href="https://ge.linkedin.com/jobs/view/lead-mobile-engineer-at-patrianna-4499718434?position=1&amp;pageNum=0&amp;refId=EuRibv86%3D%3D&amp;trackingId=5gNWZJrM%3D">
      <span class="sr-only">Lead Mobile Engineer</span>
    </a>
    <div class="base-search-card__info">
      <h3 class="base-search-card__title">Lead Mobile Engineer</h3>
      <h4 class="base-search-card__subtitle">
        <a class="hidden-nested-link" href="https://www.linkedin.com/company/patrianna?trk=x">Patrianna</a>
      </h4>
      <div class="base-search-card__metadata">
        <span class="job-search-card__location">Georgia</span>
        <time class="job-search-card__listdate" datetime="2026-12-10">2 days ago</time>
      </div>
    </div>
  </div>
</li>
"""

# US-style location with city/state/country
US_CARD = GUEST_CARD.replace("Georgia", "New York City, New York, United States")
US_CARD = US_CARD.replace("4499718434", "4499718999")


def test_guest_card_parses_fully():
    jobs = _parse_html(GUEST_CARD, limit=5)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.title == "Lead Mobile Engineer"
    assert job.url == "https://www.linkedin.com/jobs/view/4499718434"
    assert job.company == "Patrianna"
    assert job.location == "Georgia"
    assert job.country == "Georgia"
    assert job.time == "2 days ago"
    assert job.posted_datetime == "2026-12-10"


def test_country_from_city_state_country():
    jobs = _parse_html(US_CARD, limit=5)
    assert len(jobs) == 1
    assert jobs[0].location == "New York City, New York, United States"
    assert jobs[0].country == "United States"


def test_slug_url_without_trailing_id_skipped():
    html = GUEST_CARD.replace("-4499718434", "-no-id-here")
    assert _parse_html(html, limit=5) == []


def test_dedup_by_job_id():
    jobs = _parse_html(GUEST_CARD + GUEST_CARD, limit=5)
    assert len(jobs) == 1


def test_legacy_info_card_still_parses():
    legacy = """
    <div class="base-search-card__info">
      <a href="https://www.linkedin.com/jobs/view/1234567890?x=1">Job</a>
      <h3>Old Title</h3>
      <h4>Old Co</h4>
      <span class="location">Berlin, Germany</span>
      <time datetime="2026-12-01">1 week ago</time>
    </div>
    """
    jobs = _parse_html(legacy, limit=5)
    assert len(jobs) == 1
    assert jobs[0].url == "https://www.linkedin.com/jobs/view/1234567890"
    assert jobs[0].country == "Germany"
    assert jobs[0].time == "1 week ago"