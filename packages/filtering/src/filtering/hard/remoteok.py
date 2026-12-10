"""RemoteOK hard filters — rules from Config/Filters/REMOTEOK.md (3 criteria).

Note: the RemoteOK JSON API does not expose the VERIFIED badge — jobs fetched
via API will typically get Unknown → Pending (never a false Pass).
"""

from __future__ import annotations

from ..models import CheckResult
from .base import HardFilter, failed, passed, parse_relative_days, unknown


class RemoteOKHardFilter(HardFilter):
    source = "remoteok"

    def check(self, job: dict, rules) -> list[CheckResult]:
        results: list[CheckResult] = []

        # 1. Verified badge
        verified = job.get("verified")
        if verified is None:
            results.append(unknown("verified", "VERIFIED badge data not available"))
        elif verified:
            results.append(passed("verified"))
        else:
            results.append(failed("verified", "no VERIFIED badge"))

        # 2. Location
        location = job.get("location")
        if not location:
            results.append(unknown("location", "job location missing"))
        elif str(location).strip().lower() == rules.location.lower():
            results.append(passed("location", rules.location))
        else:
            results.append(failed("location", f"'{location}' != '{rules.location}'"))

        # 3. Posted Date
        days = parse_relative_days(job.get("date") or job.get("time"))
        if days is None:
            results.append(unknown("posted_date", f"unparseable date: {job.get('date')!r}"))
        elif days <= rules.posted_max_days:
            results.append(passed("posted_date", f"{days}d <= {rules.posted_max_days}d"))
        else:
            results.append(failed("posted_date", f"{days}d > {rules.posted_max_days}d"))

        return results