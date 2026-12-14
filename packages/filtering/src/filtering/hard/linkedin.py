"""LinkedIn hard filters — rules from Config/Filters/LINKEDIN.md (1 criterion).

Posted Date: within rules.posted_max_days.

The Location / Work Format criterion was removed by user decision 2026-12-14:
the guest API cannot confirm work format reliably, so the rule only produced
Unknown → Pending noise. Freshness is the single LinkedIn gate.
"""

from __future__ import annotations

from ..models import CheckResult
from .base import HardFilter, failed, passed, parse_relative_days, unknown


class LinkedInHardFilter(HardFilter):
    source = "linkedin"

    def check(self, job: dict, rules) -> list[CheckResult]:
        results: list[CheckResult] = []

        # Posted Date
        days = parse_relative_days(job.get("time"))
        if days is None:
            results.append(unknown("posted_date", f"unparseable time: {job.get('time')!r}"))
        elif days <= rules.posted_max_days:
            results.append(passed("posted_date", f"{days}d <= {rules.posted_max_days}d"))
        else:
            results.append(
                failed("posted_date", f"{days}d > {rules.posted_max_days}d")
            )

        return results