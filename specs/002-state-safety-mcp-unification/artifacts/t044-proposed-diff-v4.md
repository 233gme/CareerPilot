# T044 — PROPOSED DIFF v4: синхронизация документации после T042/T045

СТАТУС: **PROPOSED — НЕ ПРИМЕНЁН.** Версия v4: исправлены две оставшиеся
неточности аудита v3 (см. раздел 0). Версии v1–v3 не изменены. Документ содержит предложения по изменению
`README.md`, `IDEA.md`, `SKILLS.md`. Исходные документы не изменены. Применение —
только после явного одобрения пользователя; commit — по отдельной команде.

Основание: T042 (удаление legacy-пакетов `packages/upwork-mcp/`,
`packages/linkedin-mcp/`), T043 (privacy-gate), T045 (единый MCP :8933,
lifecycle-оркестратор, process ownership Opera). Факты проверены read-only по
коду: `packages/` (adapter-upwork, adapter-linkedin, careerpilot-mcp,
careerpilot-core, store-layer), `scripts/run_e2e.py` (импорты
`careerpilot_core.fetch/report`), `scripts/careerpilot.sh` (только unified MCP
:8933), `scripts/lifecycle.sh` + `lifecycle.conf` (компоненты opera, cron),
`scripts/proc_check.py`, `scripts/ensure_opera.py`, контракты
`specs/002-state-safety-mcp-unification/contracts/mcp-tools.md` (19 инструментов:
15 `upwork_*` + 4 `linkedin_*`).

## 0. Устранение замечаний аудита v1 (версия v2)

**Замечание 1 — описание запуска Opera (README §2, SKILLS §1).**
Убрано утверждение о гарантированном запуске собственного экземпляра. Новая
формулировка: скрипт ПЫТАЕТСЯ запустить Opera с CDP без завершения уже
работающих процессов; если запуск делегируется существующему single-instance
процессу, владение CDP не подтверждается и ownership record не создаётся;
живой CDP сам по себе не доказывает принадлежность процесса CareerPilot.
Применено в README §2 и SKILLS §1 (также SKILLS §11 и IDEA §6 — см. замечание 3).

**Замечание 2 — публичная точка входа остановки Opera.**
Во всех предложениях остановка описана публичной командой оркестратора
`scripts/lifecycle.sh down opera` (README §2, README §3, SKILLS §1);
внутренний компонент оркестратора не представляется как пользовательская
команда.

**Замечание 3 — IDEA §6, строка `scripts/ensure_opera.py`.**
Заменено «запуск/автоперезапуск Opera с CDP :9222» на точное описание
актуального поведения: проверка :9222; при мёртвом порте попытка запуска Opera
с CDP без завершения работающих процессов; ownership record только при
доказанном владении (при делегировании single-instance — нет).

**Замечание 4 — модель Hermes (read-only проверка ~/.hermes/config.yaml).**
Фактическая конфигурация: `model.default: "Qwen4-35B-A3B-UD-IQ4_XS"`,
`model.provider: "llamacpp"`, `model.base_url: http://127.0.0.1:18434/v1`,
`model.api_mode: chat_completions`; fallback-модели не настроены (активных
ключей fallback нет; строки `fallback` в config относятся к комментариям о
компаккции/transport, не к моделям); Qwen3.6 в config отсутствует. Вывод:
замена Qwen3.6 → Qwen4 в SKILLS §5 обоснована текущей конфигурацией, а не
прежним отчётом; фрагмент не оставлен без изменения, потому что
конфигурация однозначно установлена (один default, без fallback).

**Замечание 5 — формулировка privacy checker (SKILLS §12).**
Добавлено явное указание: область checker'а — Git-tracked файлы
(`git ls-files`); untracked-файлы, включая новые артефакты, автоматически не
проверяются; для них требуется отдельная проверка (ручной grep по категориям
или gate-тест). Иные возможности checker'а не приписываются.

**Изменения v3 (три группы замечаний аудита v2):**
1. README R3 / SKILLS S1, S10: убраны утверждения о гарантированном запуске
   собственного экземпляра; поведение описано точно: скрипт пытается запустить
   Opera с CDP; ownership record создаётся только при доказанном владении
   процессом; при передаче запуска существующему single-instance процессу
   владение не подтверждается (README §2, SKILLS §1, SKILLS §11, а также
   IDEA §3 — устранено внутреннее противоречие «автоперезапуск»).
2. Раздел 3 (обоснование): исправлено неточное описание `ensure_opera.py`;
   во всех пояснениях остановка описана командой `scripts/lifecycle.sh down
   opera`; внутренний компонент не используется как пользовательская команда.
3. IDEA §9 (Privacy): формулировка исправлена — checker автоматически
   проверяет Git-tracked файлы; untracked/new-файлы требуют отдельной
   проверки; утверждение о проверке всех новых файлов снято, указан
   ограниченный scope отдельной проверки (артефакт T044 v2).

**Изменения v4 (две оставшиеся неточности аудита v3):**
1. Перечень §1, строка S10: формулировка причины заменена с «запуск собственного
   экземпляра без глобального завершения» на точное описание: скрипт пытается
   запустить Opera с CDP без завершения работающих процессов; ownership record
   создаётся только при доказанном владении процессом; делегирование
   существующему single-instance процессу владение не подтверждает.
2. Предлагаемый diff SKILLS §1: контекстная фраза «если CDP мёртв даже после
   перезапуска» превращена в изменяемую строку с формулировкой «если CDP мёртв
   даже после попытки запуска» (устраняет намёк на обязательный перезапуск).

## 1. Обнаруженные устаревшие фрагменты

