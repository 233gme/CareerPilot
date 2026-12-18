# CareerPilot — Skills (процедурные знания)

> Инструкции «как»: команды, селекторы, типичные ошибки, обходные пути.

---

## 1. Запуск проекта

### ⚠️ ВАЖНО: Только Opera
Chrome/Chromium **запрещены** для этого проекта. Всё только через Opera.
Если Opera не запущена с CDP — сервер вернёт ошибку.

### Запуск Opera с CDP (автовосстановление)

Основной способ — `scripts/ensure_opera.py`: проверяет :9222; если порт мёртв,
ПЫТАЕТСЯ запустить Opera с `--remote-debugging-port=9222` БЕЗ завершения уже
работающих процессов. Ownership record создаётся только при доказанном владении
процессом; если запуск передаётся существующему single-instance процессу Opera,
владение не подтверждается и record не создаётся; сам факт живого CDP не
доказывает принадлежность процесса CareerPilot. Ждёт CDP до ~45 с; rc 0 —
браузер жив, rc 1 — всё ещё мёртв. Остановка экземпляра — только
`scripts/lifecycle.sh down opera` при доказанном ownership (иначе отказ, rc 1).
Вызывается из шага 1 cron-прогона и из `run_e2e.py fetch`: если CDP мёртв даже
после попытки запуска — прогон НЕ прерывается, а переходит в degraded-режим
(RemoteOK + We Work Remotely, без браузера) и шлёт Telegram-уведомление.

Ручной запуск (fallback):
```bash
# Запустить с CDP-портом (только если CDP не отвечает)
"/Applications/Opera.app/Contents/MacOS/Opera" \
  --remote-debugging-port=9222 \
  --user-data-dir="$HOME/Library/Application Support/com.operasoftware.Opera" \
  --no-first-run --no-default-browser-check
```

### Запуск unified MCP
```bash
# единый CareerPilot MCP (:8933, 19 инструментов)
scripts/careerpilot.sh start
```
Legacy-серверы `upwork-mcp` (:8931) и `linkedin-mcp` (:8932) удалены (T042);
их код — в `packages/adapter-upwork` / `packages/adapter-linkedin`.

### Команды запуска/остановки
- `scripts/careerpilot.sh {start|stop|status}` — ТОЛЬКО единый MCP (:8933);
  внешние зависимости не затрагивает;
- `scripts/lifecycle.sh {up|down|status} [component...]` — оркестратор
  lifecycle-компонентов (`opera`, `cron`; конфигурация `scripts/lifecycle.conf`);
  `scripts/lifecycle.sh down opera` останавливает браузер только при
  доказанном ownership record.
Ручной прогон (fetch → score → report, README §4) этими скриптами не затрагивается.

### Проверка работы
```bash
scripts/careerpilot.sh status   # единый MCP (:8933)
scripts/lifecycle.sh status     # opera CDP / cron
```

---

## 2. Поиск вакансий

### Upwork
```
URL: https://www.upwork.com/nx/find-work/best-matches?q=<search_query>&f_EA=1
Параметры:
  q=       — ключевые слова
  t=0      — hourly, t=1 — fixed
  contractor_tier=1|2|3 — entry|intermediate|expert
  f_EA=1   — easy apply
```

### LinkedIn
```
URL: https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?
Параметры:
  keywords=    — поиск
  location=    — локация
  distance=    — радиус (1-100 миль)
  f_TPR=       — время: r86400|604800|2592000
  f_JT=        — тип: full_time|part_time|contract
  f_E=         — уровень: entry|associate|mid_senior|director
  f_WT=        — формат: on_site|remote|hybrid
  f_EA=1       — только easy apply
  start=       — пагинация (каждая страница 10 результатов)
```

### RemoteOK (API, без браузера)
```python
# MCP tool: remote_ok_fetch(limit=50, tags=['backend'])
# API: https://remoteok.com/api
# Возвращает: title, company, url, salary, location, tags
# SSL context отключён (CERT_NONE) для локальной разработки
```

### We Work Remotely (RSS, без браузера)
```python
# MCP tool: weworkremotely_fetch(limit=50, category='programming')
# RSS: https://weworkremotely.com/remote-jobs.rss
# Возвращает: title, company, url, location, category
# Парсинг через xml.etree.ElementTree
```

---

## 3. Парсинг — селекторы и обходные пути

