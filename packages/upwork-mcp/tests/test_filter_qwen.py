"""
Тесты фильтра вакансий: mock → Qwen3.6 → проверка JSON.

Запуск:
  source .venv/bin/activate
  python packages/upwork-mcp/tests/test_filter_qwen.py
"""

import json
import sys
import os
import urllib.request

# Mock-вакансии: 7 тестовых случаев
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

# Ожидаемые результаты
EXPECTED = [
    {"score": 5, "passed": True},   # 1: все пройдены
    {"score": 3, "passed": True},   # 2: payment+hire+proposals=3
    {"score": 3, "passed": True},   # 3: payment+hire+hourly=3
    {"score": 0, "passed": False},  # 4: geo=IN
    {"score": 4, "passed": True},   # 5: payment+hire+hourly+proposals=4
    {"score": 0, "passed": False},  # 6: geo=PK
    {"score": 5, "passed": True},   # 7: все + hook
]


def send_to_qwen(prompt: str) -> str:
    """Отправить запрос к Qwen3.6 (LM Studio) и получить ответ."""
    url = "http://127.0.0.1:18434/v1/chat/completions"
    data = json.dumps({
        "model": "qwen3.6-35b",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0
    }).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        result = json.loads(resp.read())
        return result["choices"][0]["message"]["content"]


def parse_json_response(text: str) -> list:
    """Извлечь JSON из ответа Qwen."""
    if "```" in text:
        start = text.find("```json")
        if start == -1:
            start = text.find("```")
        end = text.rfind("```")
        if start != -1 and end != -1:
            text = text[start + 7:end].strip()
    return json.loads(text)


def build_filter_prompt(jobs: list) -> str:
    """Собрать промпт для Qwen-фильтра."""
    return f"""Ты — фильтр вакансий Upwork. Проанализируй каждую вакансию по 5-Point Check и верни ТОЛЬКО JSON-массив без текста вокруг него.

Чек-лист (каждый пункт = +1 балл):
1. payment_verified: клиент верифицирован по оплате
2. hire_history: у клиента есть история найма (hire_history = true)
3. hourly_min_ok: если Hourly — min ставка >= $24.50; если Fixed — игнорировать
4. posted_fresh: опубликовано менее 2 часов назад
5. proposals_ok: менее 20 откликов

Гео-фильтр: IN / PK / SY — всегда skip (score=0). US/UK с индийским именем — skip.

Правила:
- Если score >= 3: passed=true, skip_reason=null
- Если score < 3: passed=false, skip_reason="причина1, причина2"
- Для IN / PK / SY: score=0, passed=false, skip_reason="geo=XX"
- checks должен содержать все 5 полей для каждой вакансии

Формат:
[
  {{
    "url": "...",
    "score": 3,
    "passed": true,
    "checks": {{
      "payment_verified": true,
      "hire_history": true,
      "hourly_min_ok": true,
      "posted_fresh": false,
      "proposals_ok": true
    }},
    "skip_reason": null,
    "hook_text": null
  }}
]

Вакансии:
{json.dumps(jobs, indent=2, ensure_ascii=False)}"""


def test_filter():
    """Запустить полный тест."""
    print("=" * 60)
    print("TEST: Filter 5-Point Check (Qwen3.6)")
    print("=" * 60)
    print()
    
    prompt = build_filter_prompt(MOCK_JOBS)
    print(f"Prompt: {len(prompt)} chars")
    print()
    
    response = send_to_qwen(prompt)
    print(f"Response: {len(response)} chars")
    print()
    
    results = parse_json_response(response)
    print(f"Results: {len(results)} вакансий")
    print()
    
    all_ok = True
    for i, (result, expected) in enumerate(zip(results, EXPECTED)):
        url_short = result['url'].split('/')[-1]
        score_ok = result['score'] == expected['score']
        passed_ok = result['passed'] == expected['passed']
        
        status = "✅" if (score_ok and passed_ok) else "❌"
        if not (score_ok and passed_ok):
            all_ok = False
        
        print(f"{status} #{i+1} {url_short}: score={result['score']} (expected {expected['score']}), passed={result['passed']} (expected {expected['passed']})")
        
        if not score_ok:
            print(f"    ERROR: score mismatch")
        if not passed_ok:
            print(f"    ERROR: passed mismatch")
        
        # Показать checks для отладки
        if i < 3:  # Только первые 3, чтобы не забивать вывод
            print(f"    checks: {result.get('checks', {})}")
    
    print()
    if all_ok:
        print("✅ ALL TESTS PASSED")
    else:
        print("❌ SOME TESTS FAILED")
    
    return all_ok


if __name__ == "__main__":
    try:
        ok = test_filter()
        sys.exit(0 if ok else 1)
    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
