# T045 — F1/F2 Fix Log (2026-12-17)

СТАТУС: **ИСПРАВЛЕНИЯ ГОТОВЫ К ПРОВЕРКЕ**; T045 на этом этапе НЕ отмечается `[X]` (по указанию
пользователя). Production MCP/cron/Hermes config не изменялись.

## Причины F1 и F2
- **F1**: `scripts/careerpilot.sh` `cmd_start` запускал удалённые в T042 legacy-пакеты
  (`-m upwork_mcp.server --http --port 8931`, `packages/linkedin-mcp/src/server.py`), а `cmd_stop`
  добивал их `pkill`-паттернами — после удаления packages команда `start` была нерабочей, а
  сценарий 8 Quickstart включает `careerpilot.sh start`. Корень: privacy-скан T043 и мой ручной
  grep покрывали `packages/*/src` и `scripts/*.py`, но не `*.sh`.
- **F2**: privacy-чекер `scripts/check_privacy.sh` сканирует `git ls-files` (все tracked-файлы);
  `scripts/careerpilot.sh` tracked → `*.sh` уже входили в область чекера. Реальный пробел был в
  ручном скоупе скана T043 и в том, что паттерны чекера — персональные идентификаторы (устаревшие
  ссылки на пакеты не являются privacy-данными по дизайну). Минимальное исправление по указанию:
  регрессионный pin-тест, фиксирующий вход tracked `*.sh` в область чекера; сам чекер не изменялся
  (проверки не ослаблены).

## Изменённые файлы
- `scripts/careerpilot.sh`:
  - `cmd_start`: вместо двух legacy-запусков — единый unified MCP (`uv run python -m
    careerpilot_mcp.server --http --port "$MCP_PORT"`); идемпотентность через `mcp_http_alive`
    (HTTP-проба `/mcp`, коды 200/405/406 = alive; 404/000 = не MCP); readiness-цикл до
    `READINESS_TIMEOUT` (по умолчанию 30 с, env `CAREERPILOT_MCP_READINESS_TIMEOUT`), при таймауте
    `FATAL: careerpilot-mcp readiness timeout` + exit 1;
  - `cmd_stop`: port-precise остановка (`lsof -ti tcp:$MCP_PORT` + kill) вместо legacy pkill —
    остановка точечная, production-инстанс на другом порту не затрагивается;
  - `cmd_status`: probe единого MCP (`careerpilot-mcp: UP/DOWN (:PORT)`);
  - переменные: `MCP_PORT=${CAREERPILOT_MCP_PORT:-8933}`, `READINESS_TIMEOUT`; удалены устаревшие
    `UPWORK_PORT`/`LINKEDIN_PORT`, `http_alive`, `careerpilot_mcp_alive`; заголовок и комментарии
    обновлены.
- `scripts/test_careerpilot_sh.py` (новый, 5 тестов): bash -n; отсутствие исполняемых ссылок на
  legacy; pin `*.sh` в области privacy-чекера (fixture-repo с tracked `leak.sh` → rc 1, значения не
  печатаются); функциональный изолированный прогон start/status/повторный-start/точечная остановка
  (production :8933 не затрагивается — проверяется явно); readiness-timeout при занятом не-MCP
  порту (rc 1 + сообщение).

## Архитектура запуска после исправления
`start` = Opera CDP ensure (без изменений) → unified MCP на `MCP_PORT` (идемпотентно, readiness с
таймаутом) → cron resume (без изменений); `stop` = cron pause → kill по порту `MCP_PORT` → Opera
quit; `status` = cdp + unified probe + cron. Ручные two-phase команды не затрагиваются.

## Результаты тестирования
- `scripts/test_careerpilot_sh.py`: **5 passed** (функциональный прогон: start на :8945 →
  readiness ok → повторный start без второго экземпляра → status UP (:8945) → точечная остановка;
  production :8933 LISTEN до и после — идентичен).
- Regression: **281 passed, 10 skipped, 0 failed** (276 из T045 + 5 новых; skips те же ожидаемые).
- Privacy: opt-in гейт **4 passed**; `check_privacy.sh` **rc 0**.
- Тестовые порты 8945/8946 свободны после прогонов; leftover-процессы тестов остановлены.

## Privacy coverage для *.sh
- Подтверждено pin-тестом: tracked shell-скрипты сканируются чекером (fixture leak.sh детектируется,
  rc 1, значения идентификаторов не печатаются). Область чекера не расширялась и не сужалась —
  только зафиксирована регрессией. Устаревшие ссылки на legacy-пакеты остаются вне privacy-паттернов
  по дизайну; их контроль — архитектурные тесты (`test_no_legacy_executable_refs`).

## Production
- MCP :8933 LISTEN (PID 23392) до и после — не перезапускался; readiness/19 tools не нарушены.
- Cron `90a786702564` `[active]`, prompt sha `a77a4648b9a4304b` — не изменялся.
- Hermes config не изменялся; production fetch/scoring/report не выполнялись; commit/push нет;
  STATUS.md/IDEA.md/SKILLS.md не тронуты; `_archive` не тронут; T044 не выполнялась.

## Дополнение 2026-12-17: guard-фикс `lsof: unacceptable port specification` + инцидент
- Причина ошибки: при пустом/нечисловом `MCP_PORT` команда доходила до
  `lsof -ti tcp:` (пустая спецификация). Добавлена единая валидация порта в начале
  скрипта (нечисловое/вне 1..65535 → `FATAL: invalid MCP port`, exit 1) до probe/lsof/kill.
- Требование «не останавливать процесс без подтверждения unified MCP»: `cmd_stop` теперь
  проверяет command-line каждого pid на `lsof -ti tcp:$MCP_PORT` (`ps -p <pid> -o command=`);
  посторонние процессы не убиваются (`WARN ... refusing to kill`).
- Инцидент при верификации: тестовый кейс с `CAREERPILOT_MCP_PORT=""` фактически выполнял
  `stop` на дефолтном :8933 (bash `${VAR:-8933}` подставляет default для пустой строки) и
  без тестовых гейтов: убил production MCP, поставил cron на pause и выключил Opera
  (секция Opera в `cmd_stop`). Все три состояния восстановлены штатно
  (`bash scripts/careerpilot.sh start`: Opera CDP up, MCP :8933 LISTEN, cron `[active]`).
- Добавлены тестовые гейты скрипта: `CAREERPILOT_SKIP_CRON=1` и `CAREERPILOT_SKIP_OPERA=1`
  (только для изолированных тестов; по умолчанию 0 — поведение production не изменилось).
- Тесты: пустое значение env задокументировано как эквивалент default (недостижимо как
  «пустой MCP_PORT»); невалидные значения (`abc`, `0`, `70000`) → FATAL без lsof-ошибки;
  default :8933 в status; отказ kill постороннего слушателя (слушатель жив); stop
  подтверждённого MCP на изолированном порту (production :8933 не тронут).
- Результаты: `scripts/test_careerpilot_sh.py` **9 passed**; regression **285 passed,
  10 skipped, 0 failed**; production MCP/cron/Opera после прогонов в исходном состоянии.
