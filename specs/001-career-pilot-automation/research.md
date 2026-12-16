# Phase 0 Research: CareerPilot Job-Search Automation

*Brownfield: все технические решения уже приняты и частично верифицированы (Baseline в spec.md). NEEDS CLARIFICATION в Technical Context отсутствуют — список решений консолидирован ниже.*

## D1. Доступ к сайтам: Opera через CDP :9222

- **Decision**: единственный браузер — Opera пользователя с `--remote-debugging-port=9222`; CDP-клиент patchright/playwright (`connect_over_cdp`); автоперезапуск браузера при мёртвом порту (`scripts/ensure_opera.py`).
- **Rationale**: пользовательский запрет Chrome/Chromium; TLS-файнгерпринт Opera проходит защиту источников; сессия/куки/VPN-правила живут в дефолтном профиле.
- **Alternatives considered**: Obscura/headless-сервер (отклонено: TLS fingerprint, 'Connection reset'); отдельный профиль автоматизации (отклонено: потеря логина и VPN-bypass).

## D2. LLM-суждение: Hermes Agent в контексте прогона

- **Decision**: Match-скоринг и классификация выполняет Hermes Agent (Qwen) в контексте cron-прогона; скоры записываются в `Config/scores.json` через `filtering.cli score`; Python валидирует и применяет пороги/блокеры из канона.
- **Rationale**: решение пользователя 2026-12-14 — убрать локальный сервер моделей; единственный LLM — агент.
- **Alternatives considered**: LM Studio/Bonsai 27B (:1234) — удалены из схемы, пакет удалён.

## D3. Формат отчёта: один файл на дату с дозаписью

- **Decision**: `Jobs/YYYY-MM-DD.md`; frontmatter date/created time/Vacancies + свойство истории `"HH:MM": N` на прогон; блоки площадок только с вакансиями; строки `- HH:MM [Title](url) — Match NN%`.
- **Rationale**: решения пользователя 2026-12-15 (формат, дозапись, история без updated time, без счётчиков по площадкам).
- **Alternatives considered**: папка на дату + файл на прогон (старый формат — заменён); шаблон в vault `_templates/` (удалён по решению пользователя).

## D4. Уведомления: Telegram через env-креды, never raise

- **Decision**: `notify.send_telegram`; креды `CAREERPILOT_TG_BOT_TOKEN`/`CAREERPILOT_TG_CHAT_ID` с fallback на `~/.hermes/.env`; при отсутствии канала прогон продолжается.
- **Rationale**: пользовательский канал подтверждён живой отправкой; требование «система не падает из-за уведомлений».
- **Alternatives considered**: email/other channels — не требовалось.

## D5. Отказоустойчивость: ретрай→skip, degraded-режим, автоперезапуск

- **Decision**: на источник — 1 ретрай, далее skip + `error=1` в сводке; при невосстановленном CDP — degraded-режим (RemoteOK + WWR) + notify; прогон не прерывается ни одним сервисом.
- **Rationale**: явное требование пользователя «система должна быть безотказной».
- **Alternatives considered**: abort-on-failure (отклонено пользователем); pause-cron при сбое (отклонено: прогон должен продолжаться в деградации).

## D6. Управление стеком: shell-скрипт поверх существующих компонентов

- **Decision**: `scripts/careerpilot.sh {start|stop|status}`: ensure_opera + MCP-серверы :8931/:8932 + `hermes cron resume/pause`.
- **Rationale**: решение пользователя 2026-12-15 (полный стек как в SKILLS; stop гасит всё, включая Opera и cron).
- **Alternatives considered**: launchd-демоны (отклонено: сложность, gateway Hermes уже управляет расписанием); Python-оркестратор (отклонено: shell достаточно).

## D7. Планировщик: Hermes cron, настраиваемый интервал

- **Decision**: job `90a786702564` every 90m (настраиваемо; 90 мин — факт текущей конфигурации), ротация запроса из `Config/settings.md` «Query-паттерны» (индекс = час mod длина списка).
- **Rationale**: FR-001 (настраиваемое расписание); gateway уже запущен и наблюдаем (`hermes cron list`).
- **Alternatives considered**: launchd/systemd timers (отклонено: дублирование планировщика).

## D8. Правила фильтрации: MD-канон пользователя, runtime-парсинг

- **Decision**: hard-фильтры парсятся из `Config/Filters/*.md` и `Config/MATCH_FILTER.md` при каждом прогоне (кэш по mtime); документы только на чтение (FR-015).
- **Rationale**: MD — единственный источник истины правил (решение пользователя); изменение правил без правки кода (SC-008).
- **Alternatives considered**: конфиг в коде (отклонено: потеря канона и контроля пользователя).