### README.md
| # | Фрагмент (строки до правки) | Причина устаревания |
|---|---|---|
| R1 | Дерево packages: `upwork-mcp/ (:8931)`, `linkedin-mcp/ (:8932)` (строки 61–62) | Пакеты удалены в T042; действуют adapter-upwork/adapter-linkedin/careerpilot-mcp/careerpilot-core/store-layer |
| R2 | Дерево scripts: только `run_e2e.py` (строка 54) | Действуют также `careerpilot.sh` (unified MCP) и `lifecycle.sh` (оркестратор компонентов) |
| R3 | §2: «quits Opera and relaunches it» + fallback `pkill -f "Opera.app/..."` (строки 90–100) | T045: `ensure_opera.py` не завершает работающие процессы; пытается запустить Opera с CDP; ownership record создаётся только при доказанном владении (при делегировании single-instance — нет); остановка — только `scripts/lifecycle.sh down opera` |
| R4 | §3: «careerpilot.sh controls the whole stack ... both MCP servers (:8931, :8932) and resumes the cron job ... quits Opera» (строки 112–116) | T045: `careerpilot.sh` управляет только unified MCP (:8933); opera/cron — через `lifecycle.sh` |

### IDEA.md
| # | Фрагмент | Причина |
|---|---|---|
| I1 | §3: fetch «`upwork_mcp.tools.jobs.search_jobs` ... `linkedin_mcp.tools.jobs.search_jobs` — импортируются напрямую как библиотеки» (строки 62–64) | T042/T045: fetch через `careerpilot_core.fetch` (адаптеры `adapter-upwork`, `adapter-linkedin`) |
| I2 | §3: «Опциональная HTTP-поверхность: `upwork-mcp :8931`, `linkedin-mcp :8932` (careerpilot.sh start/stop/status)» (строки 96–97) | Пакеты удалены; действует единый MCP :8933; lifecycle — `lifecycle.sh` |
| I3 | §5: «`upwork-mcp` / `linkedin-mcp`: in-repo пакеты; run_e2e импортирует их напрямую; HTTP-обёртки :8931/:8932» (строки 216–217) | Пакеты удалены (T042); действует unified MCP :8933 (19 тулзов) |
| I4 | §6: строки таблицы `packages/upwork-mcp`, `packages/linkedin-mcp`; `careerpilot.sh` — «(Opera + MCP + cron resume)» (строки 237–238, 244) | Пакеты удалены; `careerpilot.sh` — только unified MCP; появились lifecycle.sh, careerpilot-core, store-layer |
| I5 | §9: Git «branch main, HEAD 7fc5be7, working tree чист»; тесты «195 passed / 4 skipped»; cron «активен, следующий запуск 2026-12-16 15:17» (строки 297–309) | Фактическое состояние 2026-12-17: branch `dev`; working tree с незакоммиченными изменениями T042/T045; регрессия 341 passed / 10 skipped / 0 failed; cron `90a786702564` `[paused]` (внешнее состояние); unified MCP слушает :8933 |
| I6 | §12: дерево packages/scripts/specs без adapter-пакетов, careerpilot-mcp, lifecycle.sh, specs/002 (строки 354–365) | Пакеты удалены/добавлены; появился Spec Kit 002 |
| I7 | Шапка: «Актуализация: 2026-12-16 после коммита 7fc5be7» (строка 14) | Дата актуализации устарела после T042/T045 |
| I8 | §3: «гейт браузера: … (автоперезапуск Opera с CDP при мёртвом :9222)» (строки 72–74) | v3: противоречит фактическому поведению ensure_opera.py и строке §6 того же документа |
| I9 | §9: «Privacy: … checker rc 0 по отслеживаемому дереву и новым файлам» | v3: checker автоматически проверяет только tracked-файлы; утверждение о новых файлах не подтверждено |

### SKILLS.md
| # | Фрагмент | Причина |
|---|---|---|
| S1 | §1: «мягко закрывает Opera и перезапускает её» + fallback `pkill -f "Opera"` (строки 15–27) | T045: глобальное завершение Opera запрещено; попытка запуска Opera с CDP без завершения работающих процессов; ownership record только при доказанном владении; остановка — только `scripts/lifecycle.sh down opera` |
| S2 | §1: «Запуск MCP-серверов»: `python -m upwork_mcp.server --http --port 8931`, `uv run python packages/linkedin-mcp/src/server.py` (строки 36–46) | Пакеты удалены (T042); запуск единого MCP — `scripts/careerpilot.sh start` |
| S3 | §1: «Единая команда запуска/остановки ... start — Opera CDP + MCP-серверы :8931/:8932 + cron resume; stop — cron pause + MCP + полный выход из Opera» (строки 48–53) | T045: `careerpilot.sh` — только unified MCP; opera/cron — `lifecycle.sh` |
| S4 | §1: «Проверка работы»: `curl :8931`, `curl :8932` (строки 55–59) | Порты удалены; проверка — `careerpilot.sh status` / `lifecycle.sh status` |
| S5 | §4: «тулза `upwork_filter_jobs` (upwork-mcp), POST `/jobs/filter` (linkedin-mcp)» (строка 227) | Действуют тулзы единого MCP :8933 (`upwork_filter_jobs`, `linkedin_filter_job`) |
| S6 | §5: «Qwen3.6 работает только внутри Hermes Agent»; таблица «Hermes Agent (Qwen3.6-35B-A3B)» (строки 267, 281) | Конфиг Hermes содержит единственную модель Qwen4 (Qwen4-35B-A3B-UD-IQ4_XS) |
| S7 | §6: «LinkedIn `/jobs/search*` ("dedup": true в теле запроса)» (строка 338) | HTTP-эндпоинты legacy linkedin-mcp удалены; тулза `linkedin_search_jobs` единого MCP |
| S8 | §7: «ModuleNotFoundError»: `cd upwork-mcp; uv pip install -e .` и т.д. (строки 371–380) | Каталоги удалены (T042); установка — `uv sync` из корня workspace |
| S9 | §8: «Создать `newsite-mcp/src/newsite_mcp/` с `server.py`» (строка 395) | Архитектура: адаптер-пакет + тулзы единого MCP |
| S10 | §11: «автоперезапуск Opera с CDP, если :9222 мёртв» (строка 446) | T045: скрипт пытается запустить Opera с CDP без завершения работающих процессов; ownership record создаётся только при доказанном владении процессом; делегирование существующему single-instance процессу владение не подтверждает |

