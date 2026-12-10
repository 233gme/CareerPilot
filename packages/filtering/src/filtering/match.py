"""Unified Match module — used by ALL platforms (no per-source duplication).

Weights (40/30/15/10/5), the Pass threshold (>69%) and blocker categories are
read at runtime from Config/MATCH_FILTER.md — nothing is hard-coded here.

The LLM (Bonsai via the lmstudio package) returns per-dimension fulfillment
ratios and critical blockers; Python validates the reply and computes Match%
deterministically from the MD weights. Any problem → typed error; the engine
turns it into Pending (never Pass).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from lmstudio import LMStudioClient, extract_json

from .config import resolve_config_dir
from .parser.base import RulesError, table_rows


class MatchRulesError(RulesError):
    """MATCH_FILTER.md is missing, damaged, or has an unsupported structure."""


@dataclass(frozen=True)
class MatchRules:
    weights: dict[str, float]   # dimension name → weight (sum ≈ 1.0)
    threshold: float            # Pass requires Match% > threshold
    md_text: str                # full MD text, passed to the model as context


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


class MatchEvaluator:
    def __init__(self, client: LMStudioClient, rules: MatchRules):
        self.client = client
        self.rules = rules

    def evaluate(self, job: dict) -> dict:
        """Return {"match_percent": float, "blockers": [str], "dimensions": {...}}.

        Raises ValueError/LMStudioError on invalid model output — caller maps
        those to Pending ("Match unknown").
        """
        dims_json = ", ".join(f'"{d}": 0.0' for d in self.rules.weights)
        prompt = (
            "Evaluate the vacancy below against the candidate profile from the "
            "Match Evaluation guidelines.\n\n"
            f"Vacancy:\n{json.dumps(job, ensure_ascii=False)[:6000]}\n\n"
            "Return ONLY a JSON object:\n"
            '{"dimensions": {' + dims_json + '}, "blockers": ["..."]}\n'
            "Each dimension value is a fulfillment ratio 0..1 "
            "(1.0 fully supported, 0.75 strong, 0.5 partial/transferable, "
            "0.25 weak, 0 no evidence or mismatch). "
            "blockers: list of critical blocker descriptions, empty list if none."
        )
        data = self.client.chat_json(prompt, system=self.rules.md_text[:8000])
        return self._validate(data)

    def _validate(self, data) -> dict:
        if not isinstance(data, dict):
            raise ValueError(f"Match reply is not an object: {str(data)[:120]}")
        dimensions = data.get("dimensions")
        blockers = data.get("blockers")
        if not isinstance(dimensions, dict):
            raise ValueError("Match reply: 'dimensions' missing or not an object")
        if not isinstance(blockers, list) or not all(isinstance(b, str) for b in blockers):
            raise ValueError("Match reply: 'blockers' missing or not a list of strings")

        missing = set(self.rules.weights) - set(dimensions)
        extra = set(dimensions) - set(self.rules.weights)
        if missing:
            raise ValueError(f"Match reply: dimensions missing {sorted(missing)}")
        if extra:
            raise ValueError(f"Match reply: unexpected dimensions {sorted(extra)}")

        ratios: dict[str, float] = {}
        for name, value in dimensions.items():
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"Match reply: dimension {name!r} is not a number")
            if not 0.0 <= float(value) <= 1.0:
                raise ValueError(f"Match reply: dimension {name!r} ratio out of [0, 1]")
            ratios[name] = float(value)

        match_percent = round(
            sum(self.rules.weights[d] * ratios[d] for d in ratios) * 100.0, 1
        )
        return {
            "match_percent": match_percent,
            "blockers": blockers,
            "dimensions": ratios,
        }