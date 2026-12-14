"""The single filtering pipeline used by all platforms.

Order (fixed):
  1. Load ONLY this source's MD rules (lazy, cached by mtime).
     Rules problem → PENDING ("rules error"), never Pass.
  2. Hard filters (Python, deterministic).
     Any FAILED → SKIP. Any UNKNOWN → PENDING. Match is NOT computed.
  3. Match (agent-scored) — only if all hard checks PASSED.
     The Hermes Agent (Qwen) scores candidates against MATCH_FILTER.md and
     records them via `filtering.cli score` (scores.json, keyed by URL).
     No score yet → PENDING ("awaiting agent score").
     Critical blocker → SKIP (overrides numeric Match).
     Match% <= threshold → SKIP. Otherwise → PASS.

Pending is never a positive result and never enters the passed list.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from .config import resolve_config_dir
from .match import MatchRulesError, parse_match_rules
from .models import CheckStatus, DecisionStatus, FilterDecision, MatchResult
from .parser.base import RulesError
from .registry import UnknownSourceError, get_hard_filter, parse_source_rules


def filter_job(
    job: dict,
    source: str,
    config_dir: Path | None = None,
    scores: Mapping[str, dict] | None = None,
) -> FilterDecision:
    url = str(job.get("url") or "unknown")
    config_dir = config_dir or resolve_config_dir()

    # 1. Rules (only this source's MD file)
    try:
        rules = parse_source_rules(source, config_dir)
    except UnknownSourceError as exc:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="rules", reasons=[f"rules error: {exc}"],
        )
    except RulesError as exc:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="rules", reasons=[f"rules error: {exc}"],
        )

    # 2. Hard filters
    try:
        hard_filter = get_hard_filter(source)
        checks = hard_filter.check(job, rules)
    except Exception as exc:  # internal error → Pending, never Pass
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="hard", reasons=[f"filter error: {exc}"],
        )

    failed = [c for c in checks if c.status == CheckStatus.FAILED]
    unknown = [c for c in checks if c.status == CheckStatus.UNKNOWN]

    if failed:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.SKIP,
            stage="hard",
            reasons=[f"{c.criterion}: {c.reason}" for c in failed],
            checks=checks,
        )
    if unknown:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="hard",
            reasons=[f"{c.criterion}: {c.reason}" for c in unknown],
            checks=checks,
        )

    # 3. Match (only when hard filters fully passed) — agent-scored
    try:
        match_rules = parse_match_rules(config_dir)
    except MatchRulesError as exc:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="match", reasons=[f"Match unknown: match rules error: {exc}"],
            checks=checks,
        )

    entry = scores.get(url) if scores is not None else None
    if entry is None:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="match", reasons=["Match unknown: awaiting agent score"],
            checks=checks,
        )

    try:
        match = MatchResult(
            match_percent=float(entry["match_percent"]),
            blockers=[str(b) for b in entry.get("blockers") or []],
            reason=str(entry.get("reason") or ""),
        )
    except (KeyError, TypeError, ValueError) as exc:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.PENDING,
            stage="match", reasons=[f"Match unknown: invalid score entry: {exc}"],
            checks=checks,
        )

    if match.blockers:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.SKIP, stage="match",
            reasons=[f"critical blocker: {b}" for b in match.blockers],
            checks=checks, match=match,
        )
    if match.match_percent <= match_rules.threshold:
        return FilterDecision(
            url=url, source=source, status=DecisionStatus.SKIP, stage="match",
            reasons=[f"Match {match.match_percent}% <= {match_rules.threshold}%"],
            checks=checks, match=match,
        )
    return FilterDecision(
        url=url, source=source, status=DecisionStatus.PASS, stage="match",
        reasons=[
            f"Match {match.match_percent}% > {match_rules.threshold}%, no blockers"
            + (f" ({match.reason})" if match.reason else "")
        ],
        checks=checks, match=match,
    )