## 2. Предлагаемый diff (unified, применимый)

````diff
--- a/README.md
+++ b/README.md
@@ -51,15 +51,20 @@
 CareerPilot/
 ├── pyproject.toml              ← workspace (shared .venv)
 ├── scripts/
-│   └── run_e2e.py              ← E2E orchestrator: fetch and report phases
+│   ├── run_e2e.py              ← E2E orchestrator: fetch and report phases
+│   ├── careerpilot.sh          ← unified MCP start/stop/status (:8933)
+│   └── lifecycle.sh            ← lifecycle components: opera, cron
 ├── packages/
 │   ├── shared-browser/         ← shared CDP client (Opera) + cloudflare guard
 │   ├── dedup/                  ← URL deduplication (dead_urls.json)
 │   ├── filtering/              ← multi-level filtering (MD hard filters + agent-scored Match)
+│   ├── adapter-upwork/         ← Upwork adapter (search, details, RemoteOK/WWR)
+│   ├── adapter-linkedin/       ← LinkedIn adapter (guest API)
+│   ├── careerpilot-mcp/        ← unified MCP server (:8933, 19 tools)
+│   ├── careerpilot-core/       ← fetch/report core (pipeline, stores)
+│   ├── store-layer/            ← store layer (atomic writes, locks)
 │   ├── reporting/              ← run reports (Jobs/YYYY-MM-DD.md)
 │   ├── notify/                 ← Telegram notifications
-│   ├── upwork-mcp/             ← upwork MCP server (:8931)
-│   └── linkedin-mcp/           ← linkedin MCP server (:8932)
 ├── IDEA.md                     ← plan, architecture and system status (outside git)
 ├── SKILLS.md
 └── README.md
@@ -88,16 +93,20 @@
 ### 2. Start Opera with CDP port 9222
 
 Auto-recovery: `scripts/ensure_opera.py` checks :9222 and, when the port is
