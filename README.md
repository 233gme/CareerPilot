# CareerPilot

Инструмент, который берёт на себя рутину поиска работы: собирает новые вакансии
с площадок, отсеивает их по критериям кандидата и оставляет только те, на
которые стоит отвечать. Профиль и правила кандидата лежат отдельно, вне
репозитория.

## Какую задачу решает

Поиск работы вручную — это ежедневный конвейер: проверить несколько площадок,
открыть вакансии по одной, сравнить их со своими критериями (ставка, локация,
формат, свежесть) и запомнить, куда уже откликнулся. В этой работе мало
решений и много внимания, а внимание заканчивается быстро: вакансии устаревают
за сутки, а проверка пяти площадок по очереди съедает час.

CareerPilot выполняет этот конвейер сам:

1. Собирает вакансии с четырёх источников: Upwork, LinkedIn, RemoteOK и We Work
   Remotely. Для площадок с защитой от ботов использует браузер, для остальных
   API и RSS.
2. Прогоняет их через два фильтра: жёсткие правила (пороги ставки, география,
   свежесть) из конфигурационных файлов и семантическую оценку соответствия
   профилю кандидата — её выставляет агент (Qwen) по правилам Match.
3. Запоминает просмотренные вакансии, чтобы одно и то же объявление не
   возвращалось в следующем прогоне.
4. Пишет отчёт с подошедшими вакансиями и отправляет сводку в Telegram.

Всё работает по расписанию. Если площадка блокирует сборщик или оценка
соответствия не завершена, прогон это фиксирует: вакансия получает статус
Pending, а человек получает уведомление вместо тишины.

Решения и пороги живут в конфигурационных файлах, а не в коде и не в голове:
поменять минимальную ставку или свежесть — правка одного файла, и следующий
прогон работает по новым правилам. Персональные данные (профиль, резюме,
контакты) в репозиторий не попадают ни в каком виде.

## Источники вакансий

| Источник | Метод | Особенности |
|---|---|---|
| Upwork | Opera CDP (залогиненная сессия, через VPN) | client-поля, budget, proposals-tier; Fresh <2ч |
| LinkedIn | Opera CDP (гостевой API, напрямую) | guest-разметка; work format из деталей |
| RemoteOK | JSON API | локация из фида |
| We Work Remotely | RSS | локация из `<region>` |

## Пайплайн

```
fetch (4 источника)
  → CF-guard (Cloudflare/bot-challenge/soft-block: уведомление + 2 ретрая ≤5 мин)
  → dedup (dead_urls.json)
  → Hard Filters (правила из Obsidian Config/Filters/*.md, runtime-парсинг)
  → Match: агент (Qwen) скорит кандидатов по Config/MATCH_FILTER.md
    (веса/порог из того же файла; запись — filtering.cli score)
  → статусы Pass / Skip / Pending
  → отчёт Jobs/YYYY-MM-DD/HH-MM.md (только Pass, Match 70–100%)
  → сводка в Telegram (notify)
```

Правила фильтрации — единственный источник истины Obsidian-MD-файлы; в Python
дублей порогов нет. Unknown ≠ passed: недостающие данные → Pending, очередь
`Config/pending.json`, повтор — `python -m filtering.cli retry`.

## Структура (uv workspace)

```
CareerPilot/
├── pyproject.toml              ← workspace (общий .venv)
├── scripts/
│   └── run_e2e.py              ← E2E-оркестратор прогона
├── packages/
│   ├── shared-browser/         ← общий CDP-клиент (Opera) + cloudflare guard
│   ├── dedup/                  ← дедупликация URL (dead_urls.json)
│   ├── filtering/              ← многоуровневая фильтрация (MD hard filters + agent-scored Match)
│   ├── reporting/              ← отчёты cron-прогонов (Jobs/YYYY-MM-DD/HH-MM.md)
│   ├── notify/                 ← Telegram-уведомления
│   ├── upwork-mcp/             ← upwork MCP-сервер (:8931)
│   └── linkedin-mcp/           ← linkedin MCP-сервер (:8932)
├── IDEA.md                     ← план, архитектура и статус системы (вне git)
├── SKILLS.md
└── README.md
```

Документация: `IDEA.md` §9 — текущее состояние системы; `SKILLS.md` — runbook (CF-guard,
cron, dataless-риски); `IDEA.md` — план и архитектура (вне git).

## Пошаговый запуск

### 0. Требования

- macOS, [uv](https://docs.astral.sh/uv/) (workspace-менеджер Python).
- Opera (браузер проекта; Chrome не используется) с профилем, залогиненным на Upwork.
- Hermes Agent с моделью Qwen3.6-35B-A3B: оценка соответствия (Match)
  выставляется агентом, отдельный локальный сервер моделей не нужен.
- Obsidian-хранилище с папкой `Agent/CareerPilot/Config/`: `Filters/*.md`,
  `MATCH_FILTER.md`, `settings.md`, `prompts/`. Путь переопределяется переменной
  `CAREERPILOT_CONFIG_DIR`.
- Telegram-креды (опционально, для уведомлений): `CAREERPILOT_TG_BOT_TOKEN`,
  `CAREERPILOT_TG_CHAT_ID` в окружении или в `~/.hermes/.env`.

### 1. Клонировать и синхронизировать зависимости

```bash
git clone https://github.com/233gme/CareerPilot.git
cd CareerPilot
uv sync
```

### 2. Запустить Opera с CDP-портом 9222

```bash
pkill -f "Opera.app/Contents/MacOS/Opera" 2>/dev/null; sleep 1
"/Applications/Opera.app/Contents/MacOS/Opera" \
  --remote-debugging-port=9222 \
  --user-data-dir="$HOME/Library/Application Support/com.operasoftware.Opera" \
  --no-first-run --no-default-browser-check &
curl -s http://127.0.0.1:9222/json/version   # проверка: JSON-ответ = ок
```

Upwork открывается через Opera VPN, LinkedIn — напрямую (split tunneling в
настройках VPN Opera). Сессия Upwork должна быть залогинена вручную.

### 3. Ручной прогон (две фазы)

```bash
# фаза 1: fetch → dedup → hard filters; печатает кандидатов для скоринга
uv run python scripts/run_e2e.py fetch --limit 5 --query "backend"

# фаза 2: агент скорит каждого кандидата по Config/MATCH_FILTER.md
uv run python -m filtering.cli score --url <url> --match <N> [--reason "..."]

# фаза 3: отчёт по скорам (+ сводка в Telegram)
uv run python scripts/run_e2e.py report --notify
```

Результат: отчёт `Jobs/YYYY-MM-DD/HH-MM.md` в vault (только Pass), skip-URL в
`dead_urls.json`, pending — в `pending.json`, скоры — `Config/scores.json`.

### 4. Тесты

```bash
uv run pytest
```

Падения env-тестов (`test_browser`, `test_filter_qwen`) ожидаемы без Opera/LLM.

### 5. Плановые прогоны (cron)

Прогоны ставятся как Hermes cronjob (пример расписания — каждые 90 минут):
проверка CDP → ротация запроса из Query-паттернов `settings.md` →
`run_e2e.py fetch` → скоринг кандидатов агентом → `run_e2e.py report --notify` →
cover letter-черновики для Pass-вакансий (`Jobs/<date>/drafts/<HH-MM>/`,
write-like-human; отправка только человеком).
Runbook: `SKILLS.md` §11. Управление: `cronjob_manage` (list → pause/resume/run).