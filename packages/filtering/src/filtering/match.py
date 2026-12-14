"""Unified Match rules module — used by ALL platforms (no per-source duplication).

Weights (40/30/15/10/5), the Pass threshold (>69%) and blocker categories are
read at runtime from Config/MATCH_FILTER.md — nothing is hard-coded here.

The Match judgement itself is made by the Hermes Agent (Qwen) in context,
against the MD text returned by parse_match_rules(). Python never calls a
model server: it validates the agent-recorded score (see scores.py) and
applies the threshold deterministically in engine.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .config import resolve_config_dir
from .parser.base import RulesError, table_rows


class MatchRulesError(RulesError):
    """MATCH_FILTER.md is missing, damaged, or has an unsupported structure."""


@dataclass(frozen=True)
class MatchRules:
    weights: dict[str, float]   # dimension name → weight (sum ≈ 1.0)
    threshold: float            # Pass requires Match% > threshold
    md_text: str                # full MD text — the rubric the agent scores against


def parse_match_rules(config_dir: Path | None = None) -> MatchRules:
    path = Path(config_dir or resolve_config_dir()) / "MATCH_FILTER.md"
    if not path.exists():
        raise MatchRulesError(str(path), "file not found")
    text = path.read_text(encoding="utf-8")

    weights: dict[str, float] = {}
    for row in table_rows(text):
        if len(row) < 2:
            continue
        name, value = row[0].strip(), row[-1].strip()
        if name.lower() == "dimension":
            continue
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", value)
        if m and name:
            weights[name] = float(m.group(1)) / 100.0
    if not weights:
        raise MatchRulesError(str(path), "no weight table found")

    m = re.search(r"Match\s*>\s*(\d+(?:\.\d+)?)\s*%", text)
    if not m:
        raise MatchRulesError(str(path), "no Pass threshold ('Match > NN%') found")
    threshold = float(m.group(1))

    return MatchRules(weights=weights, threshold=threshold, md_text=text)