-dead, quits Opera and relaunches it with `--remote-debugging-port=9222`
-(default profile: cookies, logins and Opera VPN rules survive). The cron run
-and the fetch phase call it; if CDP is still dead after the restart, the run
-degrades to RemoteOK + We Work Remotely (no browser) and sends a Telegram
-notification instead of aborting.
+dead, TRIES to launch Opera with `--remote-debugging-port=9222` WITHOUT
+terminating already-running processes. The ownership record is created only
+when process ownership is proven; if the launch is handed to an existing
+single-instance Opera process, ownership is not confirmed and no record is
+created — a live CDP endpoint alone does not prove the process belongs to
+CareerPilot. The cron run and the fetch phase call it; if CDP is still dead,
+the run degrades to RemoteOK + We Work Remotely (no browser) and sends a
+Telegram notification instead of aborting. Stopping the browser is done only
+by `scripts/lifecycle.sh down opera`, which stops the instance only with a
+proven ownership record (otherwise it refuses with a non-zero exit code).
 
 Manual start (fallback):
 
 ```bash
-pkill -f "Opera.app/Contents/MacOS/Opera" 2>/dev/null; sleep 1
 "/Applications/Opera.app/Contents/MacOS/Opera" \
   --remote-debugging-port=9222 \
   --user-data-dir="$HOME/Library/Application Support/com.operasoftware.Opera" \
@@ -109,11 +118,13 @@
 
 ### 3. Unified start/stop
 
-`scripts/careerpilot.sh start|stop|status` controls the whole stack in one
-command: start brings up Opera with CDP (:9222), both MCP servers (:8931,
-:8932) and resumes the cron job; stop pauses cron, stops the MCP servers and
-quits Opera; status prints the state of all three layers. Manual two-phase
-runs (next section) are independent of this script.
+`scripts/careerpilot.sh start|stop|status` controls the unified MCP server
+only (:8933, 19 tools). External dependencies are managed by the universal
+lifecycle orchestrator `scripts/lifecycle.sh {up|down|status} [component...]`
+(components: `opera`, `cron`, configuration `scripts/lifecycle.conf`);
+`scripts/lifecycle.sh down opera` stops the browser only with a proven
+ownership record. Manual two-phase runs (next section) are independent of
+these scripts.
 
 ### 4. Manual run (two phases)
 
````
````diff
--- a/IDEA.md
+++ b/IDEA.md
@@ -11,7 +11,8 @@
 > **IMPLEMENTED** — код реализован и покрыт passing-тестами; **INSTALLED** — компонент
 > установлен; **PLANNED** — запланировано; **UNVERIFIED** — не подтверждено.
 
-Актуализация: 2026-12-16 после коммита `7fc5be7` (read-only аудит кода, Git, Hermes-конфигурации, cron, плагинов и state-файлов).
+Актуализация: 2026-12-17 (после T042/T045: unified MCP :8933, lifecycle-оркестратор,
+process ownership Opera; предыдущая актуализация 2026-12-16 после коммита `7fc5be7`).
 
 ## 1. Project Overview
 
@@ -59,9 +60,9 @@
 Pipeline — две фазы плюс планировщик (VERIFIED: код `scripts/run_e2e.py`):
 
 1. **Cron** (Hermes-задача `90a786702564`, каждые 90 мин) → `run_e2e.py fetch`:
-   - fetch четырёх источников: `upwork_mcp.tools.jobs.search_jobs`,
-     `upwork_mcp.tools.remote_boards.fetch_remoteok/fetch_weworkremotely`,
-     `linkedin_mcp.tools.jobs.search_jobs` — импортируются **напрямую как библиотеки**;
+   - fetch четырёх источников через `careerpilot_core.fetch` (адаптеры
+     `packages/adapter-upwork` — Upwork/RemoteOK/WWR, `packages/adapter-linkedin`
+     — guest-API);
    - retry каждого источника (2 попытки); финальный сбой источника → `error=1`
      в сводке, прогон продолжается;
    - dedup (`DedupStore`, `normalize_url`) → hard-фильтры (детерминированный Python,
@@ -69,9 +70,11 @@
    - **Fetch-вариант B:** hard-pass кандидат добавляется в `PendingStore` **до**
      `mark_seen()`/`save()`; fails-safe: сбой Pending-add ⇒ URL остаётся unseen
      (повторный fetch), сбой Seen-save не роняет fetch;
-   - гейт браузера: `scripts/ensure_opera.py` (автоперезапуск Opera с CDP при мёртвом
-     :9222); если CDP мёртв и после перезапуска — degraded-прогон (RemoteOK + WWR)
-     с уведомлением; CF-guard (Cloudflare/bot-challenge/soft-block) — уведомление +
+   - гейт браузера: `scripts/ensure_opera.py` (пытается запустить Opera с CDP при
+     мёртвом :9222 без завершения работающих процессов; ownership record только при
+     доказанном владении; при делегировании single-instance владение не
+     подтверждается); если CDP мёртв и после попытки запуска — degraded-прогон
+     (RemoteOK + WWR) с уведомлением; CF-guard (Cloudflare/bot-challenge/soft-block) — уведомление +
      2 ретрая ≤5 мин.
 2. **Агентский скоринг:** Match вычисляет Hermes-агент по `Config/MATCH_FILTER.md`
    (запись `filtering.cli score`, `ScoreStore`, поле `scored_at`); нет скора ⇒
@@ -93,8 +96,10 @@
 теряется, sweep не воскрешает вакансию); Seen-save не роняет fetch; Pending-add
 failure ⇒ URL остаётся unseen.
 
-Опциональная HTTP-поверхность: `upwork-mcp :8931`, `linkedin-mcp :8932`
-(`scripts/careerpilot.sh start/stop/status`); pipeline от неё не зависит.
+Опциональная HTTP-поверхность: единый MCP `packages/careerpilot-mcp` (:8933,
+19 инструментов); управление `scripts/careerpilot.sh start/stop/status`;
+внешние зависимости (Opera CDP, cron) — `scripts/lifecycle.sh`; pipeline
+от неё не зависит.
 
 Сетевая схема: Upwork → Opera VPN; LinkedIn → напрямую (bypass в настройках Opera).
 
@@ -213,8 +218,10 @@
   закомментирован).
 - Hosted-коннекторы: недоступны на момент аудита (транзиентная ошибка сервиса) —
   UNVERIFIED.
-- `upwork-mcp` / `linkedin-mcp`: in-repo пакеты; run_e2e импортирует их напрямую;
-  опциональные HTTP-обёртки `:8931` / `:8932` через `careerpilot.sh`; runtime.
+- Legacy-пакеты `upwork-mcp` / `linkedin-mcp` удалены (T042); их код перенесён в
+  `packages/adapter-upwork` / `packages/adapter-linkedin`. Единый MCP
+  `packages/careerpilot-mcp` (:8933, 19 инструментов: 15 `upwork_*` + 4
+  `linkedin_*`); управление `scripts/careerpilot.sh`; runtime.
 
 **Telegram и уведомления**
 - Пакет `notify`; env-имена `CAREERPILOT_TG_BOT_TOKEN`, `CAREERPILOT_TG_CHAT_ID`
@@ -234,14 +241,18 @@
 | `packages/shared-browser` | CDP-клиент Opera + Cloudflare-guard (единый алгоритм для всех платформ) |
 | `packages/dedup` | `DedupStore`, `normalize_url`; лимит 5000 URL; OSError≠повреждение |
 | `packages/filtering` | hard-фильтры, `ScoreStore`, Match (MD), `PendingStore`, `ResolvedStore`, cli (`score`/`list`/`retry`) |
-| `packages/upwork-mcp` | `tools.jobs`, `tools.remote_boards` (remoteok, weworkremotely); browser-слой; HTTP :8931 |
-| `packages/linkedin-mcp` | `tools.jobs` (guest-API), `server.py` HTTP :8932 |
+| `packages/adapter-upwork` | `tools.jobs`, `tools.remote_boards` (remoteok, weworkremotely); browser-слой |
+| `packages/adapter-linkedin` | `tools.jobs` (guest-API) |
+| `packages/careerpilot-mcp` | единый MCP-сервер :8933 (19 инструментов) |
+| `packages/careerpilot-core` | fetch/report ядро (pipeline, stores) |
+| `packages/store-layer` | store-layer: атомарная запись, блокировки |
 | `packages/reporting` | `ReportJob`, `build_run_summary(overflow)`, `write_run_report` (один файл на дату) |
 | `packages/notify` | Telegram-сводка (env-креды, никогда не raise) |
 | `packages/lmstudio` | stub (без исходников), не используется |
 | `scripts/run_e2e.py` | входные точки `fetch` / `report` (sweep, журнал, overflow) |
-| `scripts/ensure_opera.py` | запуск/автоперезапуск Opera с CDP :9222 |
-| `scripts/careerpilot.sh` | `start` / `stop` / `status` (Opera + MCP + cron resume) |
+| `scripts/ensure_opera.py` | проверка :9222; при мёртвом порте пытается запустить Opera с CDP без завершения работающих процессов; ownership record только при доказанном владении (при делегировании single-instance — нет) |
+| `scripts/careerpilot.sh` | `start` / `stop` / `status` — только единый MCP (:8933) |
+| `scripts/lifecycle.sh` | оркестратор lifecycle-компонентов (`opera`, `cron`) |
 | `scripts/check_privacy.sh` | privacy-gate по отслеживаемым файлам (5 категорий) |
 | Тесты этапов 2–9 | `test_pending`, `test_resolved`, `test_resolved_archive`, `test_cli_retry`, `test_run_e2e_report`, `test_run_e2e_fetch` |
 
@@ -294,19 +305,21 @@
 
 ## 9. Current Status
 
-- **Git:** branch `main`, HEAD `7fc5be7` (2026-12-16 14:13, «feat: resolved journal,
-  recovery sweep and pending queue hardening», 24 файла +1808/−48); working tree чист;
-  коммитов после него нет; push не выполнялся (UNVERIFIED на remote).
-- **Тесты:** 195 passed / 4 skipped / 0 failed (Final Gate 13:57 и повторный прогон
-  на том же дереве после коммита); skips — ровно 4 privacy-gate opt-in
-  (`test_privacy_scan.py:55,69,78,86`); privacy-gate и browser-тесты не смешиваются:
-  browser-тесты прошли (Opera запущена); при выключенной Opera добавились бы
-  3 skip CDP (environment-dependent) — в состав Final Gate они не входили.
-- **Privacy:** gate 4 passed; checker rc 0 по отслеживаемому дереву и новым файлам.
+- **Git:** branch `dev` (от `main` `7fc5be7`); HEAD `7fc5be7`; working tree содержит
+  незакоммиченные изменения T042/T045 (удаление legacy-пакетов, unified MCP,
+  lifecycle, process ownership); коммитов и push после `7fc5be7` нет.
+- **Тесты:** 341 passed / 10 skipped / 0 failed (регрессия 2026-12-17 после T045);
+  skips — privacy-gate opt-in и browser/CDP-зависимые тесты; privacy-gate rc 0.
+- **Privacy:** gate 4 passed; checker rc 0 по Git-tracked дереву. Автоматическая
+  область checker'а — tracked-файлы; untracked-файлы (включая новые артефакты)
+  автоматически не проверяются — для них требуется отдельная ручная проверка
+  (grep по категориям); на момент этой актуализации отдельной проверкой охвачен
+  только артефакт T044 `t044-proposed-diff-v2.md`.
 - **State:** pending 9, resolved 25 событий, runs 27 каталогов; mtime 13:38 — до
   коммита 14:13, после коммита не изменялись (VERIFIED: stat).
-- **Cron:** активен (`90a786702564`, deliver local, workdir репозитория), следующий
-  запуск 2026-12-16 15:17.
+- **Cron:** `90a786702564` `[paused]` (внешнее состояние 2026-12-17); resume —
+  только по явному решению пользователя.
+- **Unified MCP:** слушает `127.0.0.1:8933` (LISTEN, VERIFIED 2026-12-17 read-only).
 - **Opera CDP:** запущен на момент аудита.
 - Известный warning: `PytestReturnNotNoneWarning` в `linkedin-mcp/tests/test_jobs.py`
   — пресуществующий, не регрессия.
@@ -351,18 +364,24 @@
 │   ├── shared-browser/           # Opera CDP + Cloudflare guard
 │   ├── dedup/                    # DedupStore, normalize_url
 │   ├── filtering/                # фильтры, скоры, Pending, Resolved, cli
-│   ├── upwork-mcp/               # Upwork/RemoteOK/WWR (:8931 opt)
-│   ├── linkedin-mcp/             # LinkedIn (:8932 opt)
+│   ├── adapter-upwork/           # Upwork/RemoteOK/WWR-адаптер
+│   ├── adapter-linkedin/         # LinkedIn-адаптер (guest API)
+│   ├── careerpilot-mcp/          # единый MCP :8933 (19 инструментов)
+│   ├── careerpilot-core/         # fetch/report ядро
+│   ├── store-layer/              # store-layer: атомарная запись, блокировки
 │   ├── reporting/                # отчёты Jobs + сводка
 │   ├── notify/                   # Telegram
 │   └── lmstudio/                 # stub, не используется
 ├── scripts/
 │   ├── run_e2e.py                # fetch / report
 │   ├── ensure_opera.py           # Opera CDP :9222
-│   ├── careerpilot.sh            # start / stop / status
+│   ├── careerpilot.sh            # start / stop / status (unified MCP :8933)
+│   ├── lifecycle.sh              # lifecycle-компоненты (opera, cron)
 │   └── check_privacy.sh          # privacy-gate
-└── specs/001-career-pilot-automation/   # Spec Kit: spec, plan, tasks,
-                                         # data-model, contracts, checklists
+├── specs/001-career-pilot-automation/   # Spec Kit 001: spec, plan, tasks,
+│                                       # data-model, contracts, checklists
+└── specs/002-state-safety-mcp-unification/  # Spec Kit 002: unified MCP,
+                                             # state safety, migration
 ~/.hermes/config.yaml             # модели, плагины, cron-настройки Hermes
 vault Agent/CareerPilot/          # вне Git:
 ├── Config/                       # канонические MD + state-файлы + runs/
````
````diff
--- a/SKILLS.md
+++ b/SKILLS.md
@@ -13,49 +13,47 @@
 ### Запуск Opera с CDP (автовосстановление)
 
 Основной способ — `scripts/ensure_opera.py`: проверяет :9222; если порт мёртв,
-мягко закрывает Opera и перезапускает её с `--remote-debugging-port=9222`
-(дефолтный профиль: cookies, логины и правила Opera VPN сохраняются), ждёт CDP
-до ~45 с. rc 0 — браузер жив, rc 1 — всё ещё мёртв.
+ПЫТАЕТСЯ запустить Opera с `--remote-debugging-port=9222` БЕЗ завершения уже
+работающих процессов. Ownership record создаётся только при доказанном владении
+процессом; если запуск передаётся существующему single-instance процессу Opera,
+владение не подтверждается и record не создаётся; сам факт живого CDP не
+доказывает принадлежность процесса CareerPilot. Ждёт CDP до ~45 с; rc 0 —
+браузер жив, rc 1 — всё ещё мёртв. Остановка экземпляра — только
+`scripts/lifecycle.sh down opera` при доказанном ownership (иначе отказ, rc 1).
 Вызывается из шага 1 cron-прогона и из `run_e2e.py fetch`: если CDP мёртв даже
-после перезапуска — прогон НЕ прерывается, а переходит в degraded-режим
+после попытки запуска — прогон НЕ прерывается, а переходит в degraded-режим
 (RemoteOK + We Work Remotely, без браузера) и шлёт Telegram-уведомление.
 
 Ручной запуск (fallback):
 ```bash
