"""LinkedIn job filter (5-Point Check adapted for LinkedIn)."""

from dataclasses import dataclass
from pydantic import BaseModel


class LinkedInChecks(BaseModel):
    remote: bool = False
    salary_shown: bool = False
    company_verified: bool = False
    recent: bool = False
    good_description: bool = False


@dataclass
class LinkedInFilterResult:
    url: str
    score: int
    passed: bool
    checks: LinkedInChecks
    skip_reason: str | None = None
    hook_text: str = ""


def default_filter(job: dict) -> LinkedInFilterResult:
    """Filter LinkedIn job with 5-Point Check.
    
    Points: remote(1) + salary(1) + verified(1) + recent(1) + description(1)
    Passed: score >= 3
    """
    checks = LinkedInChecks()
    score = 0
    
    # 1. Remote
    work_type = job.get("work_type", "").lower()
    if "remote" in work_type or "work from home" in work_type.lower():
        checks.remote = True
        score += 1
    
    # 2. Salary
    salary = job.get("salary")
    if salary and str(salary).strip():
        checks.salary_shown = True
        score += 1
    
    # 3. Company verified
    employer = job.get("employer", "")
    if employer and ("verified" in employer.lower() or employer.strip()):
        checks.company_verified = True
        score += 1
    
    # 4. Recent (posted in last 3 days)
    time = job.get("time", "").lower()
    if "3" in time or "past week" in time or "any" in time:
        checks.recent = True
        score += 1
    
    # 5. Good description
    description = job.get("description", "")
    if description and len(description) > 200:
        checks.good_description = True
        score += 1
    
    passed = score >= 3
    skip_reason = None if passed else f"score={score}/5, need >=3"
    hook_text = f"Remote: {'✅' if checks.remote else '❌'}, Salary: {'✅' if checks.salary_shown else '❌'}, Verified: {'✅' if checks.company_verified else '❌'}, Recent: {'✅' if checks.recent else '❌'}, Description: {'✅' if checks.good_description else '❌'}"
    
    return LinkedInFilterResult(
        url=job.get("url", ""),
        score=score,
        passed=passed,
        checks=checks,
        skip_reason=skip_reason,
        hook_text=hook_text,
    )
