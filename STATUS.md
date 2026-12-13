# CareerPilot — Статус системы (обновлено 2026-12-13)

> Upwork + LinkedIn + RemoteOK + WWR. Opera VPN для Upwork, LinkedIn напрямую.
>
> ## ⚙️ Конфигурация
>
> | Параметр | Значение |
> |----------|----------|
> | **Агент** | Hermes Agent (Qwen3.6-35B-A3B, порт 18434) |
> | **Вспомогательная модель** | Bonsai 27B (`prism-ml/bonsai-27b`) через LM Studio `:1234` |
> | **Железо** | Mac M4 Pro, 48 GB RAM |
> | **Браузер** | Opera, CDP `:9222` (Chrome/Chromium запрещены) |
> | **Рабочая папка** | `/Users/<me>/I/CareerPilot` |
> | **Git** | `main`, remote `github.com/233gme/CareerPilot`; IDEA.md в .gitignore |
> | **Конфиг/данные** | Obsidian vault `Agent/CareerPilot/` (Config/, Jobs/, Profile/) |

---

## ✅ Что работает

### 1. Сбор вакансий (4 источника, live)
- **Upwork** (`upwork-mcp` :8931): поиск через гостевые/залогиненные фиды; парсер отдаёт `client.{payment_verified, location, hire_history}`, `proposals_tier`, структурированный `budget` (hourly_range / fixed_amount, D6); детали — `domcontentloaded` + selector-wait + sleep (D7, ~6 с); client-поля из `data-test`-атрибутов (D5).
- **LinkedIn** (`linkedin-mcp` :8932): guest-API-разметка (`base-search-card`, slug-id в `base-card__full-link`), поля `country`/`posted_datetime` (D1); фасеты `f_WT`/`f_JT` игнорируются guest-API — work format берётся из деталей или остаётся Unknown.
- **RemoteOK** (JSON API) и **WWR** (RSS): локация из `<region>` (D4), даты RFC822 в `parse_relative_days`.
- **E2E-оркестратор**: `scripts/run_e2e.py --limit N --query Q` — 4 источника → dedup → hard filters → Match → отчёт; прогон 2026-12-13 (отчёт `Jobs/2026-12-13/16-40.md`).

### 2. Многоуровневая фильтрация (пакет `filtering`)
- **Hard Filters**: правила из Obsidian `Config/Filters/*.md` (UPWORK.md 7 критериев, LINKEDIN.md, REMOTE_OK.md, WE_WORK_REMOTELY.md); runtime-парсинг с кэшем по mtime; статусы Passed/Failed/Unknown.
- **Match**: веса/порог из `Config/MATCH_FILTER.md`; Bonsai через LM Studio; латентность 27–80 с/вызов; при недоступности → Pending.
- **Статусы**: Pass / Skip / Pending; очередь `Config/pending.json` (после retry-прогона 2026-12-13 — пуста), dead-URL в `Config/dead_urls.json` (377).
- Решения: MD — единственный источник истины; Unknown ≠ passed; absent work format → Unknown → Pending (2026-12-12).

### 3. CF-guard (единый алгоритм, все платформы)
- `shared_browser.cloudflare.with_cloudflare_retry(factory, source)`: детект Cloudflare/bot-challenge/soft-block → Telegram-уведомление → 2 ретрая (90 с + 120 с, суммарно < 5 мин) → идти дальше.
- Обёртки на всех тулах: upwork search/details/list_links, linkedin search/paginated/details, remoteok/wwr fetch.
- **Soft-block эвристика**: Upwork 0 карточек на живом поиске = маркер `soft_block` (решение 2026-12-13).
- RU-заголовки CF в `CLOUDFLARE_TITLES`.

### 4. Уведомления (пакет `notify`)
- `send_telegram(text)`; креды `CAREERPILOT_TG_BOT_TOKEN` / `CAREERPILOT_TG_CHAT_ID` в env, fallback — чтение `~/.hermes/.env`; никогда не raise.
- Канал проверен live 2026-12-13 (`sent: True`, сообщение доставлено @telegram_bot).

### 5. Отчёты (пакет `reporting`)
- `Jobs/YYYY-MM-DD/HH-MM.md` (время начала прогона), только Pass, группа `✅ Match (70–100%)`, сортировка по убыванию; CLI `python -m reporting.cli write`.

### 6. Bonsai 27B (пакет `lmstudio` + §6.4)
- Клиент: `chat()` / `chat_json()` (валидация finish_reason + model id + JSON из-под fence), `LMStudioUnavailable`.
- LM Studio выгружает модель по idle-TTL (~1 ч) — перед сериями запросов обязателен прогрев (вызов → wait ~3 мин).
- Live-тест 2026-12-13: прогрев 11 с → 3 запроса 27–51 с, JSON валиден; классификация сообщений клиента (`proposals.classify_client_messages`) — 4 категории верно + `reply_needed`; деградация в `unclassified` при недоступности/мусоре; 8 unit-тестов.
- Проверка памяти (M4 Pro 48 GB, одновременная работа моделей) — пройдена 2026-12-10.

### 7. Дедупликация (пакет `dedup`)
- `DedupStore`: нормализация URL, атомарная запись, лимит 5000; `Config/dead_urls.json`.

### 8. Тесты
- Suite: **133 passed**; 2 failed + 3 errors — env-зависимые (Opera CDP :9222 / LLM :18434), не регрессии.

