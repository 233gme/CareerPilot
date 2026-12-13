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
> | **Рабочая папка** | `/Users/<me>/I/CareerPilot` |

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
- `filter_jobs` — многоуровневая фильтрация (пакет `filtering`: hard filters + Match)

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

### 6. Многоуровневая фильтрация (пакет `filtering`)
**Путь:** `packages/filtering/`
- **Hard Filters:** правила платформ — единственный источник истины MD-файлы Obsidian `Config/Filters/*.md`; runtime-парсинг (кэш по mtime), в Python нет дублей порогов. Статусы: Passed / Failed / Unknown (нет данных ≠ passed).
- **Match:** единый модуль для всех платформ; веса 40/30/15/10/5 и порог >69% парсятся из `Config/MATCH_FILTER.md`; Bonsai через LM Studio (:1234), Match% считает Python.
- **Статусы:** Pass / Skip / Pending. Pending — не положительный результат; очередь `Config/pending.json`, повтор `python -m filtering.cli retry` (+ догрузка данных через Hermes Agent).
- **Интеграция:** upwork-mcp тулза `upwork_filter_jobs` + параметр `filter_jobs` у remote-бордов; linkedin-mcp `/jobs/filter` (старый сломанный 5-Point заменён).
- **Миграция:** старые 5-Point фильтры (upwork `tools/filter.py` + тест, linkedin `tools/filter.py`) удалены; 0 зависимостей от них.
- Тесты: 52 unit/интеграционных ✅ (границы: $14.50, proposals 20/21, 3 дня, 69%/70%, blocker > Match); смоук на реальных MD из Obsidian ✅.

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

### 10. Отчёты cron-прогонов (пакет `reporting`)
**Путь:** `packages/reporting/`
- Структура (решение пользователя 2026-12-10): `Jobs/YYYY-MM-DD/HH-MM.md` — папка на дату, файл на каждый прогон (имя = время **начала** прогона, местное); коллизия → суффикс `-2`
- Содержимое: только **Pass**-вакансии, по источникам (LinkedIn 🔵 / Upwork 🟣 / RemoteOK 🌐 / WWR 📡), группа `✅ Match (70–100%)`, сортировка по Match% по убыванию
- Skip/Pending в отчёт не попадают (dead_urls.json / pending.json)
- API: `write_run_report(items, started_at)` + `ReportJob.from_decision()`; CLI `python -m reporting.cli write` для cron
- Старый дневной формат `Jobs/YYYY-MM-DD.md` (append-only) упразднён; `Jobs/2026-12-08.md` удалён; шаблон `_templates/daily.md` устарел (канон формата — в коде)
- Тесты: 11 unit-тестов ✅ + CLI-смоук ✅

---

## ⚠️ Ограничения

1. **Upwork Shadow DOM** — ссылки на вакансии недоступны через стандартные селекторы
2. **Upwork proposals count** — общее число скрыто (tooltip), видны только этапы воронки
3. **LLM недоступен напрямую** — Qwen только через Hermes Agent

---

## ❌ Не сделано

### Критические
1. **End-to-end тест** — полный цикл: поиск → фильтрация → черновик → лог — не протестирован

### Архитектурные
2. **Циклический запуск** — нет cron 30 min, только ручные прогоны
3. **Telegram-бот** — бот подключён (глобальный Hermes gateway, `@telegram_bot`), но отправка уведомлений не настроена (см. «Telegram-бот» в Current Point)
4. **Уведомления через Telegram-бот** (вместо Apple Reminders — решение пользователя 2026-12-10): настройки отправки результатов фильтрации/cron/Pending

### Ограничения платформ
5. **Upwork Shadow DOM** — ссылки на вакансии недоступны через стандартные селекторы; нужно парсить через CDP ShadowRoot
6. **Upwork proposals count** — общее число proposals скрыто (tooltip), видны только этапы воронки (interviewing, invites sent, unanswered invites)

### LLM интеграция
7. **Match через Bonsai** — реализован в пакете `filtering`; латентность 15–75 с на вакансию, при недоступности LM Studio → Pending ⚠️
8. **Генерация cover letter** — выполняет Hermes Agent + Qwen3.6 (в коде не закодирована); proposals.py получает готовый текст параметром и только отправляет
9. **Анализ требований** — Работает через Hermes Agent, но не интегрирован в автоматический flow

