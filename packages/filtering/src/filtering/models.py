"""Statuses and result models for the filtering pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class CheckStatus(str, Enum):
    """Result of a single hard-filter criterion check."""

    PASSED = "passed"    # condition verified and satisfied
    FAILED = "failed"    # condition verified and NOT satisfied
    UNKNOWN = "unknown"  # not enough data to verify — never counts as passed


class DecisionStatus(str, Enum):
    """Final job decision."""

    PASS = "pass"      # all hard filters passed + Match > threshold + no blockers
    SKIP = "skip"      # definitive rejection (failed hard filter, blocker, or low Match)
    PENDING = "pending"  # temporary: missing data / rules error / Match unknown.
    # NOT a positive result; waits for re-processing (Hermes Agent / CLI retry).


@dataclass(frozen=True)
class CheckResult:
    criterion: str
    status: CheckStatus
    reason: str = ""


@dataclass(frozen=True)
class MatchResult:
    match_percent: float
    blockers: list[str] = field(default_factory=list)
    dimensions: dict[str, float] = field(default_factory=dict)


@dataclass
class FilterDecision:
    url: str
    source: str
    status: DecisionStatus
    stage: str  # "rules" | "hard" | "match"
    reasons: list[str] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)
    match: MatchResult | None = None

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "source": self.source,
            "status": self.status.value,
            "stage": self.stage,
            "reasons": self.reasons,
            "checks": [
                {"criterion": c.criterion, "status": c.status.value, "reason": c.reason}
                for c in self.checks
            ],
            "match": {
                "match_percent": self.match.match_percent,
                "blockers": self.match.blockers,
                "dimensions": self.match.dimensions,
            }
            if self.match
            else None,
        }