-# Остановить старые процессы
-pkill -f "Opera" 2>/dev/null
-sleep 1
-
-# Запустить с CDP-портом
+# Запустить с CDP-портом (только если CDP не отвечает)
 "/Applications/Opera.app/Contents/MacOS/Opera" \
   --remote-debugging-port=9222 \
   --user-data-dir="$HOME/Library/Application Support/com.operasoftware.Opera" \
   --no-first-run --no-default-browser-check
 ```
 
-### Запуск MCP-серверов
+### Запуск unified MCP
 ```bash
-# Активация venv
-source .venv/bin/activate
-
-# upwork-mcp (:8931)
-python -m upwork_mcp.server --http --port 8931
-
-# linkedin-mcp (:8932) — standalone FastAPI file (порт зашит в сервере)
-uv run python packages/linkedin-mcp/src/server.py
+# единый CareerPilot MCP (:8933, 19 инструментов)
+scripts/careerpilot.sh start
 ```
+Legacy-серверы `upwork-mcp` (:8931) и `linkedin-mcp` (:8932) удалены (T042);
+их код — в `packages/adapter-upwork` / `packages/adapter-linkedin`.
 
-### Единая команда запуска/остановки
-`scripts/careerpilot.sh {start|stop|status}` — единая точка управления стеком:
-- **start** — Opera CDP :9222 (`ensure_opera.py`) + MCP-серверы :8931/:8932 + `hermes cron resume 90a786702564`;
-- **stop** — `hermes cron pause` + остановка MCP-серверов + полный выход из Opera;
-- **status** — состояние всех трёх слоёв (CDP / порты / cron).
-Ручной прогон (fetch → score → report, README §4) скриптом не затрагивается.
+### Команды запуска/остановки
+- `scripts/careerpilot.sh {start|stop|status}` — ТОЛЬКО единый MCP (:8933);
+  внешние зависимости не затрагивает;
+- `scripts/lifecycle.sh {up|down|status} [component...]` — оркестратор
+  lifecycle-компонентов (`opera`, `cron`; конфигурация `scripts/lifecycle.conf`);
+  `scripts/lifecycle.sh down opera` останавливает браузер только при
+  доказанном ownership record.
+Ручной прогон (fetch → score → report, README §4) этими скриптами не затрагивается.
 
 ### Проверка работы
 ```bash
