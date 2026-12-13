"""Hard filter tests: Passed/Failed/Unknown per criterion + boundary values."""

from filtering.hard.linkedin import LinkedInHardFilter
from filtering.hard.remoteok import RemoteOKHardFilter
from filtering.hard.upwork import UpworkHardFilter
from filtering.hard.weworkremotely import WWRHardFilter
from filtering.models import CheckStatus
from filtering.parser import linkedin, remoteok, upwork, weworkremotely

from fixtures import LINKEDIN_MD, REMOTEOK_MD, UPWORK_MD, WWR_MD, linkedin_job, upwork_job

UPWORK_RULES = upwork.parse(UPWORK_MD, "UPWORK.md")
LINKEDIN_RULES = linkedin.parse(LINKEDIN_MD, "LINKEDIN.md")
REMOTEOK_RULES = remoteok.parse(REMOTEOK_MD, "REMOTEOK.md")
WWR_RULES = weworkremotely.parse(WWR_MD, "WE_WORK_REMOTELY.md")


def statuses(checks):
    return {c.criterion: c.status for c in checks}


# --- Upwork -----------------------------------------------------------------

def test_upwork_all_pass():
    checks = UpworkHardFilter().check(upwork_job(), UPWORK_RULES)
    assert all(c.status == CheckStatus.PASSED for c in checks)


def test_upwork_boundary_hourly_exact_threshold():
    job = upwork_job(hourly_range={"min": 14.50})
    checks = statuses(UpworkHardFilter().check(job, UPWORK_RULES))
    assert checks["budget_hourly"] == CheckStatus.PASSED  # >= $14.50 inclusive


def test_upwork_hourly_below_threshold():
    job = upwork_job(hourly_range={"min": 14.49})
    checks = statuses(UpworkHardFilter().check(job, UPWORK_RULES))
    assert checks["budget_hourly"] == CheckStatus.FAILED


def test_upwork_fixed_price_never_skipped():
    job = upwork_job(budget="Fixed", hourly_range=None, fixed_amount=500)
    checks = statuses(UpworkHardFilter().check(job, UPWORK_RULES))
    assert checks["budget"] == CheckStatus.PASSED


def test_upwork_geo_ua_blocked():
    job = upwork_job(client={"payment_verified": True, "hire_history": 1, "location": "UA"})
    checks = statuses(UpworkHardFilter().check(job, UPWORK_RULES))
    assert checks["geo"] == CheckStatus.FAILED


def test_upwork_proposals_boundary():
    assert statuses(UpworkHardFilter().check(upwork_job(proposals=20), UPWORK_RULES))["proposals"] == CheckStatus.PASSED
    assert statuses(UpworkHardFilter().check(upwork_job(proposals=21), UPWORK_RULES))["proposals"] == CheckStatus.FAILED
    assert statuses(UpworkHardFilter().check(upwork_job(proposals=0), UPWORK_RULES))["proposals"] == CheckStatus.PASSED


def test_upwork_duration_missing_passes():
    checks = statuses(UpworkHardFilter().check(upwork_job(duration=None), UPWORK_RULES))
    assert checks["duration"] == CheckStatus.PASSED


def test_upwork_duration_less_than_week_fails():
    checks = statuses(UpworkHardFilter().check(upwork_job(duration="less than weekly"), UPWORK_RULES))
    assert checks["duration"] == CheckStatus.FAILED


def test_upwork_duration_week_passes():
    checks = statuses(UpworkHardFilter().check(upwork_job(duration="weekly"), UPWORK_RULES))
    assert checks["duration"] == CheckStatus.PASSED


def test_upwork_missing_data_is_unknown_not_passed():
    job = {"url": "x", "budget": "Hourly"}  # no client, no proposals
    checks = statuses(UpworkHardFilter().check(job, UPWORK_RULES))
    assert checks["payment_verified"] == CheckStatus.UNKNOWN
    assert checks["hire_history"] == CheckStatus.UNKNOWN
    assert checks["budget_hourly"] == CheckStatus.UNKNOWN
    assert checks["geo"] == CheckStatus.UNKNOWN
    assert checks["proposals"] == CheckStatus.UNKNOWN


# --- LinkedIn ---------------------------------------------------------------

def test_linkedin_belarus_any_format():
    checks = statuses(LinkedInHardFilter().check(linkedin_job(country="Belarus", work_type="On-site"), LINKEDIN_RULES))
    assert checks["location"] == CheckStatus.PASSED


def test_linkedin_abroad_requires_remote():
    checks = statuses(LinkedInHardFilter().check(linkedin_job(country="Poland", work_type="On-site"), LINKEDIN_RULES))
    assert checks["location"] == CheckStatus.FAILED
    checks = statuses(LinkedInHardFilter().check(linkedin_job(country="Poland", work_type="Remote"), LINKEDIN_RULES))
    assert checks["location"] == CheckStatus.PASSED


def test_linkedin_posted_boundary():
    checks = statuses(LinkedInHardFilter().check(linkedin_job(time="3 days ago"), LINKEDIN_RULES))
    assert checks["posted_date"] == CheckStatus.PASSED  # exactly 3 days
    checks = statuses(LinkedInHardFilter().check(linkedin_job(time="4 days ago"), LINKEDIN_RULES))
    assert checks["posted_date"] == CheckStatus.FAILED


def test_linkedin_missing_data_unknown():
    checks = statuses(LinkedInHardFilter().check({"url": "x"}, LINKEDIN_RULES))
    assert checks["location"] == CheckStatus.UNKNOWN
    assert checks["posted_date"] == CheckStatus.UNKNOWN


def test_linkedin_abroad_missing_format_is_unknown():
    # Decision 2026-12-12: no work format on card → Unknown → Pending, not Skip
    checks = statuses(LinkedInHardFilter().check(linkedin_job(country="Poland", work_type=""), LINKEDIN_RULES))
    assert checks["location"] == CheckStatus.UNKNOWN


# --- RemoteOK / WWR ----------------------------------------------------------

def test_remoteok_passes_without_verified_field():
    # VERIFIED criterion removed (user decision 2026-12-10) — job without it passes
    job = {"url": "x", "location": "Worldwide", "date": "1 day ago"}
    checks = statuses(RemoteOKHardFilter().check(job, REMOTEOK_RULES))
    assert all(v == CheckStatus.PASSED for v in checks.values())


def test_remoteok_all_pass():
    job = {"url": "x", "location": "Worldwide", "date": "2 days ago"}
    checks = statuses(RemoteOKHardFilter().check(job, REMOTEOK_RULES))
    assert all(v == CheckStatus.PASSED for v in checks.values())


def test_remoteok_posted_boundary():
    job = {"url": "x", "location": "Worldwide", "date": "4 days ago"}
    checks = statuses(RemoteOKHardFilter().check(job, REMOTEOK_RULES))
    assert checks["posted_date"] == CheckStatus.FAILED  # > 3 days


def test_remoteok_missing_location_unknown():
    checks = statuses(RemoteOKHardFilter().check({"url": "x", "date": "1 day ago"}, REMOTEOK_RULES))
    assert checks["location"] == CheckStatus.UNKNOWN


def test_wwr_location_and_freshness():
    job = {"url": "x", "location": "Anywhere in the World", "date": "1 day ago"}
    checks = statuses(WWRHardFilter().check(job, WWR_RULES))
    assert all(v == CheckStatus.PASSED for v in checks.values())
    job["date"] = "3 days ago"
    checks = statuses(WWRHardFilter().check(job, WWR_RULES))
    assert checks["posted_date"] == CheckStatus.FAILED  # > 2 days