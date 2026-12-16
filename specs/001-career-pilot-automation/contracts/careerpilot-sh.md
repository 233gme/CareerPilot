# Contract: careerpilot.sh (unified stack control)

**File**: `scripts/careerpilot.sh` | **Type**: shell CLI (`./scripts/careerpilot.sh <cmd>`)

## Commands

| Command | Effect |
|---------|--------|
| `start` | ensure Opera CDP :9222 (`ensure_opera.py`, идемпотентно); start MCP servers :8931/:8932 if down (nohup, logs в TMPDIR); `hermes cron resume 90a786702564`; печатает итоговый status |
| `stop` | `hermes cron pause 90a786702564`; pkill MCP-серверов; quit Opera (osascript quit → fallback pkill -x Opera) |
| `status` | печатает состояние слоёв: opera-cdp UP/DOWN, upwork-mcp UP/DOWN, linkedin-mcp UP/DOWN, cron active/paused |

## Semantics

- Идемпотентен: повторный start не дублирует процессы (проверка портов/CDP); stop при незапущенных слоях не ошибается.
- Stop гасит всё, включая браузер и расписание (решение пользователя 2026-12-15).
- Ручной прогон (run_e2e) не зависит от этой команды (FR-011, US1/AC4).

## Layers checked

1. Browser/CDP :9222; 2. upwork-mcp :8931; 3. linkedin-mcp :8932 (standalone `packages/linkedin-mcp/src/server.py`, порт зашит); 4. cron-джоба `90a786702564`.