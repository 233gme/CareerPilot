"""RemoteOK hard filters — rules from Config/Filters/REMOTEOK.md (2 criteria).

VERIFIED badge criterion removed (user decision 2026-12-10; the API doesn't
expose the badge anyway).
"""

from __future__ import annotations

from ..models import CheckResult
from .base import HardFilter, failed, passed, parse_relative_days, unknown


class RemoteOKHardFilter(HardFilter):
    source = "remoteok"

    def check(self, job: dict, rules) -> list[CheckResult]:
        results: list[CheckResult] = []

        # 1. Location
        location = job.get("location")
        if not location:
            results.append(unknown("location", "job location missing"))
        elif str(location).strip().lower() == rules.location.lower():
            results.append(passed("location", rules.location))
        else:
            results.append(failed("location", f"'{location}' != '{rules.location}'"))

        # 2. Posted Date
        days = parse_relative_days(job.get("date") or job.get("time"))
        if days is None:
            results.append(unknown("posted_date", f"unparseable date: {job.get('date')!r}"))
        elif days <= rules.posted_max_days:
            results.append(passed("posted_date", f"{days}d <= {rules.posted_max_days}d"))
        else:
            results.append(failed("posted_date", f"{days}d > {rules.posted_max_days}d"))

        return results