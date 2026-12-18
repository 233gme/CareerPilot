# Contract: Lock и Marker Protocol (runs/)

Реализует принятые решения аудита rev.10–13 и FR-004/FR-005/FR-006/FR-007.

## Блокировки

- Файлы: global `runs/.sweep.lock`; per-run `runs/.locks/<N>.lock` (каталог `.locks` изолирует lock-файлы от run-каталогов).
- Примитив: `fcntl.flock(LOCK_EX | LOCK_NB)`; захват per-run всегда NB (неблокирующий): занят → процесс освобождает global и уходит в retry (`-rN`), deadlock исключён (acyclic wait graph: global → per-run, per-run никогда не удерживает global).
- Per-run lock-файлы **не удаляются никогда** (стабильный inode; rev.10).
- ENOENT по per-run lock трактуется как «владельца нет» **только** под удержанием global lock (rev.11); вне global lock ENOENT не интерпретируется.
- Legacy-каталог без per-run lock оформляется lock-файлом под global lock (`openat O_CREAT` → flock EX NB).
- Переход с legacy — детерминированный операционный гейт (cron paused + pgrep/lsof пусты + подтверждение оператора + новый код на диске); time-based guard не используется.

## Фазы Fetch (rev.12/13)

- P1 сеть — без лока; P2 имя каталога — без лока; P5 обновление store'ов — **под global lock** (fresh-load → мутации → save), выполняется ДО создания каталога; P3 резервирование per-run NB; P4 артефакты (атомарно) + stamp — под per-run lock; global не удерживается во время per-run.
- Краш в любой точке: восстановимость по FR-007 (pending — источник очереди; пере-фетч для unseen; карантин для неполных артефактов).

## Маркеры

- `.fetch_complete`: token-stamp с отпечатком `{st_dev, st_ino, st_size, st_mtime_ns}` `candidates.json`; пишется после атомарной записи артефактов; недействителен при несовпадении отпечатка (минутная коллизия учтена).
- `.recovered`: пишется sweep'ом под global lock после потребления кандидатов; содержит отпечаток обработанного `candidates.json`; повторный sweep идемпотентен (guard'ы pending ∪ журнал, включая архивы).
- Ротация (KEEP=7 суток, timestamp имени): удаляет только `swept` (действительный `.recovered`) старше KEEP; карантинные/немаркированные не удаляются ротацией.

## Карантин (FR-005)

- Проверка удаления при каждом цикле report под global lock; pre-delete-проверки (a)–(e); для hard-skip-only прогонов — дополнительно подтверждённое аудит-событие (FR-013) перед удалением; при провале — сохранение и перепроверка, без ручного вмешательства.