### Upwork — защита от SSRF
```python
# validate_url() блокирует:
# - приватные IP (127.0.0.1, 192.168.x.x, 10.x.x.x)
# - link-local (169.254.169.254 — AWS metadata)
# - localhost и localhost.localdomain
# - metadata.google.internal
# - не-http/https схемы

from upwork_mcp.tools.utils import validate_url
error = validate_url(url)
if error:
    return {"error": error["error"], "code": error["code"]}
```

### Upwork — Cloudflare детекция
```python
# check_cloudflare() проверяет:
# - заголовки страниц ("Just a moment...", "Attention Required!")
# - cf-browser-verification, cf-turnstile в контенте
# - "Checking your browser" сообщения

from upwork_mcp.tools.utils import check_cloudflare
cf_error = await check_cloudflare(page)
if cf_error:
    return cf_error  # {"error": "...", "code": "bot_challenge"}
```

### Upwork — JSON-LD extraction
```python
# extract_jsonld() ищет <script type="application/ld+json">
# Извлекает JobPosting structured data:
# - title, description, datePosted
# - employmentType, jobLocation, baseSalary

from upwork_mcp.tools.utils import extract_jsonld
jsonld = await extract_jsonld(page)
if jsonld:
    job["jsonld"] = jsonld
```

### Upwork — список вакансий
```python
# ВАЖНО: wait_until="domcontentloaded" вместо "networkidle"
# Upwork рендерит контент динамически

sections = await page.query_selector_all("section")
title_link = await section.query_selector("h3 a, h4 a")
title = await title_link.text_content()
href = await title_link.get_attribute("href")

# Обход Shadow DOM — если стандартные селекторы не работают:
shadow = await page.evaluate("""
  () => {
    const shadow = document.querySelector('.shadow-root-class');
    return shadow?.shadowRoot?.querySelectorAll('a');
  }
""")
```

### Upwork — детали вакансии
```python
# wait_until="networkidle" для полной загрузки
desc_el = await page.query_selector("[data-test='description']")
client_el = await page.query_selector("[data-test='client-info']")
# payment_verified: ищем текст "Payment verified" в client-section
```

### LinkedIn — список вакансий
```python
cards = soup.select("div.base-search-card__info")
# SDUI fallback (новое поколение LinkedIn):
cards = soup.select("li, div.card, div[class*='card']")

# Структура карточки:
title_el = card.find("h3")
company_el = card.find("h4")
loc_el = card.find("span", class_="location")
time_el = card.find("time")
```

### LinkedIn — детали вакансии
```python
desc = await browser.extract_text("[data-test-full-description]")
company = await browser.extract_text("a[data-control-name] > h2")
skills = await browser.extract_texts("[data-test-job-required-skills-tag]")
applicants = await browser.extract_text("li.description__job-criteria-item")
```

---

## 4. Фильтрация (пакет `filtering`, с 2026-12-10)

### Алгоритм (общий для всех источников)
```
job + source
  → Hard Filters: правила из Obsidian Config/Filters/<SOURCE>.md (runtime-парсинг)
      Failed → Skip · Unknown → Pending · всё Passed → ↓
  → Match: агент (Qwen) скорит кандидата по Config/MATCH_FILTER.md
      (веса/порог из того же файла; запись — filtering.cli score → scores.json)
      нет скора → Pending "awaiting agent score"
      blocker → Skip · Match ≤ 69% → Skip · иначе → Pass
```

### Правила
- **MD — единственный источник истины.** Пороги/гео/дни меняются в Obsidian-файлах и подхватываются без правок кода (кэш по mtime). В Python нет дублей значений.
- Missing-данные → **Unknown**, никогда Passed. Ошибка/отсутствие MD → Pending, не Pass.
- Pending — не положительный результат; в список прошедших не попадает.
- Старый 5-Point Check удалён; не восстанавливать.

### Использование
```python
from filtering import filter_job
decision = filter_job(job_dict, source="upwork")  # upwork|linkedin|remoteok|weworkremotely
decision.status  # pass / skip / pending
decision.to_dict()
```
- MCP: тулзы `upwork_filter_jobs` и `linkedin_filter_job` единого MCP
  (`packages/careerpilot-mcp`, :8933); параметр `filter_jobs=True` у
  `remote_ok_fetch`/`weworkremotely_fetch`.

