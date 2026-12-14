"""Hard filter interface and shared helpers.

Hard filters apply the rules parsed from MD to a job dict. They contain NO
threshold values — everything comes from the parsed rules object. Missing job
data yields CheckStatus.UNKNOWN, never PASSED.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from ..models import CheckResult, CheckStatus

# ISO 8601 date or datetime (D2a fix, 2026-12-12): RemoteOK/WWR APIs return
# ISO timestamps instead of relative "X days ago" text.
_ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)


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
    """Parse '2 hours ago' / '3 days ago' / '1 week ago' / 'just posted' /
    ISO 8601 date or timestamp → age in days.

    Returns None when the value is missing or unparseable (→ Unknown).
    """
    if not posted:
        return None
    text = str(posted).strip()
    low = text.lower()
    if "just posted" in low or "today" in low or "minute" in low:
        return 0.0
    # Russian relative forms (LinkedIn guest pages may render in RU locale)
    if "только что" in low or "сегодня" in low:
        return 0.0
    if "вчера" in low:
        return 1.0
    m = re.search(r"(\d+)\s*(час\w*|день|дня|дней|недел\w*)\s*назад", low)
    if m:
        value = int(m.group(1))
        unit = m.group(2)
        if unit.startswith("час"):
            return value / 24.0
        if unit.startswith("недел"):
            return value * 7.0
        return float(value)
    m = re.search(r"(\d+)\s*(hour|day|week)s?\s*ago", low)
    if m:
        value = int(m.group(1))
        unit = m.group(2)
        if unit == "hour":
            return value / 24.0
        if unit == "day":
            return float(value)
        return float(value * 7)  # week
    # ISO 8601 (D2a fix): compute age from now (UTC)
    if _ISO_RE.match(text):
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
            return max(0.0, round(age_days, 2))
        except ValueError:
            return None
    # RFC 822 / RSS pubDate (D4 fix): 'Wed, 09 Dec 2026 15:54:32 +0000'
    try:
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(text)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
            return max(0.0, round(age_days, 2))
    except (ValueError, TypeError):
        return None
    return None