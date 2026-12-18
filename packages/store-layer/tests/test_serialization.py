"""T013 (RED): интеграционная сериализация store-фазы в ДВУХ ПРОЦЕССАХ (SC-002).
A держит global lock и выполняет store-фазу; B пытается начать свою store-фазу и
блокируется до освобождения; итог эквивалентен последовательному; lost update нет.
На RED-этапе store-фаза в core ОТСУТСТВУЕТ — тесты падают (GREEN T016)."""
import json
import subprocess
import sys
import time
from pathlib import Path

CHILD_A = """
import time
from store_layer.locks import global_lock
from careerpilot_core.fetch import store_phase
import os
os.environ["CAREERPILOT_CONFIG_DIR"] = ROOT
jobs = [{"url": "https://x/a1", "title": "a1", "source": "upwork", "stage": "pass", "reasons": ["r"]},
        {"url": "https://x/a2", "title": "a2", "source": "upwork", "stage": "pass", "reasons": ["r"]}]
with global_lock():
    store_phase(jobs, [])
    time.sleep(0.7)  # удержание global lock, пока B пытается войти
    print("A_END", time.time(), flush=True)
"""

CHILD_B = """
import time
from careerpilot_core.fetch import store_phase
import os
os.environ["CAREERPILOT_CONFIG_DIR"] = ROOT
jobs = [{"url": "https://x/b1", "title": "b1", "source": "linkedin", "stage": "pass", "reasons": ["r"]}]
start = time.time()
store_phase(jobs, [])
print("B_START", start, flush=True)
print("B_END", time.time(), flush=True)
"""


def _run(code, root):
    src = code.replace("ROOT", repr(str(root)))
    return subprocess.run([sys.executable, "-c", src], capture_output=True, text=True, timeout=60)


def test_two_processes_serialized_no_lost_update(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    pa = subprocess.Popen([sys.executable, "-c", CHILD_A.replace("ROOT", repr(str(cfg)))],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.3)  # A удерживает lock
    pb = subprocess.Popen([sys.executable, "-c", CHILD_B.replace("ROOT", repr(str(cfg)))],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out_a, err_a = pa.communicate(timeout=60)
    out_b, err_b = pb.communicate(timeout=60)
    assert pa.returncode == 0, err_a
    assert pb.returncode == 0, err_b
    assert "A_END" in out_a
    a_end = float(out_a.split("A_END")[1].split()[0])
    b_times = [float(x) for x in out_b.split() if x.replace(".", "", 1).isdigit()]
    b_end = b_times[-1]
    assert out_b.index("B_START") < out_b.index("B_END")
    assert b_end >= a_end, "B не дождался освобождения global lock (нет сериализации)"
    # итоговое состояние эквивалентно последовательному: все 3 job в pending
    pend = json.loads((cfg / "pending.json").read_text())
    urls = {e["url"] for e in pend["entries"]}
    assert urls == {"https://x/a1", "https://x/a2", "https://x/b1"}  # lost update отсутствует


def test_store_phase_exists_and_serializes_within_process(tmp_path, monkeypatch):
    """Прямой вызов store-фазы под уже захваченным global lock (reentrancy T008-fix)."""
    from store_layer import api as layer
    from store_layer.locks import global_lock
    from careerpilot_core.fetch import store_phase

    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path))
    jobs = [{"url": "https://x/c1", "title": "c1", "source": "upwork", "stage": "pass", "reasons": []}]
    with global_lock():
        store_phase(jobs, [])  # вложенный вход — не блокируется, не дублирует flock
    urls = {e["url"] for e in layer.read_pending().entries()}
    assert urls == {"https://x/c1"}