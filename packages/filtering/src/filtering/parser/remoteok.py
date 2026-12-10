"""RemoteOK hard-filter rules parsed from Config/Filters/REMOTEOK.md.

Expected criteria: Location, Posted Date.
(VERIFIED badge criterion removed by user 2026-12-10 — the RemoteOK API
does not expose it anyway.)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .base import RulesError, backtick_value, criteria_map, day_count

EXPECTED = {
    "location",
    "posted date",
}


@dataclass(frozen=True)
class RemoteOKRules:
    location: str
    posted_max_days: int


def parse(text: str, path: Path | str) -> RemoteOKRules:
    cmap = criteria_map(text)
    names = set(cmap)

    missing = EXPECTED - names
    if missing:
        raise RulesError(str(path), f"missing criteria: {sorted(missing)}")
    extra = names - EXPECTED
    if extra:
        raise RulesError(str(path), f"unsupported criteria: {sorted(extra)}")

    loc_cells = cmap["location"]
    location = next((v for c in loc_cells if (v := backtick_value(c)) is not None), None)
    if not location:
        raise RulesError(str(path), "Location: no backtick-quoted location value found")

    posted_cells = cmap["posted date"]
    days = next((v for c in posted_cells if (v := day_count(c)) is not None), None)
    if days is None:
        raise RulesError(str(path), "Posted Date: no day threshold found")

    return RemoteOKRules(location=location, posted_max_days=days)