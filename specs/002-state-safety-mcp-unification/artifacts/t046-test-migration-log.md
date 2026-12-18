# T046 — Лог переноса тестового покрытия legacy MCP в адаптеры (2026-12-17)

СТАТУС: **УСПЕШЕН** — уникальное покрытие перенесено; regression green; legacy-пакеты сохранены.
T046 отмечена `[X]`; зависимость T042 от T046 выполнена (разблокировка — по отдельному разрешению).

## Таблица соответствия (legacy → новый тест → функция → покрытие)
| Legacy-тест | Новый тест | Проверяемая функция | Покрытие |
|---|---|---|---|
| upwork-mcp/tests/test_browser.py | adapter-upwork/tests/test_browser.py | UpworkBrowser (profile dir, launch/nav/close, CDP skip) | — |
| upwork-mcp/tests/test_budget.py | adapter-upwork/tests/test_budget.py | `parse_budget`, `parse_spendings`, `parse_proposals_tier` | **D5/D6** |
| upwork-mcp/tests/test_tools.py | adapter-upwork/tests/test_tools.py | валидация `JobSearchParams`/`JobDetailsParams`/`ProposalsParams`/`MessagesParams`/`ContractsParams` | — |
| upwork-mcp/tests/test_wwr_rss.py | adapter-upwork/tests/test_wwr_rss.py | `_parse_wwr` (region/location/category/limit, HTML-strip), RFC822 pubDate | **D4** |
| upwork-mcp/tests/conftest.py | adapter-upwork/tests/conftest.py | browser-фикстура (UpworkBrowser адаптера) | — |
| linkedin-mcp/tests/test_parse.py | adapter-linkedin/tests/test_parse.py | `_parse_html` guest-API карточки (country/slug/dedup/legacy info card) | **D1** |
| linkedin-mcp/tests/test_jobs.py | adapter-linkedin/tests/test_jobs.py | `_parse_html` mock HTML (print-отчёт → эквивалентные assert'ы) | — |
| linkedin-mcp/tests/test_details_parse.py | adapter-linkedin/tests/test_details_parse.py | `parse_details_html` (obfuscated classes, anchors, no-description, minimal) | — |

Уникальные проверки сохранены дословно (fields/asserts/edge-cases); фиктивных реализаций не
создавалось; production-код адаптеров не изменялся.

## Скриптовые тесты (обновлены под архитектуру после удаления legacy)
- `scripts/test_run_e2e_shim.py`: import-block-тест дополнен пост-T042-веткой (чистый импорт
  адаптеров без блокировки при отсутствии legacy-каталогов); grep-тест по src адаптеров
  помечен как валидный до и после удаления.
- `scripts/test_store_layer_centralization.py`: `test_legacy_scope_known_or_absent_post_t042` —
  до T042 ожидает KNOWN-LEGACY-обходы; после T042 ожидает пустой legacy-scope; CORE-контроль
  обходов Store Layer не ослаблен (отдельный строгий тест).
- Паритет-тесты (`test_parity.py`, `test_parity_linkedin.py`) и shim-тест
  (`test_no_old_mcp_import.py::test_old_mcp_packages_still_importable_via_shims`) получили
  skipif-условия по импортируемости legacy-пакетов (паритет подтверждён в T024/T025; после
  исключения legacy из workspace сравнение со старым сервером невозможно и корректно пропускается).

## Workspace-конфигурация (корневой pyproject.toml)
Удалены ставшие неактуальными после T042 ссылки: dependencies `upwork-mcp`/`linkedin-mcp`;
members `packages/upwork-mcp`/`packages/linkedin-mcp`; sources `upwork-mcp`/`linkedin-mcp`;
testpaths `packages/upwork-mcp/tests`/`packages/linkedin-mcp/tests`. Сами legacy-пакеты НЕ
удалялись (каталоги на диске сохранены до T042).

## Результаты тестирования
- Baseline до T046: **282 passed, 4 skipped, 1 warning**.
- После T046: adapter-tests **45 passed, 6 skipped**; scripts-тесты **8 passed**;
  полный regression **276 passed, 10 skipped, 1 warning** (0 failed).
- Сходимость дельты: −6 passed / +6 skipped = 5 parity-тестов + 1 shim-тест перешли в skip
  (legacy исключён из workspace); перенесённые 34 legacy-теста (31 passed + 3 CDP-skip) теперь
  живут в adapter-tests с тем же составом passed/skipped.
- D1/D4/D5/D6 подтверждены: `test_parse.py` (D1), `test_wwr_rss.py` (D4), `test_budget.py` (D5/D6).
- Новые тесты не импортируют `upwork_mcp`/`linkedin_mcp` (прямых импортов нет; только
  find_spec-гарды в skipif).

## Оставшиеся ссылки на legacy-пакеты
- Каталоги `packages/upwork-mcp/`, `packages/linkedin-mcp/` на диске (до T042).
- Ссылки в текстах тестов только как строки блоков/find_spec-гардов (не импорты).
- Исторические упоминания в спеках/артефактах (документы, не код).

## Production-состояние
Production MCP :8933 продолжает LISTEN (PID 23392); cron `90a786702564` `[active]`;
production state не изменялся; fetch/scoring/report не выполнялись.

## Git diff summary
Изменены: `pyproject.toml`, `uv.lock`, `scripts/test_run_e2e_shim.py`,
`scripts/test_store_layer_centralization.py`, `packages/adapter-upwork/tests/{test_parity.py,
test_no_old_mcp_import.py}`, `packages/adapter-linkedin/tests/test_parity_linkedin.py`;
новые: `packages/adapter-upwork/tests/{conftest.py,test_browser.py,test_budget.py,test_tools.py,
test_wwr_rss.py}`, `packages/adapter-linkedin/tests/{test_parse.py,test_jobs.py,
test_details_parse.py}`. Commit/push не выполнялись.