### Обработка Pending (Hermes Agent)
1. Остался Pending из-за нехватки данных вакансии → догрузить детали (MCP `get_job_details` / `/jobs/details`) и пересчитать.
2. Остался Pending из-за Match unknown → выставить скор агентом: `uv run python -m filtering.cli score --url <url> --match <N> [--reason "..."]`, затем `filtering.cli retry` или фаза `report`.
3. Pass → дневной отчёт; Skip → отчёт/dead_urls; Pending остаётся в очереди.

### Журнал разрешений и восстановление (с 2026-12-16)
- `Config/resolved.json` — журнал завершённой обработки: `status` (pass/skip), `resolved_at`, `run_dir`, `source`, `stage`, `match_percent`, `reason`, `events[]`; последнее событие — актуальный статус; идентичное повторное разрешение нового события не создаёт.
- Правило «журнал до удаления»: все три точки разрешения (цикл кандидатов в `report`, разрешение Pending в `report`, `filtering.cli retry`) сначала пишут журнал, потом удаляют из Pending; при ошибке записи (OSError/ResolvedError) запись остаётся в очереди, кандидат не теряется.
- `filtering.cli retry` после успешного разрешения синхронизирует Seen (`dead_urls.json`).
- Recovery-sweep в начале `run_e2e.py report`: скан последних 50 каталогов `runs/*/candidates.json`; записи, отсутствующие в Pending и в журнале (включая архивы), восстанавливаются с причиной `recovered: awaiting agent score`; отсутствующие/повреждённые `candidates.json` пропускаются с диагностикой; при нечитаемом `resolved.json` sweep полностью отключается.
- Архивирование: ротация при >30 000 активных записей или `resolved_at` старше 80 дней → `Config/resolved_archive_YYYY-MM.json`; архивы участвуют в guard'ах `contains`/`get`; история не теряется; активный журнал остаётся ≤ 30 000.

### Тесты
`uv run pytest packages/filtering/tests -q` — 104 теста: парсинг MD (включая дефектные файлы), границ ($14.50, proposals 20/21, 3 дня, 69%/70%), Unknown-ветки, скоры и их валидация, pending-очередь (merge-add, overflow), журнал разрешений (атомарность, merge-on-save, anti-resurrection), архивирование, cli retry с Seen-sync.

---

## 5. Работа с LLM

### Проверка текстов (write-like-human)
Все тексты для людей проходят через скилл `write-like-human`:

| Текст | Когда | Скилл |
|-------|-------|-------|
| Cover letter | После генерации | `write-like-human` |
| Ответ на сообщение | Перед отправкой | `write-like-human` |
| Email | Перед отправкой | `write-like-human` |

Скилл убирает:
- AI-паттерны ("delve into", "tapestry", "landscape")
- Inflated language ("underscores", "showcases", "pivotal")
- Шаблонные фразы ("I hope this helps", "Let me know")
- Excessive em dashes
- Generic conclusions

### Текущая архитектура (Hermes Agent)
```python
# LLM недоступен из Python напрямую
# Qwen4 работает только внутри Hermes Agent

# Правильный способ — через Hermes Agent
# 1. Написать sys_prompt и user_prompt
# 2. Передать Hermes Agent
# 3. Получить ответ

# Порт модели: http://127.0.0.1:18434/v1
# Доступ только из Hermes Agent контекста, не из внешнего кода!
```

### Распределение задач
| Исполнитель | Задачи |
|--------|--------|
| **Hermes Agent (Qwen4-35B-A3B-UD-IQ4_XS)** | Match-скоринг кандидатов, анализ требований, cover letters, классификация сообщений, рассуждения |

Отдельного сервера моделей нет: вся LLM-работа выполняется агентом в контексте;
Python получает только детерминированную часть (правила, валидация скоров,
пороги из MATCH_FILTER.md).

---

## 6. Obsidian-база

### Структура (упрощена 2026-12-09)
```
~/Library/Mobile Documents/iCloud~md~obsidian/Documents/Agent/CareerPilot/
├── Profile/
│   ├── profile.md              ← единый профиль кандидата
│   └── cv/
│       └── candidate_cv.md     ← резюме кандидата
├── Jobs/
│   ├── YYYY-MM-DD.md           ← файл на дату, дозапись между прогонами (с 2026-12-15)
│   └── <YYYY-MM-DD>/drafts/HH-MM/  ← cover letter-черновики прогона
├── Config/
│   ├── settings.md             ← только общие настройки поиска
│   ├── Filters/                ← платформенные MD: все Hard Filters (канон)
│   ├── MATCH_FILTER.md         ← Match, пороги Pass/Skip, блокеры (канон)
│   ├── pending.json            ← очередь Pending (retry через filtering.cli)
│   ├── scores.json             ← агентские Match-скоры (filtering.cli score)
│   ├── dead_urls.json          ← дедупликация
│   └── _index.md               ← навигация
└── _archive/                   ← старые версии
```