### Проверка текстов
10. **write-like-human** — ОБЯЗАТЕЛЬНЫЙ шаг для cover letters, ответов, email
    - Убирает AI-паттерны, inflated language, шаблонные фразы
    - Интегрирован в workflow: генерация → проверка → отправка

### План перехода на LM Studio
11. **Bonsai 27B** (`prism-ml/bonsai-27b`) — загружена в LM Studio; клиент `lmstudio` ✅; интеграция Match в `filtering` ✅; proposals.py — впереди
12. **Qwen3.6-35B-A3B** — остаётся в Hermes Agent (рабочий режим), cover letters готовит Hermes, не Python
13. ~~**Проверка памяти** — одновременная работа моделей на M4 Pro 48 GB~~ — ✅ **пройдена успешно, всё работает** (подтверждено пользователем, 2026-12-10)

### Дополнительные источники (из Career_Agent)
14. **RemoteOK** — ✅ API feed работает (https://remoteok.com/api)
15. **We Work Remotely** — ✅ RSS feed работает (https://weworkremotely.com/remote-jobs.rss)
16. ~~**Remote.com**~~ — ❌ исключён (HTTP 451)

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

### Многоуровневая фильтрация (2026-12-10)
- Реализован пакет `packages/filtering`: Hard Filters (runtime-парсинг MD-правил из Obsidian `Config/Filters/*.md`) + единый Match (веса/порог из `MATCH_FILTER.md`, Bonsai через LM Studio).
- Решения пользователя: MD — единственный источник истины (не settings.md); парсинг MD в рантайме без дублей в Python; старые 5-Point фильтры удалены; при недоступности Bonsai — Pending (не Skip).
- Upwork: 7 критериев UPWORK.md ($14.50/ч, geo IN/PK/SY/UA, proposals 0–20, duration ≥1 неделя, без свежести). WWR: канон WE_WORK_REMOTELY.md.
- Статусы Pass/Skip/Pending; очередь Pending — `Config/pending.json`, повтор через `python -m filtering.cli retry`.
- Миграция: `upwork-mcp/tools/filter.py`, `upwork-mcp/tests/test_filter.py`, `linkedin-mcp/tools/filter.py` удалены; linkedin `/jobs/filter` переведён на engine (попутно исправлен AttributeError `default_filter.filter`).
- Интеграция: тулза `upwork_filter_jobs`, параметр `filter_jobs` у `remote_ok_fetch`/`weworkremotely_fetch`, хелпер `filter_fetched_jobs` в remote_boards.
- Тесты: 52 passed (границы + Unknown + rules errors + Match-валидация); полный прогон репо — 77 passed; смоук на реальных MD из Obsidian ✅.

### Аудит готовности проекта (2026-12-10 14:00)

**Тесты (полный прогон: 94 теста, 89 passed, 5 env-зависимых падений):**

| Пакет | Тесты | Статус |
|---|---|---|
| filtering | 53 passed | ✅ готов (границы, Unknown, rules errors, Match-валидация; смоук на реальных MD) |
| lmstudio | 13 passed | ✅ готов (клиент + живой вызов Bonsai) |
| reporting | 11 passed | ✅ готов (структура отчётов, CLI-смоук) |
| dedup | 5 passed | ✅ готов (живой смоук) |
| upwork-mcp | 6 passed, 5 env-падения | ⚠️ код готов; live-путь не проверен после миграции (Opera down) |
| linkedin-mcp | 1 passed | ⚠️ код готов (/jobs/filter → engine); live-поиск не проверен после миграции |
| shared-browser | 0 тестов | ⚠️ пробел покрытия (клиент проверен только live-прогонами) |

**Окружение (на момент аудита):** Opera CDP :9222 — DOWN (Opera без debug-флага); Bonsai — not-loaded (LM Studio работает); MCP-серверы :8931/:8932 — не запущены; dead_urls.json пуст.

**Готовность к работе:**
- ✅ **Кодовая база готова к live-прогону** — все пакеты протестированы, канонические MD-правила на месте (Filters ×4, MATCH_FILTER, prompts ×2, settings обновлён).
- ⚠️ **E2E не выполнен** — блокер: Opera с CDP + загруженная Bonsai; план прогона зафиксирован в `Tests/2026-12-10/13-55.md`.
- ❌ **Беспилотный режим не готов** — cron 30 min не реализован; уведомления Telegram не настроены.
- ❌ **proposals.py + Bonsai (этап 4 §6)** — не реализован (вспомогательная обработка откликов).
- ⚠️ **Live-пути upwork/linkedin не верифицированы после удаления старых фильтров** — ожидается в E2E.

**Вывод:** проект готов к ручному E2E-прогону после подготовки окружения (Opera CDP + Bonsai); к автоматической работе по расписанию — нет (нужны cron + E2E-подтверждение).

### Cover letter workflow (2026-12-10)
- Канон инструкций — `Config/prompts/sys_prompt.md` + `user_prompt.md` (созданы пользователем; содержимое агентом не изменяется).
- Workflow подключён через проектный SKILLS.md §9 (решение пользователя): Pass → чтение промптов → профиль + одно resume → заполнение плейсхолдеров {{...}} агентом (без Python-рендерера) → письмо → обязательный write-like-human → черновик пользователю; отправку выполняет человек.
- Hook-политика: авто-поиск hook не возвращается, hook необязателен, персонализация только из подтверждённых материалов.
- Для будущих cron-задач: явная инструкция читать промпты в тексте задачи (автоскиллы не гарантированы).
- Структура зафиксирована (решение пользователя 2026-12-10): `settings.md` — только общие настройки поиска (Areas, Per page, Query-паттерны; устаревшие Skip-правила, Match% thresholds и дневная сводка удалены, итоговое содержимое согласовано с пользователем); Hard Filters — `Config/Filters/*.md`; Match/пороги/блокеры — `Config/MATCH_FILTER.md`.

### Telegram-бот (2026-12-09)
- Бот `@telegram_bot` подключён как глобальный gateway Hermes (профиль `default`, polling mode); токен в `~/.hermes/.env` (`TELEGRAM_BOT_TOKEN`).
- Доступ только у владельца (`TELEGRAM_ALLOWED_USERS=<REDACTED>`).
- Аватар бота заменён через Bot API `setMyProfilePhoto` (проверено: `ok: true`).
- Старый бот `@telegram_bot` (с опечаткой в имени) удалён.
- **Отправка уведомлений настроена частично (2026-12-09):** креды `CAREERPILOT_TG_BOT_TOKEN` / `CAREERPILOT_TG_CHAT_ID` добавлены в `~/.hermes/.env` (токен = `TELEGRAM_BOT_TOKEN`, chat_id = <REDACTED>); live-тест пакета `notify` — `sent: True`. Осталось: перезапуск gateway (запущенный процесс не видит новые env), cron-задачи на рассылку вакансий не созданы.
- Режим топиков (`/topic`) не включён: у бота `has_topics_enabled: False` — требуется включить Threads Settings в BotFather.
- Рабочая папка gateway-сессий: `terminal.cwd = /Users/<me>/I` (все проекты видны агенту).

### Связанные проекты
- **Career_Agent** — отдельный проект для career-ops интеграции
  - Путь: `/Users/<me>/Library/Mobile Documents/iCloud~md~obsidian/Documents/Agent/Career_Agent`
  - Статус: Рабочий прототип, полный цикл оценки вакансий работает

### Следующие шаги по приоритету:
1. Вынести промпты в файлы (предпосылка устарела: в коде промптов нет — уточнить scope, см. «Критические» п.1)
2. Cron 30 min
3. End-to-end тест
4. Telegram-бот: настроить отправку уведомлений (home channel / cron thread / топики) — вместо Apple Reminders (исключены, решение 2026-12-10)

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
│   ├── filtering/              ← многоуровневая фильтрация (MD hard filters + Match)
│   │   └── src/filtering/
│   ├── reporting/              ← отчёты cron-прогонов (Jobs/YYYY-MM-DD/HH-MM.md)
│   │   └── src/reporting/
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

