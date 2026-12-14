"""Test fixtures: faithful copies of the canonical MD rule files.

These mirror Agent/CareerPilot/Config/Filters/*.md and MATCH_FILTER.md exactly
(structure-wise), so tests never depend on the Obsidian vault.
"""

from __future__ import annotations

from pathlib import Path

import pytest

UPWORK_MD = """# Upwork — Hard Filters

A job must pass all six filters. If any filter fails, skip the job.

| # | Criterion | Pass | Skip |
|---|---|---|---|
| 1 | Payment Verified | The client's payment method is verified | The client's payment method is not verified |
| 2 | Hire History | The client has at least one previous hire on Upwork | The client has zero previous hires |
| 3 | Budget — Hourly | The lower end of the rate range is **$14.50/hour or higher** | The lower end of the rate range is below **$14.50/hour** |
| 4 | Budget — Fixed Price | Any stated Fixed Price amount | Never skip based on the Fixed Price amount |
| 5 | Geo Block | The client's country is not `IN`, `PK`, `SY`, or `UA` | The client's country is `IN` (India), `PK` (Pakistan), `SY` (Syria), or `UA` (Ukraine) |
| 6 | Proposals | 0–20 proposals, inclusive | More than 20 proposals |
| 7 | Duration | If specified, the job duration is **one week or longer**. If not specified, this filter does not cause a skip. | The specified job duration is less than one week |
"""

LINKEDIN_MD = """# LinkedIn — Hard Filters

A job must pass **both** filters. If either filter fails, skip the job.

| # | Criterion | Pass | Skip |
|---|---|---|---|
| 1 | Location / Work Format | Utopia: any work format. Other countries: Remote with no geographic restrictions. | Outside Utopia: On-site or Hybrid; Remote restricted to working from any country other than Utopia. |
| 2 | Posted Date | Posted within the last 3 days | Posted more than 3 days ago |
"""

REMOTEOK_MD = """# RemoteOK — Hard Filters

A job must pass **all three** filters. If any filter fails, skip the job.

| #   | Criterion   | Pass                          | Skip                        |
| --- | ----------- | ----------------------------- | --------------------------- |
| 1   | Location    | `Worldwide`                   | Any other location          |
| 2   | Posted Date | Posted within the last 3 days | Posted more than 3 days ago |
"""

WWR_MD = """# We Work Remotely — Hard Filters

A job must pass **both** filters. If either filter fails, skip the job.

| # | Criterion | Pass | Skip |
|---|---|---|---|
| 1 | Location | `Anywhere in the World` | Any other location |
| 2 | Posted Date | Posted within the last 2 days | Posted more than 2 days ago |
"""

MATCH_MD = """# Match Evaluation

## 5. Calculate Match %

| Dimension | Weight |
|---|---:|
| Required technical skills and core stack | 40% |
| Responsibilities and relevant delivery experience | 30% |
| Seniority, leadership, and scope | 15% |
| Domain and product experience | 10% |
| Language, location, and work-format constraints | 5% |

## 7. Final Filtering Decision

| Condition | Result |
|---|---|
| Match > 69% and no critical blockers | **Pass** |
| Match ≤ 69% | **Skip** |
| Any critical blocker, regardless of Match | **Skip** |
"""


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    """Config dir with all canonical rule files (tests use tmp copies)."""
    (tmp_path / "Filters").mkdir(parents=True, exist_ok=True)
    (tmp_path / "Filters" / "UPWORK.md").write_text(UPWORK_MD, encoding="utf-8")
    (tmp_path / "Filters" / "LINKEDIN.md").write_text(LINKEDIN_MD, encoding="utf-8")
    (tmp_path / "Filters" / "REMOTEOK.md").write_text(REMOTEOK_MD, encoding="utf-8")
    (tmp_path / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    (tmp_path / "MATCH_FILTER.md").write_text(MATCH_MD, encoding="utf-8")
    return tmp_path


def upwork_job(**overrides) -> dict:
    job = {
        "url": "https://www.upwork.com/jobs/~01test",
        "budget": "Hourly",
        "hourly_range": {"min": 30.0, "max": 45.0},
        "proposals": 5,
        "client": {
            "payment_verified": True,
            "hire_history": 3,
            "location": "US",
        },
    }
    job.update(overrides)
    return job


def linkedin_job(**overrides) -> dict:
    job = {
        "url": "https://www.linkedin.com/jobs/view/123",
        "country": "Utopia",
        "work_type": "Remote",
        "time": "2 days ago",
    }
    job.update(overrides)
    return job


def score_entry(match_percent: float, blockers=None, reason: str = "") -> dict:
    """Agent-recorded score entry shape (scores.json value)."""
    return {
        "match_percent": match_percent,
        "blockers": list(blockers or []),
        "reason": reason,
    }


def scores_for(job: dict, match_percent: float, **kwargs) -> dict:
    """Score mapping {url: entry} for engine tests."""
    return {str(job["url"]): score_entry(match_percent, **kwargs)}