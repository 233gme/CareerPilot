"""T019 (RED): жизненный цикл runs/: ротация удаляет только swept старше KEEP=7;
немаркированные/карантинные ротацией не удаляются; карантин >7 суток удаляется только
после pre-delete-проверок (a)-(e) и подтверждённого аудит-события для hard-skip-only;
при провале — сохранение + перепроверка каждый цикл, без ручного вмешательства
(data-model.md → RunDirectory.*, QuarantineRun.*; FR-004/FR-005)."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from careerpilot_core import artifacts as art
from careerpilot_core import quarantine, rotation
from store_layer import api as layer


# Детерминированное «сейчас»: имена прогонов и возраст считаются от фиксированного NOW,
# иначе тесты зависят от UTC-времени суток (граница суток меняла age на 1 день).
NOW = datetime(2026, 12, 17, 23, 0, tzinfo=timezone.utc)


def _name(days_ago: int, hm: str = "10-00") -> str:
    d = NOW - timedelta(days=days_ago)
    return d.strftime("%Y-%m-%d") + "_" + hm


def _seed_run(runs: Path, name: str, candidates=None, swept: bool = False) -> Path:
    rd = runs / name
    art.write_run_artifacts(rd, {"candidates": candidates or []}, {"s": 1})
    if swept:
        (rd / ".recovered").write_text(json.dumps(
            {"type": "recovered", "fingerprint": art._fingerprint(rd / "candidates.json")}))
    return rd


@pytest.fixture()
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(tmp_path / "cfg"))
    r = tmp_path / "cfg" / "runs"
    r.mkdir(parents=True)
    return r


def test_rotation_deletes_only_swept_older_than_keep(runs):
    old_swept = _seed_run(runs, _name(8), swept=True)
    old_unmarked = _seed_run(runs, _name(8, "11-00"))
    fresh_swept = _seed_run(runs, _name(2), swept=True)
    rotation.run_rotation(runs, keep_days=7, now=NOW)
    assert not old_swept.exists()          # swept старше KEEP удалён
    assert old_unmarked.exists()          # немаркированный ротацией не удаляется
    assert fresh_swept.exists()           # свежий не удаляется


def test_quarantine_retains_when_candidate_not_preserved(runs):
    rd = _seed_run(runs, _name(8), candidates=[{"url": "https://x/lost", "title": "t"}])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()                    # провал pre-delete-проверки -> сохранение
    assert layer.audit_record_for(rd.name) is None  # без аудита не удаляли


def test_quarantine_deletes_hard_skip_only_after_audit(runs):
    urls = ["https://x/hs1", "https://x/hs2"]
    for u in urls:
        layer.write_resolved_add(u, "skip", "seed", source="upwork", stage="hard",
                                 reason="hard-skip: salary")
    rd = _seed_run(runs, _name(8), candidates=[{"url": u} for u in urls])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert not rd.exists()
    rec = layer.audit_record_for(rd.name)
    assert rec is not None
    assert {e["url"] for e in rec["entries"]} == set(urls)


def test_quarantine_hard_skip_audit_failure_retains(runs, monkeypatch):
    urls = ["https://x/hs3"]
    layer.write_resolved_add(urls[0], "skip", "seed", source="upwork", stage="hard",
                             reason="hard-skip: remote")
    rd = _seed_run(runs, _name(8), candidates=[{"url": urls[0]}])
    monkeypatch.setattr(layer, "append_audit_event",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("audit write failed")))
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()                    # аудит не записан -> удаление запрещено


def test_quarantine_deletes_preserved_candidates_with_audit(runs):
    layer.write_pending_add({"url": "https://x/kept", "title": "t"}, "upwork", "pass", ["r"])
    rd = _seed_run(runs, _name(8), candidates=[{"url": "https://x/kept"}])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert not rd.exists()
    assert layer.audit_record_for(rd.name) is not None  # удаление зафиксировано аудитом


def test_quarantine_ignores_fresh_runs(runs):
    rd = _seed_run(runs, _name(2), candidates=[{"url": "https://x/fresh"}])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()

# --- US2 fix-верификация: D1/N1 и пробелы тестирования (сценарии 1–9) ---

def test_quarantine_skips_when_per_run_lock_held(runs, monkeypatch):
    """Сценарии 1+8: per-run lock занят (fetch-фаза P3–P4) — quarantine пропускает каталог;
    после освобождения следующий цикл удаляет (перепроверка)."""
    import threading
    import time

    from store_layer.locks import per_run_lock
    from store_layer import api as layer

    name = _name(8, "12-00")
    rd = _seed_run(runs, name, candidates=[{"url": "https://x/held", "title": "t"}])
    layer.write_pending_add({"url": "https://x/held", "title": "t"}, "upwork", "pass", ["r"])
    hold = threading.Event()

    def holder():
        with per_run_lock(name, blocking=False):
            hold.set()
            time.sleep(1.5)

    th = threading.Thread(target=holder, daemon=True)
    th.start()
    assert hold.wait(3)
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()  # lock занят -> пропуск без удаления
    th.join(5)
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert not rd.exists()  # после освобождения следующий цикл удаляет


def test_seen_not_evidence_of_preservation(runs):
    """Сценарий 2: URL только в seen (dead_urls) — не доказательство сохранности -> retain."""
    from store_layer import api as layer

    rd = _seed_run(runs, _name(8, "13-00"), candidates=[{"url": "https://x/seen", "title": "t"}])
    layer.write_seen_mark(["https://x/seen"])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()


def test_resolved_unreadable_blocks_then_allows(runs, monkeypatch):
    """Сценарии 3+5: resolved недоступен — удаления запрещены; после восстановления
    следующий цикл перепроверяет и удаляет сохранённый прогон."""
    from store_layer import api as layer

    orig = layer.read_resolved
    state = {"fail": True}

    def flaky():
        if state["fail"]:
            raise OSError("journal unreadable")
        return orig()

    monkeypatch.setattr(layer, "read_resolved", flaky)
    rd = _seed_run(runs, _name(8, "14-00"), candidates=[{"url": "https://x/kept2", "title": "t"}])
    layer.write_pending_add({"url": "https://x/kept2", "title": "t"}, "upwork", "pass", ["r"])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()  # журнал не читается -> удаления запрещены
    state["fail"] = False
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert not rd.exists()


def test_tmp_file_defers_deletion(runs):
    """Сценарий 4: .tmp в каталоге — удаление откладывается."""
    rd = _seed_run(runs, _name(8, "15-00"), candidates=[{"url": "https://x/tmp", "title": "t"}])
    (rd / ".candidates.json.tmp").write_text("partial")
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()


def test_missing_or_corrupt_candidates_blocks_deletion(runs):
    """Сценарий 6: отсутствующий или некорректный candidates.json — удаление запрещено."""
    import json as _json

    missing = _seed_run(runs, _name(8, "16-00"), candidates=[])
    (missing / "candidates.json").unlink()
    corrupt = _seed_run(runs, _name(8, "17-00"), candidates=[])
    (corrupt / "candidates.json").write_text("{not json")
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert missing.exists()
    assert corrupt.exists()


def test_iterdir_error_isolated_per_catalog(runs):
    """Сценарий 7: ошибка iterdir() одного каталога не мешает обработке остальных."""
    import os
    import stat

    broken = _seed_run(runs, _name(8, "18-00"), candidates=[{"url": "https://x/b", "title": "t"}])
    good = _seed_run(runs, _name(8, "19-00"), candidates=[{"url": "https://x/g", "title": "t"}])
    from store_layer import api as layer
    layer.write_pending_add({"url": "https://x/g", "title": "t"}, "upwork", "pass", ["r"])
    os.chmod(broken, stat.S_IRUSR | stat.S_IXUSR)  # read-запрет: iterdir бросит OSError
    try:
        quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
        assert not good.exists()   # остальные каталоги обработаны
        assert broken.exists()     # ошибочный каталог пропущен (fail-closed)
    finally:
        os.chmod(broken, stat.S_IRWXU)


def test_incomplete_audit_record_blocks_deletion(runs, monkeypatch):
    """Сценарий 9: неполная/неподтверждённая audit-запись не позволяет удалить каталог."""
    from store_layer import api as layer

    urls = ["https://x/hs9"]
    layer.write_resolved_add(urls[0], "skip", "seed", source="upwork", stage="hard",
                             reason="hard-skip: salary")
    rd = _seed_run(runs, _name(8, "20-00"), candidates=[{"url": urls[0]}])
    orig = layer.audit_record_complete
    monkeypatch.setattr(layer, "audit_record_complete", lambda *a, **k: False)
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()  # неподтверждённая запись -> удаление запрещено
    monkeypatch.setattr(layer, "audit_record_complete", orig)
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert not rd.exists()  # подтверждённая запись -> удаление разрешено


# --- US2 fix-верификация: N2 (mixed run) и межпроцессный quarantine-vs-fetch ---

def test_mixed_run_keeps_hard_skip_audit(runs):
    """Смешанный прогон: preserved + hard-skip; каталог удалён только после аудита;
    аудит содержит URL и все hard-skip-причины; повторная обработка без дублей."""
    from store_layer import api as layer

    kept = "https://x/mixed-kept"
    hs = "https://x/mixed-skip"
    layer.write_pending_add({"url": kept, "title": "t"}, "upwork", "pass", ["r"])
    layer.write_resolved_add(hs, "skip", "seed", source="upwork", stage="hard",
                             reason="hard-skip: salary; hard-skip: remote")
    rd = _seed_run(runs, _name(8, "22-00"),
                   candidates=[{"url": kept}, {"url": hs}])
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert not rd.exists()
    rec = layer.audit_record_for(rd.name)
    assert rec is not None
    entries = {e["url"]: e["reasons"] for e in rec["entries"]}
    assert entries.get(hs) == ["hard-skip: salary", "hard-skip: remote"]
    assert kept not in entries  # preserved-кандидат не попадает в hard-skip аудит
    # повторная запись аудита идемпотентна: дублей URL/причин нет
    layer.append_audit_event(rd.name, [{"url": hs,
                                        "reasons": ["hard-skip: salary", "hard-skip: remote"]}])
    rec2 = layer.audit_record_for(rd.name)
    assert len(rec2["entries"]) == 1
    assert rec2["entries"][0]["reasons"] == ["hard-skip: salary", "hard-skip: remote"]


def test_mixed_run_audit_failure_retains(runs, monkeypatch):
    """Смешанный прогон при сбое записи аудита — удаление запрещено (fail-closed)."""
    from store_layer import api as layer

    kept = "https://x/mixed2-kept"
    hs = "https://x/mixed2-skip"
    layer.write_pending_add({"url": kept, "title": "t"}, "upwork", "pass", ["r"])
    layer.write_resolved_add(hs, "skip", "seed", source="upwork", stage="hard",
                             reason="hard-skip: salary")
    rd = _seed_run(runs, _name(8, "23-00"),
                   candidates=[{"url": kept}, {"url": hs}])
    monkeypatch.setattr(layer, "append_audit_event",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("audit fail")))
    quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)
    assert rd.exists()


def test_quarantine_vs_fetch_interprocess(runs):
    """Реальный межпроцессный race: fetch-процесс удерживает per-run lock (синхронизация
    через pipe/exit процесса, без sleep); quarantine-процесс пропускает каталог; после
    освобождения lock следующий цикл обрабатывает каталог по обычным условиям."""
    import os
    import subprocess
    import sys

    from store_layer import api as layer

    name = _name(8, "21-00")
    rd = _seed_run(runs, name, candidates=[{"url": "https://x/ip", "title": "t"}])
    layer.write_pending_add({"url": "https://x/ip", "title": "t"}, "upwork", "pass", ["r"])
    env = dict(os.environ, CAREERPILOT_CONFIG_DIR=str(runs.parent))
    fetch_code = (
        "import sys\n"
        "from store_layer.locks import per_run_lock\n"
        f"runs = {str(runs)!r}\n"
        f"name = {name!r}\n"
        "with per_run_lock(name, runs_root=runs, blocking=False):\n"
        "    print('HELD', flush=True)\n"
        "    sys.stdin.readline()  # ожидание сигнала RELEASE (pipe, не sleep)\n"
        "    print('RELEASED', flush=True)\n"
    )
    quar_code = (
        "from datetime import datetime, timezone\n"
        "from careerpilot_core import quarantine\n"
        "NOW = datetime(2026, 12, 17, 23, 0, tzinfo=timezone.utc)\n"
        f"runs = {str(runs)!r}\n"
        f"name = {name!r}\n"
        "deleted = quarantine.run_quarantine_cycle(runs, ttl_days=7, now=NOW)\n"
        "print('DELETED:' + str(name in deleted), flush=True)\n"
    )
    a = subprocess.Popen([sys.executable, "-c", fetch_code], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True, env=env)
    try:
        assert a.stdout.readline().strip() == "HELD"
        b1 = subprocess.run([sys.executable, "-c", quar_code], capture_output=True,
                            text=True, env=env, timeout=60)
        assert "DELETED:False" in b1.stdout  # lock занят -> пропуск; fetch продолжает
        assert rd.exists()
        a.stdin.write("RELEASE\n")
        a.stdin.flush()
        assert a.stdout.readline().strip() == "RELEASED"
        a.wait(timeout=30)
        b2 = subprocess.run([sys.executable, "-c", quar_code], capture_output=True,
                            text=True, env=env, timeout=60)
        assert "DELETED:True" in b2.stdout  # после освобождения цикл обрабатывает каталог
        assert not rd.exists()
    finally:
        if a.poll() is None:
            a.stdin.write("RELEASE\n")
            a.stdin.flush()
            try:
                a.wait(timeout=10)
            except subprocess.TimeoutExpired:
                a.kill()
                a.wait(timeout=10)
