"""LinkedIn hard-filter rules parsed from Config/Filters/LINKEDIN.md.

Expected criteria: Location / Work Format, Posted Date.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .base import RulesError, criteria_map, day_count

EXPECTED = {
    "location / work format",
    "posted date",
}


@dataclass(frozen=True)
class LinkedInRules:
    home_country: str      # country with "any work format" allowed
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

    loc_cells = cmap["location / work format"]
    home_country = None
    for cell in loc_cells:
        m = re.match(r"^([A-Za-z ]+?)\s*:", cell)
        if m:
            home_country = m.group(1).strip()
            break
    if not home_country:
        raise RulesError(str(path), "Location / Work Format: home country not parseable")

    posted_cells = cmap["posted date"]
    days = next((v for c in posted_cells if (v := day_count(c)) is not None), None)
    if days is None:
        raise RulesError(str(path), "Posted Date: no day threshold found")

    return LinkedInRules(home_country=home_country, posted_max_days=days)