-curl http://127.0.0.1:8931/   # upwork-mcp
-curl http://127.0.0.1:8932/   # linkedin-mcp
+scripts/careerpilot.sh status   # единый MCP (:8933)
+scripts/lifecycle.sh status     # opera CDP / cron
 ```
 
 ---
@@ -224,7 +222,9 @@
 decision.status  # pass / skip / pending
 decision.to_dict()
 ```
-- MCP: тулза `upwork_filter_jobs` (upwork-mcp), POST `/jobs/filter` (linkedin-mcp), параметр `filter_jobs=True` у `remote_ok_fetch`/`weworkremotely_fetch`.
+- MCP: тулзы `upwork_filter_jobs` и `linkedin_filter_job` единого MCP
+  (`packages/careerpilot-mcp`, :8933); параметр `filter_jobs=True` у
+  `remote_ok_fetch`/`weworkremotely_fetch`.
 
 ### Обработка Pending (Hermes Agent)
 1. Остался Pending из-за нехватки данных вакансии → догрузить детали (MCP `get_job_details` / `/jobs/details`) и пересчитать.
@@ -264,7 +264,7 @@
 ### Текущая архитектура (Hermes Agent)
 ```python
 # LLM недоступен из Python напрямую
-# Qwen3.6 работает только внутри Hermes Agent
+# Qwen4 работает только внутри Hermes Agent
 
 # Правильный способ — через Hermes Agent
 # 1. Написать sys_prompt и user_prompt
@@ -278,7 +278,7 @@
 ### Распределение задач
 | Исполнитель | Задачи |
 |--------|--------|
-| **Hermes Agent (Qwen3.6-35B-A3B)** | Match-скоринг кандидатов, анализ требований, cover letters, классификация сообщений, рассуждения |
+| **Hermes Agent (Qwen4-35B-A3B-UD-IQ4_XS)** | Match-скоринг кандидатов, анализ требований, cover letters, классификация сообщений, рассуждения |
 
 Отдельного сервера моделей нет: вся LLM-работа выполняется агентом в контексте;
 Python получает только детерминированную часть (правила, валидация скоров,
@@ -335,7 +335,8 @@
 
 ### Дедупликация (пакет `dedup`)
 - Файл: `Config/dead_urls.json`, схема `{"last_search": iso, "urls": [...]}`.
-- Работает автоматически: `upwork_search_jobs(dedup=True)` и LinkedIn `/jobs/search*` (`"dedup": true` в теле запроса) фильтруют seen-URL и пишут новые в файл.
+- Работает автоматически: тулзы `upwork_search_jobs(dedup=True)` и
+  `linkedin_search_jobs` единого MCP (:8933) фильтруют seen-URL и пишут новые в файл.
 - Нормализация: query-параметры (`?trk=...`) и `#fragment` отбрасываются — URL с трекерами не плодят дубли.
 - Ручная проверка/очистка:
   ```bash
@@ -370,14 +371,11 @@
 
 ### Ошибка: "ModuleNotFoundError"
 ```bash
