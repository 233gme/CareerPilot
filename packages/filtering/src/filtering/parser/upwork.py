"""Upwork hard-filter rules parsed from Config/Filters/UPWORK.md.

Expected criteria (canonical MD is the source of truth):
Payment Verified / Hire History / Budget - Hourly / Budget - Fixed Price /
Geo Block / Proposals / Duration / Posted Date.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .base import (RulesError, country_codes, criteria_map, int_range,
                   money, posted_max_days, weeks_from_text)

EXPECTED = {
    "payment verified",
    "hire history",
    "budget - hourly",
    "budget - fixed price",
    "geo block",
    "proposals",
    "duration",
    "posted date",
}


@dataclass(frozen=True)
class UpworkRules:
    hourly_min: float
    geo_blocked: frozenset[str]
    proposals_min: int
    proposals_max: int
    duration_min_weeks: int
    posted_max_days: float


def parse(text: str, path: Path | str) -> UpworkRules:
    cmap = criteria_map(text)
    names = set(cmap)

    missing = EXPECTED - names
    if missing:
        raise RulesError(str(path), f"missing criteria: {sorted(missing)}")
    extra = names - EXPECTED
    if extra:
        raise RulesError(str(path), f"unsupported criteria: {sorted(extra)}")

    hourly_cells = cmap["budget - hourly"]
    hourly_min = next((v for c in hourly_cells if (v := money(c)) is not None), None)
    if hourly_min is None:
        raise RulesError(str(path), "Budget - Hourly: no $ amount found in Pass/Skip cells")

    geo_cells = cmap["geo block"]
    geo = set().union(*(country_codes(c) for c in geo_cells)) if geo_cells else set()
    if not geo:
        raise RulesError(str(path), "Geo Block: no country codes found")

    props_cells = cmap["proposals"]
    props_range = next((v for c in props_cells if (v := int_range(c)) is not None), None)
    if props_range is None:
        raise RulesError(str(path), "Proposals: no inclusive range (e.g. 0-20) found")

    dur_cells = cmap["duration"]
    weeks = next((v for c in dur_cells if (v := weeks_from_text(c)) is not None), None)
    if weeks is None:
        raise RulesError(str(path), "Duration: no week threshold found")

    posted_cells = cmap["posted date"]
    posted_max = next((v for c in posted_cells if (v := posted_max_days(c)) is not None), None)
    if posted_max is None:
        raise RulesError(str(path), "Posted Date: no freshness threshold found")

    return UpworkRules(
        hourly_min=hourly_min,
        geo_blocked=frozenset(geo),
        proposals_min=props_range[0],
        proposals_max=props_range[1],
        duration_min_weeks=weeks,
        posted_max_days=posted_max,
    )