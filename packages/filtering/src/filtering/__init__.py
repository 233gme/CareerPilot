"""Multi-level job filtering for CareerPilot.

Pipeline: source MD rules (runtime parsing) → hard filters → unified Match
(Bonsai via LM Studio). Statuses: Pass / Skip / Pending. Pending is never a
positive result.
"""

from .engine import filter_job
from .models import CheckResult, CheckStatus, DecisionStatus, FilterDecision, MatchResult
from .parser.base import RulesError
from .pending import PendingStore
from .registry import UnknownSourceError

__all__ = [
    "filter_job",
    "CheckResult",
    "CheckStatus",
    "DecisionStatus",
    "FilterDecision",
    "MatchResult",
    "RulesError",
    "PendingStore",
    "UnknownSourceError",
]