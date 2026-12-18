# T042 — Лог удаления legacy MCP-пакетов (2026-12-17)

СТАТУС: **УСПЕШЕН** — `packages/upwork-mcp/` и `packages/linkedin-mcp/` удалены; все критерии
выполнены; T042 отмечена `[X]`.

## Предварительные проверки (до удаления)
- T046 `[X]` подтверждён; тесты адаптеров green (45 passed / 6 skipped); baseline Git: 41 запись
  (`/tmp/t042_git_before.txt`).
- Production MCP 127.0.0.1:8933 — LISTEN (PID 23392); cron `90a786702564` — `[active]`;
  порты :8931/:8932 свободны; старые процессы отсутствуют.
- Оставшиеся ссылки на legacy проверены до удаления: живых импортов в коде/тестах/pyproject нет
  (после T046); в `uv.lock` записей legacy 0; оставались только устаревшие текстовые ссылки
  (сообщения логина, docstrings) и документация.

## Удаление
- Удалены только каталоги: `packages/upwork-mcp/`, `packages/linkedin-mcp/` (включая их тесты —
  покрытие перенесено в T046) и их `__pycache__`/`egg-info`.
- Обновлены устаревшие ссылки, непосредственно связанные с существованием legacy-пакетов:
  - `adapter-upwork/src/adapter_upwork/auth.py:46` — сообщение логина без `uvx upwork-mcp --login`;
  - `adapter-upwork/src/adapter_upwork/browser/auth.py:98` — то же в print;
  - `adapter-upwork/src/adapter_upwork/platform.py:7` и
    `adapter-linkedin/src/adapter_linkedin/platform.py:4` — docstrings «удалён в T042».
- НЕ удалены и НЕ изменены: остальные пакеты; профиль-путь `~/.upwork-mcp/opera-profile`
  (это имя каталога пользовательского профиля браузера, не ссылка на пакет — изменение
  перенесло бы сессии Upwork); проверки CORE/Store Layer/архитектурные тесты не ослаблены.

## Оставшиеся ссылки на legacy (допустимые)
- Документация: `README.md`, `IDEA.md`, `SKILLS.md` и исторические упоминания в
  `specs/001-*`, `specs/002-*` артефактах — синхронизация документации относится к T044
  (PROPOSED DIFF), в T042 не тронута по ограничению.
- Строки-гарды в тестах (`find_spec`, import-block, LEGACY-scope paths в
  `scripts/test_store_layer_centralization.py`) — это проверки на отсутствие legacy, не ссылки.

## Проверки после удаления
- Поиск импортов/ссылок `upwork_mcp`/`linkedin_mcp` в `packages/*/src`, `scripts/*.py`,
  `pyproject.toml`: живых ссылок нет (grep пуст после исключения гардов).
- Workspace: `uv sync` успешен (51 пакет); `uv.lock` очищен от legacy-записей (diff lock:
  −1790 строк legacy-конфигурации).
- Тесты адаптеров: **45 passed, 6 skipped**; скриптовые архитектурные тесты: **8 passed**.
- Полная regression: **276 passed, 10 skipped, 0 failed** — идентично результату T046
  (изменение количества тестов отсутствует: legacy-тесты были исключены из testpaths ещё в T046,
  их покрытие живёт в адаптерах; удаление каталогов состав тестов не меняет).
- Unified MCP readiness (production, без перезапуска): `initialize` ok на :8933;
  `list_tools()` = **19 инструментов**, имена == контракт один-в-один.
- Production до/после: MCP :8933 LISTEN (PID 23392) до и после; cron `[active]` до и после;
  старые процессы отсутствуют; production state и данные Obsidian не изменялись;
  fetch/scoring/report не выполнялись; Hermes config не изменялся.

## Git diff summary
- `git diff --stat`: 42 файла изменено, 604 insertions(+), 6391 deletions(-) (основное — удаление
  legacy-каталогов и очистка `uv.lock`); `git status --short`: 54 записи (baseline 41 + удаления
  legacy-файлов и новые артефакты/тесты T046).
- Commit/push не выполнялись.