"""Upwork hard filters — rules from Config/Filters/UPWORK.md (8 criteria).

Field mapping (the only Upwork knowledge kept in Python):
  payment verified  → client.payment_verified (bool)
  hire history      → client.hire_history (bool or count)
  budget hourly     → budget == "Fixed" or fixed_amount → always passed;
                      else hourly_range.min vs rules.hourly_min
  geo block         → client.location vs rules.geo_blocked
  proposals         → job.proposals vs [rules.proposals_min, rules.proposals_max]
  duration          → job.duration; missing → passed (per MD);
                      "less than …" → failed; week/month keyword → passed
  posted date       → job.posted / job.time / job.date_posted via
                      parse_relative_days vs rules.posted_max_days
                      (freshness criterion added by user 2026-12-14: 2 hours)
"""

from __future__ import annotations

import re

from ..models import CheckResult
from .base import HardFilter, failed, passed, parse_relative_days, unknown


class UpworkHardFilter(HardFilter):
    source = "upwork"

    def check(self, job: dict, rules) -> list[CheckResult]:
        results: list[CheckResult] = []
        client = job.get("client") or {}

        # 1. Payment Verified
        payment = client.get("payment_verified")
        if payment is None:
            results.append(unknown("payment_verified", "client.payment_verified missing"))
        elif payment:
            results.append(passed("payment_verified"))
        else:
            results.append(failed("payment_verified", "payment not verified"))

        # 2. Hire History
        hire = client.get("hire_history")
        if hire is None:
            results.append(unknown("hire_history", "client.hire_history missing"))
        elif hire is True or (isinstance(hire, (int, float)) and hire > 0):
            results.append(passed("hire_history"))
        else:
            results.append(failed("hire_history", "zero previous hires"))

        # 3/4. Budget — Hourly / Fixed Price
        budget = str(job.get("budget") or "").lower()
        budget_type = job.get("budget_type")
        if budget_type == "fixed" or budget == "fixed" or job.get("fixed_amount") is not None:
            results.append(passed("budget", "fixed-price: amount never skipped"))
        else:
            hourly_range = job.get("hourly_range") or {}
            min_rate = hourly_range.get("min")
            if min_rate is None:
                results.append(unknown("budget_hourly", "hourly_range.min missing"))
            elif min_rate >= rules.hourly_min:
                results.append(passed("budget_hourly", f"${min_rate} >= ${rules.hourly_min}"))
            else:
                results.append(
                    failed("budget_hourly", f"${min_rate} < ${rules.hourly_min}")
                )

        # 5. Geo Block
        location = client.get("location")
        if not location:
            results.append(unknown("geo", "client.location missing"))
        elif str(location).upper() in rules.geo_blocked:
            results.append(failed("geo", f"geo={location}"))
        else:
            results.append(passed("geo", f"geo={location}"))

        # 6. Proposals (inclusive range).
        #    Supports exact ints and the listing tier widget (D5 fix).
        tier = job.get("proposals_tier")
        proposals = job.get("proposals")
        if tier and "more_than" in tier:
            if tier["more_than"] >= rules.proposals_max:
                results.append(failed("proposals", f"more than {tier['more_than']} (max {rules.proposals_max})"))
            else:
                results.append(unknown("proposals", f"tier 'more than {tier['more_than']}' can exceed {rules.proposals_max}"))
        elif tier and {"min", "max"} <= set(tier):
            lo, hi = tier["min"], tier["max"]
            if hi <= rules.proposals_max and lo >= rules.proposals_min:
                results.append(passed("proposals", f"tier [{lo}, {hi}] within [{rules.proposals_min}, {rules.proposals_max}]"))
            elif lo > rules.proposals_max or hi < rules.proposals_min:
                results.append(failed("proposals", f"tier [{lo}, {hi}] outside range"))
            else:
                results.append(unknown("proposals", f"tier [{lo}, {hi}] straddles boundary"))
        elif proposals is None or not isinstance(proposals, int) or proposals < 0:
            results.append(unknown("proposals", "job.proposals missing/invalid"))
        elif rules.proposals_min <= proposals <= rules.proposals_max:
            results.append(passed("proposals", f"{proposals} in [{rules.proposals_min}, {rules.proposals_max}]"))
        else:
            results.append(
                failed("proposals", f"{proposals} outside [{rules.proposals_min}, {rules.proposals_max}]")
            )

        # 7. Duration (only when specified)
        duration = job.get("duration")
        if duration in (None, ""):
            results.append(passed("duration", "not specified — does not cause skip"))
        else:
            text = str(duration).lower()
            if "less than" in text:
                results.append(failed("duration", f"duration '{duration}' < minimum"))
            elif re.search(r"week|month", text):
                results.append(passed("duration", f"duration '{duration}'"))
            else:
                results.append(unknown("duration", f"unrecognized duration: {duration}"))

        # 8. Posted Date (freshness gate, user rule 2026-12-14)
        posted = job.get("posted") or job.get("time") or job.get("date_posted")
        days = parse_relative_days(posted)
        if days is None:
            results.append(unknown("posted_date", f"unparseable posted: {posted!r}"))
        elif days <= rules.posted_max_days:
            results.append(passed("posted_date", f"{days}d <= {rules.posted_max_days}d"))
        else:
            results.append(failed("posted_date", f"{days}d > {rules.posted_max_days}d"))

        return results