### 9. Плановый прогон (Блок 3)
- Hermes cronjob `90a786702564` «CareerPilot E2E run (90m)»: интервал **90 мин** (решение пользователя 2026-12-13), workdir — репо, deliver local, catch_up.
- Внутри прогона: проверка Opera CDP → прогрев Bonsai (idle-TTL ~1ч ⇒ загрузка каждый прогон) → запрос из Query-паттернов settings.md (ротация по часу) → `scripts/run_e2e.py --limit 10 --notify`.
- Скрипт пишет отчёт и шлёт сводку в Telegram (`reporting.build_run_summary`); при сбое — уведомление «CareerPilot cron error». Runbook: SKILLS.md §11.

---

## ⚠️ Ограничения

1. **LLM Qwen3.6 недоступен из Python** — только внутри Hermes Agent (:18434); Python работает с Bonsai через LM Studio.
2. **Guest-API LinkedIn** игнорирует фасеты work format / employment type — данные берутся из деталей вакансии или Unknown → Pending.
3. **Upwork proposals count** — общего числа нет; виден tier (`10 to 15`) и этапы воронки.
4. **Soft-block Upwork** — транзиторные пустые листинги без CF-маркеров; обрабатываются guard'ом (уведомление + ретраи).
5. **Латентность Bonsai** — 27–80 с на вызов; для cron закладывать ~1 мин на Match/классификацию.

---

## ❌ Не сделано

### Блок 3 (закрыт 2026-12-13)
1. ~~**Cron 30 min**~~ — ✅ заменён на 90 мин: Hermes cronjob `90a786702564` + `run_e2e.py --notify`; верификация живым прогоном.

### По дизайну (не баги)
2. **Генерация cover letter** — Hermes Agent + Qwen3.6 по канону `Config/prompts/` (плейсхолдеры `{{...}}` заполняет агент); write-like-human обязателен; отправку выполняет человек.
3. **Анализ требований вакансии** — через Hermes Agent, не интегрирован в автоматический flow.
4. **Apple Reminders** — исключены (решение 2026-12-10); уведомления только Telegram.

### Гигиена
5. **Env-тесты** (`test_browser`, `test_filter_qwen`) падают без Opera/LLM — ожидаемо; помечены skip-условиями частично.
6. **MCP-серверы :8931/:8932** не запускаются как демоны — тулы вызываются напрямую из Python/cron; при необходимости запуска добавить в Блок 3.

---

## 📍 Текущая точка (2026-12-13)

**Прототип с подтверждённым E2E и плановым прогоном.** Все источники собираются, фильтрация и отчёты работают end-to-end; Bonsai верифицирован live; CF-guard и уведомления работают; cron 90 мин создан и проверен живым прогоном.

### Хроника ключевых событий
- 2026-12-09: переименование HR_Automatisation → CareerPilot; orphan-коммит `9e5fc2d`; пакет `dedup`.
- 2026-12-10: пакет `filtering` (MD hard filters + Match); Cover letter workflow (промпты в Obsidian); проверка памяти пройдена; Apple Reminders исключены.
- 2026-12-12: Блок 1 — D7 (details), D5 (client-поля), D6 (structured budget), D2a (ISO dates), D1 (guest-API парсер), D2b (absent format → Unknown), D4 (WWR region); CF-guard + `notify` (единый алгоритм, решение пользователя).
- 2026-12-13: soft-block эвристика; fallback кредов notify; E2E-прогон (`run_e2e.py`, отчёт 16-40); retry-очередь очищена; Match-верификация на живых WWR; §6.4 (`classify_client_messages`); живой тест Bonsai по схеме прогрева; Telegram-канал подтверждён; **Блок 3**: cron 90 мин (`90a786702564`) + `--notify` в run_e2e + build_run_summary; верификационный прогон cron ok (отчёт 18-29, сводка отправлена); фиксы: dedup OSError≠corrupt (save отклоняется), pending-очередь пишется из run_e2e, dead_urls восстановлен (134 URL), шаг 0 materialize в cron-промпте.

### Следующие шаги
1. Верификация первого планового прогона cron (результат живого прогона).
2. По желанию: cover letter workflow внутри cron-прогона (инструкция читать промпты — SKILLS.md §9), фикстуры для env-тестов, демо-запуск MCP-серверов.

---

## 📁 Структура проекта (Monorepo)

```
CareerPilot/
├── pyproject.toml              ← workspace (общий .venv)
├── scripts/
│   └── run_e2e.py              ← E2E-оркестратор прогона
├── packages/
│   ├── shared-browser/         ← общий CDP-клиент (Opera) + cloudflare guard
│   ├── dedup/                  ← дедупликация URL (dead_urls.json)
│   ├── lmstudio/               ← клиент LM Studio API (Bonsai 27B)
│   ├── filtering/              ← многоуровневая фильтрация (MD hard filters + Match)
│   ├── reporting/              ← отчёты cron-прогонов (Jobs/YYYY-MM-DD/HH-MM.md)
│   ├── notify/                 ← Telegram-уведомления
│   ├── upwork-mcp/             ← upwork MCP-сервер (:8931)
│   └── linkedin-mcp/           ← linkedin MCP-сервер (:8932)
├── IDEA.md
├── STATUS.md
└── SKILLS.md
```