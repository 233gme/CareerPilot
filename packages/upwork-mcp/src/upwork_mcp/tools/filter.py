"""Job filter based on 5-Point Check criteria.

Each criterion is +1 point. Score 0-5.
passed = True if score >= 3.
"""

from pydantic import BaseModel, Field
import re


class FilterCheck(BaseModel):
    payment_verified: bool = False
    hire_history: bool = False
    hourly_min_ok: bool = False
    posted_fresh: bool = False
    proposals_ok: bool = False


class JobFilterResult(BaseModel):
    url: str
    score: int
    passed: bool
    checks: FilterCheck = Field(default_factory=FilterCheck)
    skip_reason: str | None = None
    hook_text: str | None = None


# Geo blacklist
GEO_BLOCKED = {"IN", "PK", "SY"}
HOURLY_MIN = 24.50
MAX_PROPOSALS = 20
MAX_POSTED_HOURS = 2
MIN_SCORE_TO_PASS = 3


class JobFilter:
    """Filters jobs based on 5-Point Check.

    Criteria (each = +1):
    1. payment_verified
    2. hire_history
    3. hourly_min_ok (min rate >= $24.50 or Fixed-price job)
    4. posted_fresh (< 2 hours)
    5. proposals_ok (< 20)

    Geo: IN / PK / SY → always skip (score=0)
    """

    def filter(self, job: dict) -> JobFilterResult:
        """Filter a single job.

        Args:
            job: dict matching JOB_SCHEMA.JobSummary format

        Returns:
            JobFilterResult with score, checks, and skip_reason
        """
        url = job.get("url", "unknown")
        client = job.get("client", {})
        location = client.get("location", "")
        posted = job.get("posted", "")
        proposals = job.get("proposals", 0)
        budget = job.get("budget", "")
        hourly_range = job.get("hourly_range")
        fixed_amount = job.get("fixed_amount")
        description = job.get("description", "")

        # Geo check (hard filter)
        if location in GEO_BLOCKED:
            return JobFilterResult(
                url=url,
                score=0,
                passed=False,
                skip_reason=f"geo={location}",
            )

        # 1. payment_verified (+1)
        payment = client.get("payment_verified", False)
        if payment:
            score = 1
        else:
            score = 0

        # 2. hire_history (+1)
        hire = client.get("hire_history", False)
        if hire is True or (isinstance(hire, int) and hire > 0):
            score += 1
        else:
            score += 0

        # 3. hourly_min_ok (+1)
        hourly_ok = False
        if budget == "Fixed":
            # Fixed-price jobs: budget check doesn't apply
            hourly_ok = True
        elif hourly_range:
            min_rate = hourly_range.get("min", 0)
            hourly_ok = min_rate >= HOURLY_MIN
        elif fixed_amount:
            # Fixed price — no hourly check needed
            hourly_ok = True
        score += 1 if hourly_ok else 0

        # 4. posted_fresh (+1)
        fresh = self._check_freshness(posted)
        score += 1 if fresh else 0

        # 5. proposals_ok (+1)
        props_ok = proposals < MAX_PROPOSALS
        score += 1 if props_ok else 0

        # Hook detection
        hook = self._find_hook(description)

        passed = score >= MIN_SCORE_TO_PASS
        skip_reason = None if passed else self._build_skip_reason(score)

        return JobFilterResult(
            url=url,
            score=score,
            passed=passed,
            checks=FilterCheck(
                payment_verified=payment,
                hire_history=hire is True or (isinstance(hire, int) and hire > 0),
                hourly_min_ok=hourly_ok,
                posted_fresh=fresh,
                proposals_ok=props_ok,
            ),
            skip_reason=skip_reason,
            hook_text=hook,
        )

    def _check_freshness(self, posted: str) -> bool:
        """Check if job was posted within 2 hours."""
        if not posted:
            return False
        match = re.search(r'(\d+)\s*(minute|hour|day)s?\s*ago', posted, re.IGNORECASE)
        if match:
            value = int(match.group(1))
            unit = match.group(2).lower()
            if unit == "minute":
                return value < (MAX_POSTED_HOURS * 60)
            elif unit == "hour":
                return value < MAX_POSTED_HOURS
            elif unit == "day":
                return False
        return False

    def _find_hook(self, description: str) -> str | None:
        """Find a catchy detail for the cover letter."""
        if not description:
            return None
        if re.search(r'(?:urgent|asap|immediately|quick)', description, re.IGNORECASE):
            return "Urgent need"
        if re.search(r'(?:long.?term|ongoing|permanent|repeat)', description, re.IGNORECASE):
            return "Long-term opportunity"
        if re.search(r'(?:MVP|first.?time|new.?project|from.?scratch|green.?field)', description, re.IGNORECASE):
            return "Building from scratch"
        if re.search(r'(?:partner|collaboration|team|grow.?with)', description, re.IGNORECASE):
            return "Looking for a partner"
        if re.search(r'(?:need|looking for|want|hire|seeking)', description, re.IGNORECASE):
            return "Specific need identified"
        return None

    def _build_skip_reason(self, score: int) -> str:
        """Build human-readable skip reason."""
        if score == 0:
            return "score too low"
        reasons = []
        # We'll just return a generic reason since the detailed checks
        # are available in the checks field
        return f"score={score}/5"


default_filter = JobFilter()