### Wikilinks в заметках Jobs
```markdown
## Related
- [[../Profile/profile|Профиль]]   ← из Jobs/<date>.md — один уровень вверх
- [[../Config/settings|Настройки]]
```

### Отчёт cron-прогона (пакет `reporting`, формат с 2026-12-15)
- **Один файл на дату** `Jobs/YYYY-MM-DD.md`; прогоны **дозаписывают** в него: `created time` фиксируется один раз, `Vacancies: "N"` (сумма) обновляется, на каждый прогон добавляется свойство истории `"HH:MM": N` (время окончания прогона, сколько вакансий он добавил); дубли URL пропускаются. Первый прогон дня создаёт файл даже при нуле Pass (frontmatter-only, без блоков).
- Тело: блок `## <Площадка>` **только** с Pass-вакансиями (площадки без вакансий не создаются), блоки разделены `---`; строка вакансии `- HH:MM [Title](url) — Match NN%`; внутри блока сортировка по Match по убыванию. Счётчиков по площадкам в frontmatter нет.
- Skip/Pending в отчёт **не попадают** (dead_urls.json / pending.json).
- Канон формата — код `reporting/writer.py` + тесты; шаблон в vault (`Jobs/_templates/`) удалён по решению пользователя 2026-12-15.
- Тесты: `uv run pytest packages/reporting/tests -q` (14 тестов).

### Миграция (2026-12-09)
| Было | Стало |
|------|-------|
| `Candidate_Profile/` | `Profile/profile.md` |
| `CV/` | `Profile/cv/` |
| `Opportunities/` | `Jobs/` |
| `Knowledge Base/` | `Config/` |
| `templates/` | `Jobs/_templates/` (удалён 2026-12-15) |
| `logs/`, `rejected/`, `suitable/` | удалены (пустые) |

### Дедупликация (пакет `dedup`)
- Файл: `Config/dead_urls.json`, схема `{"last_search": iso, "urls": [...]}`.
- Работает автоматически: тулзы `upwork_search_jobs(dedup=True)` и
  `linkedin_search_jobs` единого MCP (:8933) фильтруют seen-URL и пишут новые в файл.
- Нормализация: query-параметры (`?trk=...`) и `#fragment` отбрасываются — URL с трекерами не плодят дубли.
- Ручная проверка/очистка:
  ```bash
  # сколько seen-URL
  jq '.urls | length' ~/Library/Mobile\ Documents/iCloud~md~obsidian/Documents/Agent/CareerPilot/Config/dead_urls.json
  # полная очистка (осторожно: все вакансии снова будут «новыми»)
  echo '{"last_search": null, "urls": []}' > ~/Library/Mobile\ Documents/iCloud~md~obsidian/Documents/Agent/CareerPilot/Config/dead_urls.json
  ```
- Путь переопределяется переменной `CAREERPILOT_CONFIG_DIR`. Лимит — 5000 URL (старшие вытесняются).
- Тесты: `uv run pytest packages/dedup/tests -q`.

---

## 7. Troubleshooting

### Ошибка: "Connection refused" на CDP
```bash
# Opera не запущена или порт другой
lsof -i TCP -nP | grep LISTEN | grep -i opera
# Попробовать другой порт из списка
CDP_PORTS = [9225, 9222, 64544, 9223, 9224, 9225]
```

### Ошибка: "Cloudflare challenge"
```python
# Решается только вручную — человек открывает Opera и решает челлендж
# Код:
if "moment" in title.lower():
    print("Cloudflare challenge. Решите вручную в браузере.")
    return False
```

### Ошибка: "ModuleNotFoundError"
```bash
# Workspace-менеджер: полная синхронизация из корня репозитория
uv sync
```
Legacy-каталоги `upwork-mcp`/`linkedin-mcp` удалены (T042); пакеты ставятся
из корня workspace.

### Ошибка: "Search не возвращает вакансии"
```python
# Причин может быть несколько:
# 1. Wait too short — увеличить asyncio.sleep(2) → asyncio.sleep(4)
# 2. wrong selector — проверить на странице через browser console
# 3. Cloudflare — проверить наличие "moment" в title
# 4. Неполный рендеринг — попробовать scroll + wait
```

