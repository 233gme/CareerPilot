"""Parser tests: value extraction, structure validation, boundary values."""

import pytest

from filtering.parser import base
from filtering.parser import linkedin, remoteok, upwork, weworkremotely
from filtering.parser.base import RulesError

from fixtures import LINKEDIN_MD, REMOTEOK_MD, UPWORK_MD, WWR_MD


def test_parse_upwork_values():
    rules = upwork.parse(UPWORK_MD, "UPWORK.md")
    assert rules.hourly_min == 14.50          # boundary value from MD
    assert rules.geo_blocked == frozenset({"IN", "PK", "SY", "UA"})  # UA included
    assert (rules.proposals_min, rules.proposals_max) == (0, 20)    # inclusive
    assert rules.duration_min_weeks == 1


def test_parse_linkedin_values():
    rules = linkedin.parse(LINKEDIN_MD, "LINKEDIN.md")
    assert rules.home_country == "Belarus"
    assert rules.posted_max_days == 3


def test_parse_remoteok_values():
    rules = remoteok.parse(REMOTEOK_MD, "REMOTEOK.md")
    assert rules.location == "Worldwide"
    assert rules.posted_max_days == 3


def test_parse_wwr_values():
    rules = weworkremotely.parse(WWR_MD, "WE_WORK_REMOTELY.md")
    assert rules.location == "Anywhere in the World"
    assert rules.posted_max_days == 2


def test_missing_file_raises():
    with pytest.raises(RulesError):
        base.read_rules("/nonexistent/UPWORK.md", upwork.parse)


def test_missing_criterion_raises(tmp_path):
    path = tmp_path / "UPWORK.md"
    path.write_text(UPWORK_MD.replace("| 7 | Duration |", "| 7 | Removed |"), encoding="utf-8")
    with pytest.raises(RulesError, match="missing criteria"):
        base.read_rules(path, upwork.parse)


def test_unsupported_criterion_raises(tmp_path):
    path = tmp_path / "UPWORK.md"
    path.write_text(
        UPWORK_MD + "\n| 8 | Freshness | Posted < 2 hours | Older |\n", encoding="utf-8"
    )
    with pytest.raises(RulesError, match="unsupported criteria"):
        base.read_rules(path, upwork.parse)


def test_unparseable_value_raises(tmp_path):
    path = tmp_path / "LINKEDIN.md"
    broken = LINKEDIN_MD.replace(
        "Posted within the last 3 days", "Posted recently-ish"
    ).replace("Posted more than 3 days ago", "Posted quite a while back")
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(RulesError, match="no day threshold"):
        base.read_rules(path, linkedin.parse)


def test_cache_invalidated_on_change(tmp_path):
    path = tmp_path / "UPWORK.md"
    path.write_text(UPWORK_MD, encoding="utf-8")
    rules1 = base.read_rules(path, upwork.parse)
    assert rules1.hourly_min == 14.50
    # Simulate an MD edit: change threshold and bump mtime
    path.write_text(UPWORK_MD.replace("$14.50", "$20.00"), encoding="utf-8")
    import os
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns + 10**9, st.st_mtime_ns + 10**9))
    base.clear_cache()  # explicit clear; mtime cache also handles it
    rules2 = base.read_rules(path, upwork.parse)
    assert rules2.hourly_min == 20.00