"""Runtime MD rule parsing.

The MD files in Config/Filters/*.md and Config/MATCH_FILTER.md are the SINGLE
source of platform rules. Python modules here only know:
  - which criterion maps to which job field (the "supported grammar"),
  - how to extract values (money, day counts, country codes, ranges).
No thresholds, geo lists, or day limits are hard-coded anywhere: every value
is read from the MD file at runtime (cached by mtime+size).

Any structural problem (missing file, missing/extra criterion, unparseable
value) raises RulesError — the caller must NOT treat it as a passed filter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


class RulesError(Exception):
    """MD rules file is missing, damaged, or contains an unsupported condition."""

    def __init__(self, path: str, problem: str):
        self.path = path
        self.problem = problem
        super().__init__(f"{path}: {problem}")


def _norm(cell: str) -> str:
    """Normalize a table cell for criterion matching."""
    return re.sub(r"\s+", " ", cell.replace("—", "-").replace("–", "-")).strip().lower()


def table_rows(text: str) -> list[list[str]]:
    """Extract data rows from a markdown table (header and separator skipped)."""
    rows: list[list[str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or cells[0] in ("#", ""):
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue  # separator row
        rows.append(cells)
    return rows


def criteria_map(text: str) -> dict[str, list[str]]:
    """{normalized criterion name: [pass_cell, skip_cell, ...]} from the first table.

    Table layout: | # | Criterion | Pass | Skip | — the name is column 2.
    """
    result: dict[str, list[str]] = {}
    for row in table_rows(text):
        if len(row) < 3:
            continue
        name = _norm(row[1])
        result.setdefault(name, []).extend(row[2:])
    return result


# --- value extractors -------------------------------------------------------

def money(cell: str) -> float | None:
    m = re.search(r"\$\s*([\d,]+(?:\.\d+)?)", cell)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def day_count(cell: str) -> int | None:
    m = re.search(r"(\d+)\s*day", cell, re.IGNORECASE)
    return int(m.group(1)) if m else None


def posted_max_days(cell: str) -> float | None:
    """Parse a freshness threshold like 'last 2 hours' / 'last 3 days' → days."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*(hours?|days?|weeks?)\b", cell, re.IGNORECASE)
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith("hour"):
        return value / 24.0
    if unit.startswith("week"):
        return value * 7.0
    return value


def int_range(cell: str) -> tuple[int, int] | None:
    m = re.search(r"(\d+)\s*[-–]\s*(\d+)", cell)
    return (int(m.group(1)), int(m.group(2))) if m else None


def country_codes(cell: str) -> set[str]:
    return set(re.findall(r"`([A-Za-z]{2})`", cell))


def backtick_value(cell: str) -> str | None:
    m = re.search(r"`([^`]+)`", cell)
    return m.group(1).strip() if m else None


def weeks_from_text(cell: str) -> int | None:
    m = re.search(r"(one|\d+)\s*week", cell, re.IGNORECASE)
    if not m:
        return None
    word = m.group(1).lower()
    return 1 if word == "one" else int(word)


# --- file reading with cache -------------------------------------------------

_CACHE: dict[str, tuple[float, int, object]] = {}


def read_rules(path: Path | str, parse_fn) -> object:
    """Read + parse an MD rules file, cached by (mtime, size).

    Raises RulesError on any structural problem (never returns empty success).
    """
    path = Path(path)
    if not path.exists():
        raise RulesError(str(path), "file not found")
    stat = path.stat()
    key = str(path)
    hit = _CACHE.get(key)
    if hit and hit[0] == stat.st_mtime and hit[1] == stat.st_size:
        return hit[2]
    text = path.read_text(encoding="utf-8")
    rules = parse_fn(text, path)  # raises RulesError internally
    _CACHE[key] = (stat.st_mtime, stat.st_size, rules)
    return rules


def clear_cache() -> None:
    _CACHE.clear()


@dataclass(frozen=True)
class ParsedFile:
    path: str
    text: str