---

## 8. Добавление нового источника

1. Создать пакет-адаптер `packages/newsite-adapter/src/newsite_adapter/` с `tools/jobs.py`
2. Зарегистрировать тулзы адаптера в едином MCP `packages/careerpilot-mcp`
3. Обновить `IDEA.md` — добавить источник в архитектуру
4. Обновить `SKILLS.md` — добавить селекторы и URL-паттерны
5. Добавить Hard Filters в `Config/Filters/<source>.md` (платформенный MD-файл — канон правил)

---

## 9. Cover letter workflow (с 2026-12-10)

Канон инструкций — файлы в Obsidian (редактирует пользователь, агент НЕ изменяет их содержимое):
- `Agent/CareerPilot/Config/prompts/sys_prompt.md` — роль, источники фактов, позиционирования, правила письма, обязательный write-like-human (§8), формат вывода.
- `Agent/CareerPilot/Config/prompts/user_prompt.md` — шаблон с плейсхолдерами `{{...}}`.

### Порядок работы (утверждён пользователем 2026-12-10)
1. Вакансия → Hard Filters + Match (пакет `filtering`).
2. Если результат **Pass** — прочитать `sys_prompt.md` и `user_prompt.md`.
3. Загрузить профиль кандидата (`Profile/profile.md`) и ОДНО релевантное MD-резюме (выбор по роли и языку вакансии — правила в sys_prompt §2).
4. Заполнить плейсхолдеры `user_prompt.md`: известные значения — из данных вакансии и решения фильтра (`decision.match.match_percent`, blockers, decision.status); агентские (`candidate_positioning`, `selected_resume`, `requirement_evidence`, `relevant_achievements`) — определить в ходе анализа. Заполненный шаблон — эффективный промпт. **Без Python-рендерера и шаблонного движка** (решение пользователя).
5. Сформировать письмо по правилам sys_prompt.
6. **Обязательно** прогнуть письмо через скилл `write-like-human` (канон для CareerPilot; скилл `humanizer` НЕ использовать — он для другого проекта).
7. Передать готовый черновик пользователю. **Отправку выполняет человек** — автоматическая отправка запрещена (sys_prompt, IDEA §6 принцип 6).

### Hook-политика (решение пользователя 2026-12-10)
- Отдельный механизм авто-поиска hook **не возвращается**; hook не обязателен для письма.
- Конкретные детали вакансии/компании/продукта использовать можно, только если они присутствуют в доступных материалах и подтверждены.
- Запрещено выдумывать персонализацию ради «индивидуальности».

### Для cron-прогонов (подключено 2026-12-14)
В промпте cron-задачи `90a786702564` шаг 6 явно описывает workflow: прочитать
`Config/prompts/sys_prompt.md` и `user_prompt.md`, загрузить профиль и одно CV,
заполнить плейсхолдеры, сформировать письмо для Pass-вакансий, прогони
write-like-human, сохранить черновики в `Jobs/<YYYY-MM-DD>/drafts/<HH-MM>/<n>_<slug>.md`
(HH-MM = время отчёта). Скилл `write-like-human` прикреплён к задаче явно
(`skills` в cronjob) — эвристика загрузки скиллов не гарантирована.
Автоскиллов для этого недостаточно (требование выше сохранено как правило).

## 10. Cloudflare-верификация и уведомления (правило 2026-12-12)

Единый алгоритм для ВСЕХ платформ (Upwork, LinkedIn, RemoteOK, WWR):

1. Детект challenge: `shared_browser.cloudflare.is_cloudflare()` (код `cloudflare`/`bot_challenge` в результате тула) или `is_cloudflare_html()` для urllib-фетчей (HTTP 403/503 + маркеры challenge в теле).
2. При детекте: уведомление в Telegram (`packages/notify`, env `CAREERPILOT_TG_BOT_TOKEN` / `CAREERPILOT_TG_CHAT_ID` — значения лежат в `~/.hermes/.env`; без конфига — warning в stderr, пайплайн не падает).
3. Ретрай дважды в пределах 5 минут (`CF_RETRY_WAITS_S = (90, 120)`).
4. Если challenge не снят — вернуть результат-challenge и идти дальше (источник помечается как непройденный, пайплайн не блокируется).

Реализация: `shared_browser.cloudflare.with_cloudflare_retry(factory, source)`; обёртки навешаны на все публичные тулы платформ (`*_impl` + wrapper). Не дублировать логику ретрая/уведомлений в платформенных модулах.

