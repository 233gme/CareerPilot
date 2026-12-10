"""We Work Remotely hard filters — rules from Config/Filters/WE_WORK_REMOTELY.md.

Canonical file (the draft weworkremotely.md is not used — confirmed by user).
"""

from __future__ import annotations

from ..models import CheckResult
from .base import HardFilter, failed, passed, parse_relative_days, unknown


class WWRHardFilter(HardFilter):
    source = "weworkremotely"

    def check(self, job: dict, rules) -> list[CheckResult]:
        results: list[CheckResult] = []

        # 1. Location
        location = job.get("location") or job.get("region")
        if not location:
            results.append(unknown("location", "job location missing"))
        elif str(location).strip().lower() == rules.location.lower():
            results.append(passed("location", rules.location))
        else:
            results.append(failed("location", f"'{location}' != '{rules.location}'"))

        # 2. Posted Date
        days = parse_relative_days(job.get("date") or job.get("pubDate") or job.get("time"))
        if days is None:
            results.append(unknown("posted_date", f"unparseable date: {job.get('date')!r}"))
        elif days <= rules.posted_max_days:
            results.append(passed("posted_date", f"{days}d <= {rules.posted_max_days}d"))
        else:
            results.append(failed("posted_date", f"{days}d > {rules.posted_max_days}d"))

        return results