-# Пересобрать venv
-cd upwork-mcp
-uv pip install -e .
-cd linkedin-mcp
-uv pip install -e .
-cd shared-browser
-uv pip install -e .
+# Workspace-менеджер: полная синхронизация из корня репозитория
+uv sync
 ```
+Legacy-каталоги `upwork-mcp`/`linkedin-mcp` удалены (T042); пакеты ставятся
+из корня workspace.
 
 ### Ошибка: "Search не возвращает вакансии"
 ```python
@@ -392,8 +390,8 @@
 
 ## 8. Добавление нового источника
 
-1. Создать `newsite-mcp/src/newsite_mcp/` с `server.py` и `tools/jobs.py`
-2. Добавить в `shared-browser/` поддержку нового браузера (если нужно)
+1. Создать пакет-адаптер `packages/newsite-adapter/src/newsite_adapter/` с `tools/jobs.py`
+2. Зарегистрировать тулзы адаптера в едином MCP `packages/careerpilot-mcp`
 3. Обновить `IDEA.md` — добавить источник в архитектуру
 4. Обновить `SKILLS.md` — добавить селекторы и URL-паттерны
 5. Добавить Hard Filters в `Config/Filters/<source>.md` (платформенный MD-файл — канон правил)
@@ -443,7 +441,7 @@
 ## 11. Плановый прогон (Блок 3, 2026-12-13)
 
 - Hermes cronjob `90a786702564` «CareerPilot E2E run (90m)»: schedule `every 90m` (решение пользователя 2026-12-13: не 30 мин, а 1 ч 30 мин — согласуется с правилом свежести Upwork <2ч), workdir — репо, deliver local, catch_up true.
-- Порядок внутри прогона: `scripts/ensure_opera.py` (автоперезапуск Opera с CDP, если :9222 мёртв; rc 1 → degraded-режим fetch: remoteok + weworkremotely + notify, прогон не прерывается) → запрос из `Config/settings.md` «Query-паттерны» (индекс = час суток mod длина списка) → `uv run python scripts/run_e2e.py fetch --limit 10 --query ...` → агент скорит кандидатов И записи очереди со «awaiting agent score» (`filtering.cli score`) → `uv run python scripts/run_e2e.py report --notify` (фаза сама разрешает pending-очередь по скорам: Pass попадают в отчёт, Skip — в dead_urls) → cover letter-черновики для Pass-вакансий (`Jobs/<date>/drafts/<HH-MM>/`, скилл write-like-human прикреплён к задаче).
+- Порядок внутри прогона: `scripts/ensure_opera.py` (пытается запустить Opera с CDP без завершения работающих процессов, если :9222 мёртв; ownership record создаётся только при доказанном владении — при передаче запуска существующему single-instance процессу владение не подтверждается; rc 1 → degraded-режим fetch: remoteok + weworkremotely + notify, прогон не прерывается) → запрос из `Config/settings.md` «Query-паттерны» (индекс = час суток mod длина списка) → `uv run python scripts/run_e2e.py fetch --limit 10 --query ...` → агент скорит кандидатов И записи очереди со «awaiting agent score» (`filtering.cli score`) → `uv run python scripts/run_e2e.py report --notify` (фаза сама разрешает pending-очередь по скорам: Pass попадают в отчёт, Skip — в dead_urls) → cover letter-черновики для Pass-вакансий (`Jobs/<date>/drafts/<HH-MM>/`, скилл write-like-human прикреплён к задаче).
 - Фаза `report` перед разрешением выполняет Recovery-sweep (последние 50 прогонов `runs/*/candidates.json`) и пишет все разрешения в `Config/resolved.json` (журнал до удаления); после первого live-прогона с разрешениями в `Config/` появляются журнал и, при ротации, архивы `Config/resolved_archive_YYYY-MM.json`.
 - Локальный сервер моделей не используется: скоринг выполняет сам агент (Qwen) в контексте прогона; прогревы/загрузки моделей не нужны.
 - Фаза `report` сама пишет/дополняет файл дня `Jobs/YYYY-MM-DD.md` и сама отправляет сводку в Telegram (`--notify`; `reporting.build_run_summary`).
