"""T008: базовая семантика flock (contracts/lock-protocol.md): EX/NB, освобождение при close и при kill -9,
lock-файлы никогда не удаляются. Интеграционная сериализация операций — T020."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from store_layer.locks import global_lock, per_run_lock


def _nb_flock(path: Path) -> int:
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    import fcntl
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return fd


def test_ex_nb_contention_same_process(tmp_path):
    import fcntl
    path = tmp_path / "x.lock"
    fd1 = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    fcntl.flock(fd1, fcntl.LOCK_EX)
    fd2 = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    with pytest.raises(OSError):  # BlockingIOError подмногокласс OSError
        fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.close(fd1)
    fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)  # после освобождения succeeds
    os.close(fd2)


def test_per_run_nb_blocks_and_file_never_unlinked(tmp_path):
    runs = tmp_path / "runs"
    with per_run_lock("2026-12-17_10-00", runs_root=runs, blocking=False):
        lock_file = runs / ".locks" / "2026-12-17_10-00.lock"
        assert lock_file.exists()
        fd2 = os.open(lock_file, os.O_CREAT | os.O_RDWR, 0o644)
        import fcntl
        with pytest.raises(OSError):
            fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.close(fd2)
    # контракт: per-run lock-файл НЕ удаляется никогда
    assert lock_file.exists()


def test_global_lock_blocks_second_holder(tmp_path):
    runs = tmp_path / "runs"
    with global_lock(runs_root=runs):
        fd2 = os.open(runs / ".sweep.lock", os.O_CREAT | os.O_RDWR, 0o644)
        import fcntl
        with pytest.raises(OSError):
            fcntl.flock(fd2, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.close(fd2)


def test_lock_released_on_kill9(tmp_path):
    runs = tmp_path / "runs"
    (runs / ".locks").mkdir(parents=True, exist_ok=True)
    lock_file = runs / ".locks" / "k.lock"
    code = (
        "import os, fcntl, time;"
        f"fd=os.open({str(lock_file)!r}, os.O_CREAT|os.O_RDWR, 0o644);"
        "fcntl.flock(fd, fcntl.LOCK_EX);"
        "time.sleep(30)"
    )
    child = subprocess.Popen([sys.executable, "-c", code])
    time.sleep(1.0)
    with pytest.raises(OSError):
        _nb_flock(lock_file)
    child.send_signal(signal.SIGKILL)
    child.wait(timeout=10)
    fd = _nb_flock(lock_file)  # после kill -9 блокировка освобождена ядром
    os.close(fd)