## 11. Плановый прогон (Блок 3, 2026-12-13)

- Hermes cronjob `90a786702564` «CareerPilot E2E run (90m)»: schedule `every 90m` (решение пользователя 2026-12-13: не 30 мин, а 1 ч 30 мин — согласуется с правилом свежести Upwork <2ч), workdir — репо, deliver local, catch_up true.
- Порядок внутри прогона: `scripts/ensure_opera.py` (пытается запустить Opera с CDP без завершения работающих процессов, если :9222 мёртв; ownership record создаётся только при доказанном владении — при передаче запуска существующему single-instance процессу владение не подтверждается; rc 1 → degraded-режим fetch: remoteok + weworkremotely + notify, прогон не прерывается) → запрос из `Config/settings.md` «Query-паттерны» (индекс = час суток mod длина списка) → `uv run python scripts/run_e2e.py fetch --limit 10 --query ...` → агент скорит кандидатов И записи очереди со «awaiting agent score» (`filtering.cli score`) → `uv run python scripts/run_e2e.py report --notify` (фаза сама разрешает pending-очередь по скорам: Pass попадают в отчёт, Skip — в dead_urls) → cover letter-черновики для Pass-вакансий (`Jobs/<date>/drafts/<HH-MM>/`, скилл write-like-human прикреплён к задаче).
- Фаза `report` перед разрешением выполняет Recovery-sweep (последние 50 прогонов `runs/*/candidates.json`) и пишет все разрешения в `Config/resolved.json` (журнал до удаления); после первого live-прогона с разрешениями в `Config/` появляются журнал и, при ротации, архивы `Config/resolved_archive_YYYY-MM.json`.
- Локальный сервер моделей не используется: скоринг выполняет сам агент (Qwen) в контексте прогона; прогревы/загрузки моделей не нужны.
- Фаза `report` сама пишет/дополняет файл дня `Jobs/YYYY-MM-DD.md` и сама отправляет сводку в Telegram (`--notify`; `reporting.build_run_summary`).
- При сбое любого шага агент отправляет `CareerPilot cron error: <причина>` через `notify`.
- **Отказоустойчивость источников** (решение 2026-12-15): каждый источник fetch получает одну попытку и один ретрай; при финальном сбое источник помечается `error=1` в сводке и пропускается — прогон продолжается со следующими источниками и не прерывается ни одним сервисом (Upwork → LinkedIn → RemoteOK → WWR независимо друг от друга).
- Управление: `cronjob_manage` list → pause/resume/run/remove (id не угадывать, сначала list).
- **iCloud dataless-риск**: vault-файлы могут быть dataless-стабами → `OSError: Resource deadlock avoided` при чтении. Шаг 0 прогона: `brctl download "<vault>/Config"`. Ручной прогон: тот же brctl перед стартом.
- **dedup и чтение**: `OSError` при чтении ≠ повреждение — файл НЕ переименовывается, `save()` отклоняется (история сохраняется); `JSONDecodeError` → `.bak` + свежее состояние. История dead_urls восстановлена union'ом cur+bak (134 URL, 2026-12-13).

## 12. Privacy-gate (SC-006 / FR-014, 2026-12-15)

- Ручной запуск: `scripts/check_privacy.sh` — скан Git-tracked-файлов (`git ls-files`, checker исключает себя по пути) на категории: имя/фамилия кандидата, email, телефон, хэндл Telegram-бота (общая форма `<…>_hermes_bot`), Telegram bot token. stdout: категория, количество, имена файлов — значения совпадений НЕ печатаются. Exit 0 — чисто, 1 — найдены совпадения.
- Опциональный pytest-gate: `CAREERPILOT_PRIVACY_GATE=1 uv run pytest scripts/test_privacy_scan.py -q` (без env-переменной тест пропускается, дефолтный suite не затрагивается). Покрывает: детект фейкового идентификатора, область = tracked-файлы, отсутствие self-match, чистоту реального дерева.
- Область checker'а — Git-tracked файлы (`git ls-files`); untracked-файлы,
  включая новые артефакты, автоматически не проверяются — для них требуется
  отдельная проверка (ручной grep по категориям или gate-тест).
- Чувствительные литералы в checker собираются на рантайме (полные идентификаторы в tracked-файле не хранятся); allowlist путей отсутствует, кроме самоисключения checker'а.
