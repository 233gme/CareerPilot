"""Multi-level job filtering for CareerPilot.

Pipeline: source MD rules (runtime parsing) → hard filters → unified Match
judged by the Hermes Agent (Qwen) against MATCH_FILTER.md and recorded via
`filtering.cli score`. Statuses: Pass / Skip / Pending. Pending is never a
positive result; no local model server is involved.
"""

from .engine import filter_job
from .match import MatchRules, MatchRulesError, parse_match_rules
from .models import CheckResult, CheckStatus, DecisionStatus, FilterDecision, MatchResult
from .parser.base import RulesError
from .pending import PendingStore
from .registry import UnknownSourceError
from .resolved import ResolvedError, ResolvedStore
from .scores import ScoreError, ScoreStore

__all__ = [
    "filter_job",
    "CheckResult",
    "CheckStatus",
    "DecisionStatus",
    "FilterDecision",
    "MatchResult",
    "MatchRules",
    "MatchRulesError",
    "parse_match_rules",
    "RulesError",
    "PendingStore",
    "ResolvedError",
    "ResolvedStore",
    "ScoreError",
    "ScoreStore",
    "UnknownSourceError",
]