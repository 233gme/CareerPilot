"""D5 fix tests: proposals_tier contract in the Upwork hard filter."""

from filtering.hard.upwork import UpworkHardFilter
from filtering.parser import upwork

from fixtures import UPWORK_MD

UPWORK_RULES = upwork.parse(UPWORK_MD, "UPWORK.md")


def _base_job(**extra):
    job = {
        "client": {"payment_verified": True, "hire_history": True, "location": "USA"},
        "budget_type": "hourly",
        "hourly_range": {"min": 25.0, "max": 50.0},
    }
    job.update(extra)
    return job


def _proposals_checks(job):
    checks = UpworkHardFilter().check(job, UPWORK_RULES)
    return [c for c in checks if c.criterion == "proposals"]


def test_tier_within_range_passes():
    check = _proposals_checks(_base_job(proposals_tier={"min": 10, "max": 15}))[0]
    assert check.status.value == "passed"


def test_tier_more_than_max_fails():
    check = _proposals_checks(_base_job(proposals_tier={"more_than": 20}))[0]
    assert check.status.value == "failed"


def test_tier_more_than_below_max_is_unknown():
    check = _proposals_checks(_base_job(proposals_tier={"more_than": 10}))[0]
    assert check.status.value == "unknown"


def test_tier_outside_range_fails():
    check = _proposals_checks(_base_job(proposals_tier={"min": 25, "max": 40}))[0]
    assert check.status.value == "failed"


def test_tier_straddling_boundary_is_unknown():
    check = _proposals_checks(_base_job(proposals_tier={"min": 15, "max": 25}))[0]
    assert check.status.value == "unknown"


def test_exact_int_still_supported():
    assert _proposals_checks(_base_job(proposals=12))[0].status.value == "passed"
    assert _proposals_checks(_base_job(proposals=35))[0].status.value == "failed"