@@ -457,4 +455,7 @@
 
 - Ручной запуск: `scripts/check_privacy.sh` — скан Git-tracked-файлов (`git ls-files`, checker исключает себя по пути) на категории: имя/фамилия кандидата, email, телефон, хэндл Telegram-бота (общая форма `<…>_hermes_bot`), Telegram bot token. stdout: категория, количество, имена файлов — значения совпадений НЕ печатаются. Exit 0 — чисто, 1 — найдены совпадения.
 - Опциональный pytest-gate: `CAREERPILOT_PRIVACY_GATE=1 uv run pytest scripts/test_privacy_scan.py -q` (без env-переменной тест пропускается, дефолтный suite не затрагивается). Покрывает: детект фейкового идентификатора, область = tracked-файлы, отсутствие self-match, чистоту реального дерева.
+- Область checker'а — Git-tracked файлы (`git ls-files`); untracked-файлы,
+  включая новые артефакты, автоматически не проверяются — для них требуется
+  отдельная проверка (ручной grep по категориям или gate-тест).
 - Чувствительные литералы в checker собираются на рантайме (полные идентификаторы в tracked-файле не хранятся); allowlist путей отсутствует, кроме самоисключения checker'а.
````

## 3. Обоснование изменений

- **R1/R2/I3/I4/I6/S2/S8:** пакеты `upwork-mcp`/`linkedin-mcp` физически удалены
  (T042); документация, ссылающаяся на них как на действующие, противоречит дереву
  репозитория. Замены названы по фактическому содержимому `packages/` и контракту
  19 инструментов (`contracts/mcp-tools.md`).
- **R3/S1/S10:** T045 запрещает глобальное завершение Opera; `ensure_opera.py`
  пытается запустить Opera с CDP без завершения работающих процессов; ownership
  record создаётся только при доказанном владении процессом (при передаче
  запуска существующему single-instance процессу владение не подтверждается);
  остановка — только `scripts/lifecycle.sh down opera` (отказ rc 1 при
  недоказанном ownership). Инструкции `pkill -f "Opera"` в README/SKILLS
  противоречат текущей политике и безопасности пользовательской Opera.
- **R4/S3/S4/I2:** `careerpilot.sh` с T045 управляет только unified MCP (:8933);
  opera/cron — универсальный оркестратор `lifecycle.sh` (компоненты opera, cron);
  порты :8931/:8932 свободны и не используются.
- **I1:** `run_e2e.py` импортирует `careerpilot_core.fetch/report` (проверено
  grep по исходнику); прямые импорты `upwork_mcp.*`/`linkedin_mcp.*` удалены.
- **I5:** статус §9 должен отражать фактическое состояние 2026-12-17 (branch dev,
  незакоммиченные изменения T042/T045, регрессия 341/10/0, cron [paused], MCP
  :8933 LISTEN) — иначе документ вводит в заблуждение как главный контекстный.
- **S5/S7:** тулзы фильтрации/поиска LinkedIn действуют в едином MCP с теми же
  именами (`upwork_filter_jobs`, `linkedin_filter_job`, `linkedin_search_jobs`)
  согласно контракту; ссылки на legacy HTTP-эндпоинты удалены.
- **S6:** конфигурация Hermes содержит единственную модель Qwen4; упоминания
  Qwen3.6 в SKILLS противоречат config (IDEA уже содержит оговорку об этом).
- **S9:** архитектура добавления источника — адаптер-пакет + тулзы единого MCP;
  схема `newsite-mcp/server.py` больше не соответствует архитектуре 002.

- **Замечания 1–3 (v2):** формулировки запуска Opera приведены к фактическому
  поведению `ensure_opera.py` (попытка запуска без завершения работающих
  процессов; делегирование single-instance ⇒ ownership не доказан); остановка
  описана публичной командой `scripts/lifecycle.sh down opera`.
- **Замечание 4 (v2):** замена модели обоснована read-only проверкой config
  (единственный default Qwen4, без fallback); secrets не раскрываются.
- **Замечание 5 (v2):** область checker'а описана точно (tracked-файлы);
  untracked-артефакты требуют отдельной проверки.

## 4. Документы: изменить / не требуют изменений

**Предлагается изменить (3):** `README.md`, `IDEA.md`, `SKILLS.md`.

**Не требуют изменений (проверены):**
- `specs/002-state-safety-mcp-unification/**` — контракты и quickstart описывают
  unified MCP :8933 и 19 инструментов (актуальны);
- `specs/001-career-pilot-automation/**` — историческая спецификация 001 (pipeline
  двух фаз), не противоречит текущей реализации в объёме своего scope;
- канонические MD vault (`Config/settings.md`, `Config/Filters/*.md`,
  `Config/MATCH_FILTER.md`, `Config/prompts/*.md`) — правит только пользователь;
- `scripts/**`, `packages/**` — код и тесты (вне scope T044).

## 5. Проверки proposed diff

- Diff составлен по фактическому содержимому файлов (контекстные строки дословно);
  применимость проверена применением в изолированной копии (см. отчёт T044).
- Не удаляет актуальную информацию: удалены только фрагменты про удалённые
  пакеты/порты/процедуры; все действующие разделы (pipeline, filtering, dedup,
  resolved journal, cron, privacy, cover letter workflow) сохранены.
- Не затрагивает пользовательские настройки и канонические MD.
- Не меняет архитектуру проекта — только текст документации.
- Без секретов, персональных данных и локальных абсолютных путей: в diff нет
  абсолютных путей домашней директории, email, телефонных номеров и bot-token;
  vault-пути — только контекстные строки существующих документов
  (`~/Library/...`, home-relative).
- Область privacy-проверок v3: `check_privacy.sh` и gate-тест покрывают только
  Git-tracked дерево; отдельной ручной проверкой (grep по категориям) охвачены
  сам артефакт v3 и пропатченные копии трёх документов; прочие untracked-
  артефакты отдельно не проверялись (ограниченный scope, как указано в
  предлагаемой правке IDEA §9).