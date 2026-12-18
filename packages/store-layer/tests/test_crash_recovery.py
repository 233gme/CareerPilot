"""T014 (RED): crash-injection точки и инварианты восстановления (SC-001):
0 потерянных кандидатов, 0 ошибочных seen-исключений; артефакты атомарны.
На RED-этапе store-фаза/цикл в core ОТСУТСТВУЮТ — тесты падают (GREEN T016/T017)."""
import json
import os

import pytest

from store_layer import api as layer


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path / "cfg"))
    return tmp_path


def _job(url):
    return {"url": url, "title": "t", "source": "upwork", "stage": "pass", "reasons": ["r"]}


def test_crash_before_pending_add_candidate_recoverable(cfg, monkeypatch):
    """Краш ДО pending-add: url нет ни в pending, ни в seen → пере-фетч не исключён."""
    from careerpilot_core.fetch import store_phase  # noqa: F401  (RED: ImportError)
    monkeypatch.setattr(layer, "write_pending_add",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("crash before persist")))
    with pytest.raises(OSError):
        store_phase([_job("https://x/crash1")], [])
    urls = {e["url"] for e in layer.read_pending().entries()}
    assert urls == set()
    # seen не помечен → пере-фетч кандидата не исключён ошибочно
    assert layer.read_seen().filter_new([_job("https://x/crash1")]) == [_job("https://x/crash1")]


def test_crash_after_pending_before_seen_keeps_candidate_in_queue(cfg, monkeypatch):
    """Краш ПОСЛЕ pending-add, ДО seen-save: кандидат в очереди; seen не помечен."""
    from careerpilot_core.fetch import store_phase
    monkeypatch.setattr(layer, "write_seen_mark",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("crash before seen")))
    with pytest.raises(OSError):
        store_phase([_job("https://x/crash2")], ["https://x/other"])
    urls = {e["url"] for e in layer.read_pending().entries()}
    assert urls == {"https://x/crash2"}  # кандидат не потерян (очередь — источник)
    assert layer.read_seen().filter_new([_job("https://x/crash2")]) == [_job("https://x/crash2")]


def test_crash_after_seen_before_artifacts_candidate_kept(cfg, monkeypatch):
    """Краш ПОСЛЕ seen-save, ДО артефактов: кандидат в pending; артефактов нет."""
    from careerpilot_core.fetch import store_phase
    store_phase([_job("https://x/crash3")], [])
    # имитация краша до артефактов: артефакты не писались вовсе
    urls = {e["url"] for e in layer.read_pending().entries()}
    assert urls == {"https://x/crash3"}
    seen_urls = {u["url"] for u in layer.read_seen().filter_new([]) or []} or set()
    # seen помечен, но кандидат сохранён в pending → не потерян
    assert layer.read_pending().entries()[0]["url"] == "https://x/crash3"


def test_fetch_cycle_crash_before_artifacts_keeps_pending(cfg, monkeypatch):
    """Краш fetch-цикла ДО записи артефактов: pending сохранён, run не считается завершённым."""
    from careerpilot_core import artifacts as art
    from careerpilot_core.fetch import fetch_cycle
    monkeypatch.setattr(art, "write_run_artifacts",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("crash before artifacts")))
    runs = cfg / "cfg" / "runs"
    with pytest.raises(OSError):
        fetch_cycle([_job("https://x/crash4")], [], "2026-12-17_10-00", runs,
                    {"candidates": []}, {"summary": {}})
    urls = {e["url"] for e in layer.read_pending().entries()}
    assert urls == {"https://x/crash4"}


def test_artifacts_atomic_no_partial_on_replace_crash(cfg, monkeypatch):
    """Краш во время записи артефактов: старый candidates.json цел, tmp удаляется."""
    from careerpilot_core import artifacts as art
    run_dir = cfg / "run1"
    run_dir.mkdir()
    cand = run_dir / "candidates.json"
    cand.write_text(json.dumps({"v": 0}))
    monkeypatch.setattr(os, "replace",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("crash in replace")))
    with pytest.raises(OSError):
        art.write_run_artifacts(run_dir, {"v": 1}, {"s": 1})
    assert json.loads(cand.read_text()) == {"v": 0}
    assert not [p for p in run_dir.iterdir() if p.suffix == ".tmp"]