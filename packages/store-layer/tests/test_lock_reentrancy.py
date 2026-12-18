"""Reentrancy global lock: вложенный вход того же потока, глубина владения,
освобождение flock только на внешнем выходе, ожидания других потоков/процессов,
без утечки при исключении. Публичная сигнатура global_lock не изменена."""
import subprocess
import sys
import threading
import time

from store_layer.locks import global_lock


def test_nested_same_thread_does_not_block(tmp_path):
    runs = tmp_path / "runs"
    result = {}

    def inner():
        try:
            with global_lock(runs_root=runs):
                with global_lock(runs_root=runs):
                    result["ok"] = True
        except BaseException as exc:  # noqa: BLE001
            result["err"] = exc

    t = threading.Thread(target=inner, daemon=True)
    t.start()
    t.join(3)
    assert not t.is_alive(), "nested global_lock deadlocked (no reentrancy)"
    assert result.get("ok") is True, result


def test_nested_exception_does_not_leak(tmp_path):
    runs = tmp_path / "runs"

    def inner():
        try:
            with global_lock(runs_root=runs):
                with global_lock(runs_root=runs):
                    raise ValueError("boom")
        except ValueError:
            pass

    t = threading.Thread(target=inner, daemon=True)
    t.start()
    t.join(3)
    assert not t.is_alive(), "nested exception deadlocked or leaked"

    done = {}

    def other():
        with global_lock(runs_root=runs):
            done["entered"] = True

    t2 = threading.Thread(target=other, daemon=True)
    t2.start()
    t2.join(3)
    assert not t2.is_alive() and done.get("entered") is True, "lock leaked after nested exception"


def test_other_thread_waits_for_release(tmp_path):
    runs = tmp_path / "runs"
    release = threading.Event()
    entered = threading.Event()
    got = threading.Event()

    def holder():
        with global_lock(runs_root=runs):
            entered.set()
            release.wait(5)

    def waiter():
        with global_lock(runs_root=runs):
            got.set()

    th = threading.Thread(target=holder, daemon=True)
    th.start()
    assert entered.wait(3)
    tw = threading.Thread(target=waiter, daemon=True)
    tw.start()
    assert not got.wait(0.5), "second thread entered while lock held"
    release.set()
    th.join(3)
    assert got.wait(3), "second thread did not enter after release"


def test_other_process_cannot_enter_until_release(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    code = (
        "import sys\n"
        "from store_layer.locks import global_lock\n"
        f"runs = {str(runs)!r}\n"
        "with global_lock(runs_root=runs):\n"
        "    print('ACQUIRED', flush=True)\n"
    )
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    with global_lock(runs_root=runs):
        time.sleep(1.0)
        assert child.poll() is None, "child process acquired lock while parent held it"
    out, _ = child.communicate(timeout=10)
    assert "ACQUIRED" in out
    assert child.returncode == 0