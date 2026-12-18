# T045 — финальная verification (2026-12-18): лог

Вердикт: **READY TO CLOSE** (все обязательные критерии подтверждены; статус T045 в
tasks.md остаётся `[ ]` до отдельного подтверждения пользователя).

## Quickstart 1–8 (повторены после исправлений F1/F2; изолированное окружение)

| # | Сценарий | Результат | Доказательство |
|---|---|---|---|
| 1 | Базовый suite (регресс) | PASS | `uv run pytest -q`: 336 passed / 15 skipped / 0 failed, rc 0. Рост skips 10→15 — environment-dependent browser/CDP-тесты при выключенной Opera; 0 failed |
| 2 | Защита оценок при prune (SC-003) | PASS | `packages/filtering/tests/test_scores.py` в общем прогоне S2–S6 (52 passed, rc 0) |
| 3 | Двухпроцессный contention (SC-002) | PASS | `packages/store-layer/tests/test_lock_semantics.py` (в 52 passed) |
| 4 | Crash-injection (SC-001/SC-007) | PASS | `packages/store-layer/tests/test_crash_recovery.py` (в 52 passed) |
| 5 | Карантин и ротация (SC-005/009/010) | PASS | `scripts/test_runs_lifecycle.py`, `packages/store-layer/tests/test_audit_events.py` (в 52 passed) |
| 6 | Recovery sweep (SC-004) | PASS | `scripts/test_run_e2e_report.py`, `scripts/test_runs_lifecycle.py` (в 52 passed) |
| 7 | Паритет MCP (SC-006/SC-007) | PASS | `packages/careerpilot-mcp/tests/test_tools_parity.py`: 4 passed; live-проверка: изолированный сервер `--port 8957`, `CAREERPILOT_CONFIG_DIR=<scratch>`; tools/list = 19 имён == контракт (`contracts/mcp-tools.md`); вызовы `upwork_filter_jobs`/`linkedin_filter_job` на фикстурах эквивалентны прямым вызовам адаптеров; в конфиге нет store-файлов (только 5 MD); сервер (собственный процесс) завершён |
| 8 | Миграционный гейт (SC-008/FR-012) | PASS | inventory: `scripts/test_store_layer_centralization.py` 3 passed (0 точек записи вне store-layer); probe-замена подтверждена в коде (`careerpilot.sh`: readiness HTTP `/mcp` единого MCP, ссылок на 8931/8932 нет); старые MCP остановлены + cron `[paused]` (read-only); порты 8931/8932 свободны; Hermes-совместимость (T035) и репетиция rollback (T036) — повтор ранее подтверждённых логов (исходники не менялись); переключение выполнено в T038 |

## Хеши

Тестовая конфигурация (изолированная, `CAREERPILOT_CONFIG_DIR=/@@@/@@@/@@@/.hermes/cache/scratch/t045-final-cfg`;
способ определения: каталог создаётся для S7 live-проверки из точных копий канонических MD
(`packages/filtering/tests/fixtures.py`); команда: `shasum -a 256 <cfg>/Filters/*.md <cfg>/MATCH_FILTER.md`):

- Filters/UPWORK.md `31b79cc4cced5764225b881e0936d210eaf657ade9c572e726056fac58bb7141`
- Filters/LINKEDIN.md `95a4fec72c0e2141ee3726b516b3d573ee58111cd465f8ef8975f08c59f715b6`
- Filters/REMOTEOK.md `e6d2905c098ba8e46bf89980d8915119e73f7d7c83eb03d621a7959ad92c216a`
- Filters/WE_WORK_REMOTELY.md `165a1813781d4b62f6e74b47809eca7dae6ad1b36582d03e1a13874da2f90c85`
- MATCH_FILTER.md `f5846aef41e549fe927e2b0f5eb9c187851346ed43a3c1d931e18417dfc5f3ab`

Production state-файлы (materialized, не dataless; хеширование read-only, содержимое не раскрывается):

- pending.json `ab2d5f5a1afca66977a8ac533388e82be8639a69166cb96219986b591fd5468b`
- scores.json `c4560bd174389b3f7f60c117ae4e32d18aa3ea8e9fe436401bb5d59983230e09`
- dead_urls.json `94b8d2a6241758f75ee0c7956fc4bbca5c7f4101042bc1594395c2699b798e30`
- resolved.json `35346824bdedf97acaf5e9f7f830fe06fa97972fe2c8266f45240bcccf04bac6`

Наблюдение: хеши отличаются от baseline T001 — файлы изменены 2026-12-17 14:13–14:14
(внешнее изменение, вне scope T045; fetch/scoring/report в этом раунде не выполнялись).

Hermes config sha256 (read-only): `d595d326f301d760af1af3942f74721822697e6a5c7b4fe816266e9c289a9e84`;
отличается от значения, зафиксированного в прежних раундах (`b8a6bcae…`) — изменение
произошло вне scope этого раунда; в этом раунде конфиг не изменялся; секция модели
соответствует ранее подтверждённой (default Qwen4-35B-A3B-UD-IQ4_XS, provider llamacpp,
base_url :18434, fallback-моделей нет).

## Зависимость T045 → T044

tasks.md строка 145: «Зависимости: T043, T044»; T043 `[X]`, T044 `[X]` — зависимость
формально закрыта отметкой T044; формулировки критериев и зависимость не изменялись.

## Остальные критерии

- regression: 336/15/0, rc 0 (новый прогон этого раунда);
- lifecycle/MCP-safety/ownership: `scripts/test_careerpilot_sh.py` + `scripts/test_ensure_opera.py`: 68 passed / 2 skipped, rc 0;
- privacy: checker rc 0; gate 4 passed rc 0;
- bash -n (4 shell-скрипта): rc 0; py_compile (proc_check, ensure_opera, server): rc 0;
- process ownership / fail-closed: покрыты targeted-набором (ownership record, lstart, LISTEN, exe, argv, отказ rc 1);
- ссылки на legacy-пакеты в коде/скриптах отсутствуют (совпадения только в тестах-assert на отсутствие);
- документация ↔ реализация: README/SKILLS используют `scripts/lifecycle.sh down opera`; `lifecycle.conf COMPONENTS="opera cron"`; `careerpilot.sh` — unified MCP :8933; IDEA §9 строки A/B соответствуют фактическому состоянию production на момент проверки.

## Ограничения

- 5 browser/CDP-тестов skipped (Opera выключена) — environment-dependent skip; live fetch с браузером не выполнялся (S7-parity использовал изолированный MCP и фикстуры);
- Hermes-совместимость и репетиция rollback переиспользованы из логов T035/T036 (исходники с тех пор не менялись);
- production MCP и Opera на момент проверки не запущены (внешнее состояние); хеши production state и Hermes config отличаются от прежних записей (внешние изменения).