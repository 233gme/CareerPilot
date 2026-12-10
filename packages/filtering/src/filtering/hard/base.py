"""Hard filter interface and shared helpers.

Hard filters apply the rules parsed from MD to a job dict. They contain NO
threshold values — everything comes from the parsed rules object. Missing job
data yields CheckStatus.UNKNOWN, never PASSED.
"""

from __future__ import annotations

import re

from ..models import CheckResult, CheckStatus


class HardFilter:
    source: str = ""

    def check(self, job: dict, rules) -> list[CheckResult]:
        raise NotImplementedError


def passed(criterion: str, reason: str = "") -> CheckResult:
    return CheckResult(criterion, CheckStatus.PASSED, reason)


def failed(criterion: str, reason: str = "") -> CheckResult:
    return CheckResult(criterion, CheckStatus.FAILED, reason)


def unknown(criterion: str, reason: str = "no data") -> CheckResult:
    return CheckResult(criterion, CheckStatus.UNKNOWN, reason)


def parse_relative_days(posted: str | None) -> float | None:
    """Parse '2 hours ago' / '3 days ago' / '1 week ago' / 'just posted' → days.

    Returns None when the value is missing or unparseable (→ Unknown).
    """
    if not posted:
        return None
    text = str(posted).lower()
    if "just posted" in text or "today" in text or "minute" in text:
        return 0.0
    m = re.search(r"(\d+)\s*(hour|day|week)s?\s*ago", text)
    if not m:
        return None
    value = int(m.group(1))
    unit = m.group(2)
    if unit == "hour":
        return value / 24.0
    if unit == "day":
        return float(value)
    return float(value * 7)  # week