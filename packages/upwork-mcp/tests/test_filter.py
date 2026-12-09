"""
Тесты фильтра вакансий: mock → Python filter → проверка.

Запуск:
  source .venv/bin/activate
  python packages/upwork-mcp/tests/test_filter.py
"""

import json
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from upwork_mcp.tools.filter import JobFilter, JobFilterResult


# Mock-вакансии: 7 тестовых случаев (JOB_SCHEMA format)
MOCK_JOBS = [
    {
        "title": "Senior React Developer for SaaS Platform",
        "url": "https://www.upwork.com/jobs/~000000000000000001",
        "description": "Ищем опытного React-разработчика для построения аналитической панели. Нужно чтобы кто-то уже строил MVP для edtech. Технологии: React, TypeScript, Next.js, D3.js.",
        "budget": "Hourly",
        "hourly_range": {"min": 30, "max": 60},
        "skills": ["React", "TypeScript", "Next.js", "D3.js"],
        "posted": "18 minutes ago",
        "proposals": 5,
        "client": {
            "payment_verified": True,
            "hire_history": True,
            "total_spent": "$150K+",
            "location": "US"
        }
    },
    {
        "title": "Frontend Developer for Startup",
        "url": "https://www.upwork.com/jobs/~000000000000000002",
        "description": "Нужен фронтенд-разработчик для создания лендинга. Простая задача для быстрого старта.",
        "budget": "Hourly",
        "hourly_range": {"min": 12, "max": 28},
        "skills": ["HTML", "CSS", "JavaScript"],
        "posted": "39 minutes ago",
        "proposals": 12,
        "client": {
            "payment_verified": True,
            "hire_history": True,
            "total_spent": "$5K+",
            "location": "UK"
        }
    },
    {
        "title": "Full-Stack Engineer for Media Platform",
        "url": "https://www.upwork.com/jobs/~000000000000000003",
        "description": "MVP build для медиа-платформы с ongoing code review. Ищем senior-разработчика с опытом в React, Node.js, PostgreSQL. Бюджет обсуждается.",
        "budget": "Hourly",
        "hourly_range": {"min": 40, "max": 80},
        "skills": ["React", "Node.js", "PostgreSQL", "TypeScript", "AWS"],
        "posted": "5 hours ago",
        "proposals": 35,
        "client": {
            "payment_verified": True,
            "hire_history": True,
            "total_spent": "$200K+",
            "location": "US"
        }
    },
    {
        "title": "Quick Landing Page Fix",
        "url": "https://www.upwork.com/jobs/~000000000000000004",
        "description": "Поправить баг на лендинге, срочная задача. CSS проблема.",
        "budget": "Fixed",
        "fixed_amount": 50,
        "skills": ["CSS", "HTML"],
        "posted": "2 minutes ago",
        "proposals": 3,
        "client": {
            "payment_verified": False,
            "hire_history": False,
            "total_spent": None,
            "location": "IN"
        }
    },
    {
        "title": "React Native App for Fitness",
        "url": "https://www.upwork.com/jobs/~000000000000000005",
        "description": "Строим фитнес-приложение. Нужен кто-то кто уже работал с HealthKit и Wearable API. Интересный проект с большими возможностями.",
        "budget": "Hourly",
        "hourly_range": {"min": 25, "max": 50},
        "skills": ["React Native", "TypeScript", "Swift", "HealthKit"],
        "posted": "45 minutes ago",
        "proposals": 8,
        "client": {
            "payment_verified": True,
            "hire_history": True,
            "total_spent": "$80K+",
            "location": "US"
        }
    },
    {
        "title": "Simple WordPress Site",
        "url": "https://www.upwork.com/jobs/~000000000000000006",
        "description": "Нужно создать простой сайт на WordPress. Без кодинга, только настройка темы и плагинов.",
        "budget": "Fixed",
        "fixed_amount": 200,
        "skills": ["WordPress", "CSS", "PHP"],
        "posted": "1 hour ago",
        "proposals": 45,
        "client": {
            "payment_verified": True,
            "hire_history": False,
            "total_spent": "$0",
            "location": "PK"
        }
    },
    {
        "title": "E-commerce Platform with AI Recommendations",
        "url": "https://www.upwork.com/jobs/~000000000000000007",
        "description": "Строим e-commerce платформу с AI-рекомендациями. Нужно: React, Next.js, Python, FastAPI, PostgreSQL. Долгосрочный проект с потенциалом роста. Ищем партнёра, а не исполнителя.",
        "budget": "Hourly",
        "hourly_range": {"min": 50, "max": 100},
        "skills": ["React", "Next.js", "Python", "FastAPI", "PostgreSQL", "Machine Learning"],
        "posted": "30 minutes ago",
        "proposals": 15,
        "client": {
            "payment_verified": True,
            "hire_history": True,
            "total_spent": "$500K+",
            "location": "US"
        }
    }
]

# Ожидаемые результаты (score 0-5, passed при score >= 3)
EXPECTED = [
    {"score": 5, "passed": True, "reason": "all 5 checks pass"},
    {"score": 4, "passed": True, "reason": "payment(1) + hire(1) + fresh(1) + proposals(1) = 4"},
    {"score": 3, "passed": True, "reason": "payment(1) + hire(1) + hourly(1) = 3"},
    {"score": 0, "passed": False, "reason": "geo=IN"},
    {"score": 5, "passed": True, "reason": "all 5 checks pass"},
    {"score": 0, "passed": False, "reason": "geo=PK"},
    {"score": 5, "passed": True, "reason": "all 5 checks pass"},
]


def test_python_filter():
    """Test the Python filter against mock data."""
    print("=" * 60)
    print("TEST: Filter 5-Point Check (Python)")
    print("=" * 60)
    print()
    
    all_ok = True
    for i, (job, expected) in enumerate(zip(MOCK_JOBS, EXPECTED)):
        result = JobFilter().filter(job)
        score_ok = result.score == expected['score']
        passed_ok = result.passed == expected['passed']
        
        status = "✅" if (score_ok and passed_ok) else "❌"
        if not (score_ok and passed_ok):
            all_ok = False
        
        print(f"{status} #{i+1} {result.url.split('/')[-1]}:")
        print(f"    score={result.score} (expected {expected['score']}), passed={result.passed} (expected {expected['passed']})")
        print(f"    checks: P={result.checks.payment_verified} H={result.checks.hire_history} Hm={result.checks.hourly_min_ok} F={result.checks.posted_fresh} P={result.checks.proposals_ok}")
        if result.skip_reason:
            print(f"    skip_reason: {result.skip_reason}")
        if result.hook_text:
            print(f"    hook: {result.hook_text}")
        print(f"    expected: {expected['reason']}")
        print()
    
    if all_ok:
        print("✅ ALL TESTS PASSED")
    else:
        print("❌ SOME TESTS FAILED")
    
    return all_ok


if __name__ == "__main__":
    try:
        ok = test_python_filter()
        sys.exit(0 if ok else 1)
    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
