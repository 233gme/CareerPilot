# Contract: Shared Store Layer API

Пакет `packages/store-layer` — единая точка чтения/записи общих хранилищ (FR-010). Форматы state-файлов не изменяются.

## Контекст сериализации

- `global_lock()` — контекст-менеджер захвата `runs/.sweep.lock` (flock EX, NB-политика захвата вне; внутри — блокирующее ожидание не допускается: повторный захват из того же процесса запрещён).
- Правило rev.13: **загрузка и сохранение каждого store'а выполняются внутри одного удержания global lock** (`with global_lock(): s = FreshStore(); ...; s.save()`); загрузка store'а ВНЕ lock запрещена (стale-overwrite закрыт).
- Порядок мутаций fetch-фазы: pending-записи (пер-активный save) → seen mark_seen+save → (после освобождения global) per-run lock → артефакты.

## Публичный API (предложение реализации)

- `load_pending() -> PendingStore` / `save_pending(store)` — fresh-load и save под lock.
- `load_scores() / save_scores(store)`; `load_seen() / save_seen(store)`; `load_resolved() / save_resolved(store)`.
- `append_audit_event(run_dir, urls, reasons) -> bool` — идемпотентная per-run запись аудит-события в `resolved.json` (FR-013): дедуп-ключ `(run_dir, url)`; повторный вызов с теми же параметрами не создаёт дублей; возвращает подтверждение записи; при неудаче — False (прогон остаётся в карантине).
- `atomic_write_json(path, payload)` — tmp+`os.replace` (используется store-layer и core для артефактов прогона, включая `candidates.json` — D9).
- `active_url_guard(url) -> bool` — URL присутствует в active pending ∪ неразрешённом журнале (используется prune-защитой FR-001/002).

## Инварианты

- Нет публичных методов записи, обходящих `global_lock()`; прямые записи из адаптеров/MCP-сервера исключены (проверяется статически и тестом, SC-007).
- Атомарность каждого файла; атомарность пары store'ов НЕ предполагается (crash-модель спеки FR-007).
- Чтение store'ов вне lock разрешено только read-only-диагностике без мутаций.