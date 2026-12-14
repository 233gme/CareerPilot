"""LinkedIn hard-filter rules parsed from Config/Filters/LINKEDIN.md.

Expected criteria: Posted Date (single rule, user decision 2026-12-14:
the Location / Work Format criterion was removed — the guest API cannot
confirm work format reliably, so it only produced Pending noise).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .base import RulesError, criteria_map, day_count

EXPECTED = {
    "posted date",
}


@dataclass(frozen=True)
class LinkedInRules:
    posted_max_days: int


def parse(text: str, path: Path | str) -> LinkedInRules:
    cmap = criteria_map(text)
    names = set(cmap)

    missing = EXPECTED - names
    if missing:
        raise RulesError(str(path), f"missing criteria: {sorted(missing)}")
    extra = names - EXPECTED
    if extra:
        raise RulesError(str(path), f"unsupported criteria: {sorted(extra)}")

    posted_cells = cmap["posted date"]
    days = next((v for c in posted_cells if (v := day_count(c)) is not None), None)
    if days is None:
        raise RulesError(str(path), "Posted Date: no day threshold found")

    return LinkedInRules(posted_max_days=days)