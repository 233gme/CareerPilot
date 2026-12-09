# CareerPilot — Статус системы (обновлено 2026-12-09)

> Upwork + LinkedIn. Opera VPN для Upwork, LinkedIn напрямую.
>
> ## ⚙️ Конфигурация
>
> | Параметр | Значение |
> |----------|----------|
> | **Агент** | Hermes Agent |
> | **Модель** | Qwen3.6-35B-A3B |
> | **Запуск модели** | Внутри Hermes Agent (llamacpp) |
> | **Железо** | Mac M4 Pro, 48 GB RAM |
> | **Работа** | Локально |
> | **Порт модели** | `http://127.0.0.1:18434/v1` (управляется Hermes) |
> | **Рабочая папка** | `/Users/vadim/I/CareerPilot` |

---

## ✅ Что работает

### 1. upwork-mcp (MCP-сервер)
**Путь:** `packages/upwork-mcp/`
**Сервер:** HTTP на порту 8931
**Метод:** shared-browser (CDP :9222, Opera)

**API-эндпоинты:**
- `search_jobs` — поиск вакансий
- `get_job` — детальная информация по URL
- `list_job_links` — быстрый режим: только ссылки на вакансии
- `profile.get` — чтение профиля
- `proposals.create` — черновик отклика
- `proposals.get` — список откликов
- `contracts` — чтение контрактов
- `messages` — чтение сообщений

**Защита (из career-ops):**
- SSRF validation — блокировка приватных IP
- Cloudflare detection — проверка challenge страниц
- JSON-LD extraction — structured data из страниц

**Аутентификация:** Opera сессия, залогинен вручную (CDP :9222). Upwork через VPN.

### 2. linkedin-mcp (MCP-сервер)
**Путь:** `packages/linkedin-mcp/`
**Сервер:** HTTP на порту 8932
**Метод:** shared-browser (CDP :9222, Opera)

**API-эндпоинты:**
- `search_jobs` — поиск вакансий (с поддержкой easy_apply, work_type, time_posted)
- `search_jobs_paginated` — поиск с пагинацией
- `get_job_details` — парсинг страницы деталей
- `filter_jobs` — 5-Point Check

