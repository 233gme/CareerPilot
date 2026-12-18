"""Lock-протокол (контракт `contracts/lock-protocol.md`).

Правила:
- Порядок захвата: global (`runs/.sweep.lock`) → per-run (`runs/.locks/<run>.lock`); per-run всегда NB.
- Per-run lock-файлы НЕ удаляются никогда (иначе unlink→новый inode ломает сериализацию).
- ENOENT по per-run трактуется только под global lock (владелец-проверка в core, не здесь).
- flock EX: блокирующий режим только для global; per-run — LOCK_NB (занят → отказ, без ожидания).
- Освобождение при close()/exit контекста и при смерти процесса (kill -9) — семантика ядра.
"""
import contextlib
import fcntl
import os
import threading
from pathlib import Path

from filtering.config import resolve_config_dir

# Reentrancy global lock: ownership учёт THREAD-LOCAL (разные потоки не считают
# lock захваченным чужим потоком); глубина владения на поток и путь lock-файла.
_ownership = threading.local()


def _owned() -> dict:
    d = getattr(_ownership, "paths", None)
    if d is None:
        d = {}
        _ownership.paths = d
    return d


def _runs_root(runs_root=None) -> Path:
    return Path(runs_root) if runs_root is not None else resolve_config_dir() / "runs"


@contextlib.contextmanager
def global_lock(runs_root=None):
    """Глобальная блокировка sweep/report-цикла (EX, блокирующая), REENTRANT в потоке.

    Вложенный вход того же процесса и потока НЕ повторяет flock (счётчик глубины);
    реальный fd с flock(LOCK_EX) освобождается только при выходе из внешнего
    контекста. Другой поток или процесс видит lock занятым и блокируется как прежде
    (ownership thread-local). Публичная сигнатура не изменена.
    """
    root = _runs_root(runs_root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / ".sweep.lock"
    key = str(path)
    owned = _owned()
    if owned.get(key):
        owned[key] += 1
        try:
            yield
        finally:
            owned[key] -= 1
        return
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
    except BaseException:
        os.close(fd)
        raise
    owned[key] = 1
    try:
        yield fd
    finally:
        left = owned.get(key, 1) - 1
        if left > 0:
            owned[key] = left
        else:
            owned.pop(key, None)
            os.close(fd)


@contextlib.contextmanager
def per_run_lock(run_name, runs_root=None, blocking=False):
    """Per-run lock-файл `runs/.locks/<run_name>.lock`; NB по умолчанию.

    Файл создаётся при первом использовании и НЕ удаляется.
    Занятый per-run lock (NB) → BlockingIOError (OSError) у вызывающего.
    """
    root = _runs_root(runs_root)
    lock_dir = root / ".locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    path = lock_dir / f"{run_name}.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        mode = fcntl.LOCK_EX if blocking else (fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, mode)
        yield fd
    finally:
        os.close(fd)