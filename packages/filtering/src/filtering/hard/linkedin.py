"""LinkedIn hard filters — rules from Config/Filters/LINKEDIN.md (2 criteria).

1. Location / Work Format: home country (parsed from MD) → any format passes;
   other countries → work format must be remote.
2. Posted Date: within rules.posted_max_days.

Limitation: "Remote with no geographic restrictions" is checked as work-format
remote only; restriction wording in descriptions is not parsed deterministically.
"""

from __future__ import annotations

from ..models import CheckResult
from .base import HardFilter, failed, passed, parse_relative_days, unknown


class LinkedInHardFilter(HardFilter):
    source = "linkedin"

    def check(self, job: dict, rules) -> list[CheckResult]:
        results: list[CheckResult] = []

        # 1. Location / Work Format
        country = job.get("country") or job.get("location_country")
        work_type = str(job.get("work_type") or "")
        if not country:
            results.append(unknown("location", "job country/location missing"))
        elif str(country).strip().lower() == rules.home_country.lower():
            results.append(passed("location", f"{rules.home_country}: any work format allowed"))
        elif not work_type:
            # Decision 2026-12-12: missing work format is Unknown → Pending,
            # never a silent Skip (project principle: no data ≠ failed).
            results.append(unknown("location", "work format unknown — cannot confirm remote"))
        elif "remote" in work_type.lower():
            results.append(passed("location", f"{country}: remote"))
        else:
            results.append(
                failed("location", f"{country}: work format '{work_type}' is not remote")
            )

        # 2. Posted Date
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