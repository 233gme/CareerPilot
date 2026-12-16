"""ResolvedStore archiving tests: thresholds, history, contains guard, atomicity."""

import json
from datetime import datetime, timedelta, timezone

import filtering.resolved as rr
from filtering.resolved import ResolvedStore

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
OLD = (NOW - timedelta(days=100)).isoformat()      # > 80 days
OLD_SEP = (NOW - timedelta(days=100)).strftime("%Y-%m")
RECENT = NOW.isoformat()


def _entry(status="pass", resolved_at=RECENT, match=80.0, run_dir="r"):
    return {
        "status": status, "resolved_at": resolved_at, "run_dir": run_dir,
        "source": "upwork", "stage": "match", "match_percent": match,
        "reason": "", "events": [{"status": status, "resolved_at": resolved_at,
                                   "run_dir": run_dir, "match_percent": match}],
    }


def test_no_rotation_below_thresholds(tmp_path):
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "pass", run_dir="r")
    store.add("https://x/2", "pass", run_dir="r")
    assert store.rotate() == 0
    assert list(tmp_path.glob("resolved_archive_*.json")) == []


def test_archive_by_age(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {
            "https://x/old": _entry(resolved_at=OLD),
            "https://x/new": _entry(resolved_at=RECENT),
        },
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    assert store.rotate() == 1
    archive = tmp_path / f"resolved_archive_{OLD_SEP}.json"
    assert archive.exists()
    data = json.loads(archive.read_text(encoding="utf-8"))
    assert "https://x/old" in data["resolved"]
    active = ResolvedStore(path=path)
    assert active.get("https://x/old") is not None       # guard via archives
    assert active.get("https://x/new") is not None       # untouched entry stays


def test_archive_by_count_threshold(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_ACTIVE", 2)
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "pass", run_dir="r")
    store.add("https://x/2", "pass", run_dir="r")
    store.add("https://x/3", "pass", run_dir="r")  # auto-rotation on add
    active = json.loads(path.read_text(encoding="utf-8"))["resolved"]
    assert len(active) <= 2
    archives = list(tmp_path.glob("resolved_archive_*.json"))
    assert archives
    guard = ResolvedStore(path=path)
    assert guard.contains("https://x/1")
    assert guard.contains("https://x/3")


def test_rotate_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    assert store.rotate() == 1
    archive = tmp_path / f"resolved_archive_{OLD_SEP}.json"
    before = archive.read_bytes()
    assert store.rotate() == 0
    assert archive.read_bytes() == before  # nothing rewritten, no dup events
    data = json.loads(archive.read_text(encoding="utf-8"))
    assert len(data["resolved"]["https://x/old"]["events"]) == 1


def test_archive_write_error_preserves_active(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    archive_dir = tmp_path / f"resolved_archive_{OLD_SEP}.json"
    archive_dir.mkdir()  # os.replace onto a directory fails → rotation must not touch active
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    assert store.rotate() == 0
    active = json.loads(path.read_text(encoding="utf-8"))["resolved"]
    assert "https://x/old" in active  # original active entries preserved


def test_corrupt_archive_does_not_touch_active(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    archive = tmp_path / f"resolved_archive_{OLD_SEP}.json"
    archive.write_text("{not json", encoding="utf-8")
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    assert store.rotate() == 1
    assert archive.with_suffix(".json.bak").exists() or archive.with_suffix(".bak.json").exists()
    data = json.loads(archive.read_text(encoding="utf-8"))
    assert "https://x/old" in data["resolved"]  # history preserved in fresh archive
    assert ResolvedStore(path=path).contains("https://x/old")


def test_archive_merge_keeps_history(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    archive = tmp_path / f"resolved_archive_{OLD_SEP}.json"
    old_event = {"status": "skip", "resolved_at": OLD, "run_dir": "r0", "match_percent": 40.0}
    archive.write_text(json.dumps({
        "updated_at": OLD,
        "resolved": {"https://x/old": {**_entry(status="skip", resolved_at=OLD,
                                                 match=40.0, run_dir="r0"),
                                       "events": [old_event]}},
    }), encoding="utf-8")
    newer_old = (NOW - timedelta(days=90)).isoformat()
    path.write_text(json.dumps({
        "updated_at": newer_old,
        "resolved": {"https://x/old": _entry(resolved_at=newer_old, match=80.0)},
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    assert store.rotate() == 1
    data = json.loads(archive.read_text(encoding="utf-8"))
    events = data["resolved"]["https://x/old"]["events"]
    assert len(events) == 2  # history merged, not lost
    assert data["resolved"]["https://x/old"]["status"] == "pass"  # newest wins


def test_archive_atomic_no_tmp_left(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    store.rotate()
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []


def test_contains_guard_uses_archives(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    ResolvedStore(path=path).rotate()
    guard = ResolvedStore(path=path)
    assert guard.contains("https://x/old")
    assert guard.get("https://x/old")["status"] == "pass"


def test_module_thresholds_match_spec():
    assert rr.MAX_ACTIVE == 30000
    assert rr.MAX_AGE_DAYS == 80


def test_active_bounded_after_count_rotation(tmp_path, monkeypatch):
    """After rotation the active journal holds at most MAX_ACTIVE entries."""
    monkeypatch.setattr(rr, "MAX_ACTIVE", 5)
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    for i in range(8):
        store.add(f"https://x/{i}", "pass", run_dir="r")
    active = json.loads(path.read_text(encoding="utf-8"))["resolved"]
    assert len(active) <= 5
    guard = ResolvedStore(path=path)
    assert all(guard.contains(f"https://x/{i}") for i in range(8))


def test_stale_instance_save_does_not_resurrect_archived(tmp_path, monkeypatch):
    """A store loaded before rotation must not put archived entries back."""
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    stale = ResolvedStore(path=path)   # loaded while the entry is still active
    ResolvedStore(path=path).rotate()  # entry moves to the archive
    stale.save()                       # stale in-memory copy must not resurrect
    active = json.loads(path.read_text(encoding="utf-8"))["resolved"]
    assert "https://x/old" not in active
    assert ResolvedStore(path=path).contains("https://x/old")  # guard still sees it


def test_subsequent_saves_keep_active_clean(tmp_path, monkeypatch):
    """Later saves/adds on the rotating instance keep archived URLs out of active."""
    monkeypatch.setattr(rr, "MAX_AGE_DAYS", 80)
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": NOW.isoformat(),
        "resolved": {"https://x/old": _entry(resolved_at=OLD)},
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    store.rotate()
    store.save()
    store.add("https://x/new", "pass", run_dir="r")
    store.save()
    active = json.loads(path.read_text(encoding="utf-8"))["resolved"]
    assert list(active) == ["https://x/new"]
    guard = ResolvedStore(path=path)
    assert guard.contains("https://x/old") and guard.contains("https://x/new")