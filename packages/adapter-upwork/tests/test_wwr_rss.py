"""D4 fix tests: WWR RSS region parsing + RFC822 pubDate in date helper.

T046: перенесено из packages/upwork-mcp/tests/test_wwr_rss.py; импорт _parse_wwr
адаптирован к adapter_upwork.tools.remote_boards (D4 покрытие сохранено).
"""

from email.utils import format_datetime
from datetime import datetime, timedelta, timezone

from adapter_upwork.tools.remote_boards import _parse_wwr
from filtering.hard.base import parse_relative_days

RSS_SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Formidable: General Counsel</title>
    <link>https://weworkremotely.com/remote-jobs/formidable-general-counsel?utm=x</link>
    <description>&lt;img src="x"&gt;</description>
    <pubDate>Wed, 09 Dec 2026 15:54:32 +0000</pubDate>
    <region>Anywhere in the World</region>
    <country></country>
    <category>All Other Remote</category>
    <type>Full-Time</type>
  </item>
  <item>
    <title>NoCo: Backend Dev</title>
    <link>https://weworkremotely.com/remote-jobs/noco-backend-dev</link>
    <description>Location: Europe Only</description>
    <pubDate>Wed, 09 Dec 2026 15:54:32 +0000</pubDate>
    <region></region>
    <category>Programming</category>
  </item>
</channel></rss>
"""


def test_region_becomes_location():
    jobs = _parse_wwr(RSS_SAMPLE, limit=10, category=None)
    assert len(jobs) == 2
    assert jobs[0]["location"] == "Anywhere in the World"
    assert jobs[0]["region"] == "Anywhere in the World"
    assert jobs[0]["company"] == "Formidable"
    assert jobs[0]["title"] == "General Counsel"


def test_description_html_stripped():
    jobs = _parse_wwr(RSS_SAMPLE, limit=10, category=None)
    # RSS description is HTML-encoded; parser must yield plain text
    assert "<img" not in jobs[0]["description"]
    assert "logo.gif" not in jobs[0]["description"]


def test_description_location_fallback_when_region_empty():
    jobs = _parse_wwr(RSS_SAMPLE, limit=10, category=None)
    assert jobs[1]["location"] == "Europe Only"
    assert jobs[1]["region"] == ""


def test_category_filter():
    jobs = _parse_wwr(RSS_SAMPLE, limit=10, category="programming")
    assert len(jobs) == 1
    assert jobs[0]["company"] == "NoCo"


def test_limit_respected():
    assert len(_parse_wwr(RSS_SAMPLE, limit=1, category=None)) == 1


def test_rfc822_pubdate_parse():
    two_days_ago = datetime.now(timezone.utc) - timedelta(days=2)
    text = format_datetime(two_days_ago)  # e.g. 'Mon, 11 Dec 2026 12:00:00 +0000'
    result = parse_relative_days(text)
    assert result is not None
    assert 1.9 <= result <= 2.1


def test_rfc822_real_feed_sample():
    # Exact pubDate format from the live feed
    result = parse_relative_days("Wed, 09 Dec 2026 15:54:32 +0000")
    assert result is not None
    assert result >= 0.0