**Парсер:** `_parse_html` с fallback на SDUI (LinkedIn's новый UI)
**CDP:** порт 9222 (Opera)

### 3. shared-browser (общий клиент)
**Путь:** `packages/shared-browser/`
**Назначение:** единый CDP-клиент для Opera, используется всеми MCP-серверами

### 4. Opera Browser (CDP :9222)
**Split tunneling:**
- Opera VPN включён для всех сайтов по умолчанию
- **Upwork** → через VPN (для Беларуси)
- **LinkedIn** → напрямую (`https://www.linkedin.com` в bypass)
- Один профиль — сессия для обоих сайтов

### 5. LLM: Qwen3.6-35B-A3B
**Провайдер:** llamacpp (внутри Hermes Agent)
**Endpoint:** `http://127.0.0.1:18434/v1`

### 6. Фильтр вакансий (5-Point Check)
**Путь:** `packages/upwork-mcp/src/upwork_mcp/tools/filter.py`
**Формула:** score = payment(1) + hire(1) + hourly_min(1) + fresh(1) + proposals(1)
**Passed:** score >= 3
**Geo-блок:** IN / PK / SY → instant skip
**Bonus:** hook-детекция (MVP, build-from-scratch, urgent)
**Тесты:** 7 mock-вакансий, все прошли ✅

### 7. Сбор вакансий (live)
- **LinkedIn:** 20 вакансий React/remote, 7 Suitable (85-90% match)
- **Upwork:** 3 вакансии, 2 Suitable (88-90% match)
- Данные: title, company, location, posted, salary, URL, match%
- Сохранено в `Jobs/2026-12-08.md` (Obsidian)

### 8. Дедупликация (пакет `dedup`)
**Путь:** `packages/dedup/`
- `DedupStore` — загрузка/фильтрация/запись seen-URL в `Config/dead_urls.json` (Obsidian)
- Нормализация URL: отбрасываются query-параметры (?trk=...) и фрагменты — один job = один URL
- Атомарная запись (tmp + os.replace), лимит 5000 URL (старшие вытесняются)
- Интеграция: `upwork_search_jobs` (параметр `dedup`, по умолчанию true), LinkedIn `/jobs/search` и `/jobs/search-direct` (поле `dedup` в запросе)
- Путь настраивается через `CAREERPILOT_CONFIG_DIR`
- Тесты: 5 unit-тестов ✅

### 9. LM Studio клиент (пакет `lmstudio`)
**Путь:** `packages/lmstudio/`
- `LMStudioClient` (httpx) → LM Studio API `:1234`, модель `prism-ml/bonsai-27b` (Bonsai 27B)
- `chat()` / `chat_json()` / `is_available()`; `extract_json()` — парсинг JSON из-под code fence
- Обвязка: `max_tokens ≥ 2000` (reasoning-модель), проверка `finish_reason`, сверка model id (LM Studio молча подменяет модель), `LMStudioUnavailable` при недоступном сервере
- Проверено на живом Bonsai 2026-12-09: классификация → валидный JSON, ~51 с на вызов
- Тесты: 13 unit-тестов (MockTransport) ✅
- Схема интеграции: IDEA.md §6 (новая схема, отличается от старой: Python → Bonsai через LM Studio, cover letter — Hermes+Qwen3.6)

---

## ⚠️ Ограничения

1. **Upwork Shadow DOM** — ссылки на вакансии недоступны через стандартные селекторы
2. **Upwork proposals count** — общее число скрыто (tooltip), видны только этапы воронки
3. **LLM недоступен напрямую** — Qwen только через Hermes Agent

---

## ❌ Не сделано

### Критические
1. **Файлы промптов** — sys_prompt и user_prompt закодированы в коде (proposals.py), нет отдельных файлов
2. **Калибровка фильтров** — пороги 5-Point Check могут требовать adjustment под реальные данные
3. **End-to-end тест** — полный цикл: поиск → фильтр → черновик → лог — не протестирован

### Архитектурные
4. **Циклический запуск** — нет cron 30 min, только ручные прогоны
5. **Telegram-бот** — бот подключён (глобальный Hermes gateway, `@no_stig_hermes_bot`), но отправка уведомлений не настроена (см. «Telegram-бот» в Current Point)
6. **Apple Reminders** — не начат

### Ограничения платформ
7. **Upwork Shadow DOM** — ссылки на вакансии недоступны через стандартные селекторы; нужно парсить через CDP ShadowRoot
8. **Upwork proposals count** — общее число proposals скрыто (tooltip), видны только этапы воронки (interviewing, invites sent, unanswered invites)

### LLM интеграция
9. **Фильтрация вакансий (filter.py)** — Python-фильтр без LLM (score-based), можно улучшить через LLM-анализ
10. **Генерация cover letter (proposals.py)** — Prompt закодирован, LLM недоступен из Python напрямую
11. **Анализ требований** — Работает через Hermes Agent, но не интегрирован в автоматический flow

### Проверка текстов
12. **write-like-human** — ОБЯЗАТЕЛЬНЫЙ шаг для cover letters, ответов, email
    - Убирает AI-паттерны, inflated language, шаблонные фразы
    - Интегрирован в workflow: генерация → проверка → отправка

### План перехода на LM Studio
13. **Bonsai 27B** (`prism-ml/bonsai-27b`) — загружена в LM Studio, клиент `lmstudio` готов ✅; интеграция в filter.py/proposals.py — впереди
14. **Qwen3.6-35B-A3B** — остаётся в Hermes Agent (рабочий режим), cover letters готовит Hermes, не Python
15. **Проверка памяти** — одновременная работа моделей на M4 Pro 48 GB — не тестировалась

### Дополнительные источники (из Career_Agent)
16. **RemoteOK** — ✅ API feed работает (https://remoteok.com/api)
17. **We Work Remotely** — ✅ RSS feed работает (https://weworkremotely.com/remote-jobs.rss)
18. ~~**Remote.com**~~ — ❌ исключён (HTTP 451)

---

## 📍 Текущая точка

**Проект на стадии прототипа.** Все ключевые компоненты работают, данные собираются и сохраняются.

### Аудит после переименования (2026-12-09)
- Переименование HR_Automatisation → CareerPilot: следы старого имени удалены из pyproject.toml (name → `careerpilot`) и заголовков IDEA.md / STATUS.md / SKILLS.md; uv.lock перегенерирован.
- Исправлен deprecated `tool.uv.dev-dependencies` → `[dependency-groups] dev` в linkedin-mcp и shared-browser.
- В корневой pyproject добавлена dev-группа (pytest, pytest-asyncio, bs4, lxml) — `uv sync && uv run pytest` работает из корня.
- Устаревший тест test_tools.py приведён в соответствие с моделью (limit default 10, поле job_type вместо budget_min).
- Тесты: 8 passed на момент аудита; после добавления пакета `dedup` — 13 passed (остальные падения — только окружение: Opera CDP :9222 и LLM :18434 не запущены).
- `packages/upwork-mcp/~` (910 MB, Chrome-профиль из-нераскрытого `~`) — удалён 2026-12-09; рабочий профиль `~/.upwork-mcp/chrome-profile` (214 MB) не затронут.
- Git: remote `https://github.com/233gme/CareerPilot.git`, ветка одна — `main`. История переписана в один orphan-коммит `9e5fc2d` «Initial commit: CareerPilot monorepo» (IDEA.md исключён из git и добавлен в .gitignore). Текущий HEAD — `88a5cdb` (пакет dedup).
- Obsidian: папка `Agent/HR_Agent` → `Agent/CareerPilot`; ссылки обновлены в IDEA.md, SKILLS.md, Career_Agent/STATUS.md, Profile/profile.md.

### Дедупликация (2026-12-09)
- Реализован пакет `packages/dedup` — `DedupStore`: фильтрация seen-URL и запись в `Config/dead_urls.json` (Obsidian).
- Нормализация URL (отбрасываются `?trk=...` и `#fragment`), атомарная запись, лимит 5000 URL, путь через `CAREERPILOT_CONFIG_DIR`.
- Интегрирован в `upwork_search_jobs` (параметр `dedup`, по умолчанию true) и LinkedIn `/jobs/search` + `/jobs/search-direct` (поле `dedup` в `SearchRequest`).
- Попутно: fastapi/uvicorn объявлены в зависимостях linkedin-mcp (ранее стояли вручную в venv).
- Тесты: 5 unit-тестов пакета + смоук-тест (повторный проход → 0 новых); итог прогона — 13 passed.
- Коммит `88a5cdb` запушен в `main`. Этап 9 плана IDEA.md закрыт.

### Telegram-бот (2026-12-09)
- Бот `@no_stig_hermes_bot` подключён как глобальный gateway Hermes (профиль `default`, polling mode); токен в `~/.hermes/.env` (`TELEGRAM_BOT_TOKEN`).
- Доступ только у владельца (`TELEGRAM_ALLOWED_USERS=1152371368`).
- Аватар бота заменён через Bot API `setMyProfilePhoto` (проверено: `ok: true`).
- Старый бот `@ne_stig_hermes_bot` (с опечаткой в имени) удалён.
- **Отправка уведомлений НЕ настроена:** `TELEGRAM_HOME_CHANNEL` / `TELEGRAM_CRON_THREAD_ID` закомментированы в `.env`, cron-задач на рассылку вакансий нет.
- Режим топиков (`/topic`) не включён: у бота `has_topics_enabled: False` — требуется включить Threads Settings в BotFather.
- Рабочая папка gateway-сессий: `terminal.cwd = /Users/vadim/I` (все проекты видны агенту).

### Связанные проекты
- **Career_Agent** — отдельный проект для career-ops интеграции
  - Путь: `/Users/vadim/Library/Mobile Documents/iCloud~md~obsidian/Documents/Agent/Career_Agent`
  - Статус: Рабочий прототип, полный цикл оценки вакансий работает

### Следующие шаги по приоритету:
1. Вынести промпты в файлы
2. Cron 30 min
3. End-to-end тест
4. Telegram-бот: настроить отправку уведомлений (home channel / cron thread / топики)
5. Apple Reminders

## 📁 Структура проекта (Monorepo)

```
CareerPilot/
├── pyproject.toml              ← workspace (общий .venv)
├── uv.lock                     ← единый lock файл
├── .venv/                      ← один venv для всех пакетов
├── packages/
│   ├── shared-browser/         ← общий CDP-клиент (Opera)
│   │   └── src/shared_browser/
│   ├── dedup/                  ← дедупликация URL (dead_urls.json)
│   │   └── src/dedup/
│   ├── lmstudio/               ← клиент LM Studio API (Bonsai 27B)
│   │   └── src/lmstudio/
│   ├── upwork-mcp/             ← upwork MCP-сервер (:8931)
│   │   └── src/upwork_mcp/
│   │       ├── server.py
│   │       ├── tools/
│   │       └── browser/
│   └── linkedin-mcp/           ← linkedin MCP-сервер (:8932)
│       └── src/linkedin_mcp/
│           ├── server.py
│           ├── tools/
│           └── browser/
├── IDEA.md
├── STATUS.md
└── SKILLS.md
```

