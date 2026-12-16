"""ResolvedStore tests: schema, idempotency, atomicity, corruption, merge-on-save."""

import json

import pytest

from filtering.resolved import ResolvedError, ResolvedStore

T1 = "2026-12-16T10:00:00+00:00"
T2 = "2026-12-16T11:00:00+00:00"


def test_create_and_read_schema(tmp_path):
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "pass", run_dir="2026-12-16_10-00", source="upwork",
              stage="match", match_percent=80.0, reason="ok")
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "updated_at" in raw and "resolved" in raw
    entry = raw["resolved"]["https://x/1"]
    assert entry["status"] == "pass"
    assert entry["run_dir"] == "2026-12-16_10-00"
    assert entry["source"] == "upwork"
    assert entry["stage"] == "match"
    assert entry["match_percent"] == 80.0
    assert entry["reason"] == "ok"
    assert len(entry["events"]) == 1
    reloaded = ResolvedStore(path=path)
    assert reloaded.contains("https://x/1")
    assert reloaded.get("https://x/1")["status"] == "pass"


def test_url_normalized(tmp_path):
    store = ResolvedStore(path=tmp_path / "resolved.json")
    store.add("https://x/1?trk=abc", "skip", run_dir="r", reason="blocker")
    assert store.contains("https://x/1")
    assert store.contains("https://x/1?trk=other")
    raw = json.loads((tmp_path / "resolved.json").read_text(encoding="utf-8"))
    assert list(raw["resolved"]) == ["https://x/1"]


def test_status_pass_and_skip(tmp_path):
    store = ResolvedStore(path=tmp_path / "resolved.json")
    store.add("https://x/1", "pass", run_dir="r", match_percent=80.0)
    store.add("https://x/2", "skip", run_dir="r", match_percent=40.0)
    assert store.get("https://x/1")["status"] == "pass"
    assert store.get("https://x/2")["status"] == "skip"


def test_identical_repeat_creates_no_event(tmp_path):
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "pass", run_dir="r1", match_percent=80.0, reason="a")
    store.add("https://x/1", "pass", run_dir="r2", match_percent=80.0, reason="b")
    entry = ResolvedStore(path=path).get("https://x/1")
    assert len(entry["events"]) == 1
    assert entry["status"] == "pass"


def test_status_change_appends_event_and_keeps_history(tmp_path):
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "pass", run_dir="r1", match_percent=80.0)
    store.add("https://x/1", "skip", run_dir="r2", match_percent=80.0,
              reason="blocker appeared")
    entry = ResolvedStore(path=path).get("https://x/1")
    assert entry["status"] == "skip"
    assert len(entry["events"]) == 2
    assert [e["status"] for e in entry["events"]] == ["pass", "skip"]


def test_match_change_appends_event(tmp_path):
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "skip", run_dir="r1", match_percent=40.0)
    store.add("https://x/1", "pass", run_dir="r2", match_percent=80.0)
    entry = ResolvedStore(path=path).get("https://x/1")
    assert len(entry["events"]) == 2
    assert entry["status"] == "pass"
    assert entry["match_percent"] == 80.0


def test_bad_status_rejected(tmp_path):
    store = ResolvedStore(path=tmp_path / "resolved.json")
    with pytest.raises(ResolvedError):
        store.add("https://x/1", "pending", run_dir="r")


def test_atomic_save_leaves_no_tmp(tmp_path):
    path = tmp_path / "resolved.json"
    store = ResolvedStore(path=path)
    store.add("https://x/1", "pass", run_dir="r")
    leftovers = [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []


def test_corrupt_json_backed_up(tmp_path):
    path = tmp_path / "resolved.json"
    path.write_text("{not json", encoding="utf-8")
    store = ResolvedStore(path=path)
    assert store.entries() == {}
    assert (tmp_path / "resolved.json.bak").exists() or (tmp_path / "resolved.bak.json").exists()
    store.add("https://x/1", "pass", run_dir="r")
    assert ResolvedStore(path=path).contains("https://x/1")


def test_unreadable_store_refuses_write(tmp_path):
    # a directory at the store path makes read_text raise OSError (IsADirectory)
    path = tmp_path / "resolved.json"
    path.mkdir()
    store = ResolvedStore(path=path)
    assert store.unreadable is True
    with pytest.raises(ResolvedError):
        store.add("https://x/1", "pass", run_dir="r")
    with pytest.raises(ResolvedError):
        store.save()


def test_merge_on_save_keeps_both_instances(tmp_path):
    path = tmp_path / "resolved.json"
    store_a = ResolvedStore(path=path)  # stale instance
    store_b = ResolvedStore(path=path)
    store_b.add("https://x/1", "pass", run_dir="r1", match_percent=80.0)
    store_a.add("https://x/2", "skip", run_dir="r2", match_percent=40.0)
    # store_a's save must not drop store_b's entry (merge-on-save)
    reloaded = ResolvedStore(path=path)
    assert reloaded.contains("https://x/1")
    assert reloaded.contains("https://x/2")


def test_conflict_newest_resolved_at_wins_and_events_merge(tmp_path):
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": T1,
        "resolved": {
            "https://x/1": {
                "status": "skip", "resolved_at": T1, "run_dir": "old",
                "source": "upwork", "stage": "match", "match_percent": 40.0,
                "reason": "old",
                "events": [{"status": "skip", "resolved_at": T1, "run_dir": "old",
                            "match_percent": 40.0}],
            },
        },
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    store._resolved["https://x/1"]["resolved_at"] = T2  # newer in-memory state
    store._resolved["https://x/1"]["status"] = "pass"
    store._resolved["https://x/1"]["events"].append(
        {"status": "pass", "resolved_at": T2, "run_dir": "new", "match_percent": 80.0}
    )
    store.save()
    entry = ResolvedStore(path=path).get("https://x/1")
    assert entry["status"] == "pass"
    assert entry["resolved_at"] == T2
    assert len(entry["events"]) == 2  # history merged, not lost


def test_conflict_equal_timestamp_deterministic(tmp_path):
    path = tmp_path / "resolved.json"
    path.write_text(json.dumps({
        "updated_at": T1,
        "resolved": {
            "https://x/1": {
                "status": "skip", "resolved_at": T1, "run_dir": "disk",
                "source": "disk-src", "stage": "match", "match_percent": 40.0,
                "reason": "",
                "events": [{"status": "skip", "resolved_at": T1, "run_dir": "disk",
                            "match_percent": 40.0}],
            },
        },
    }), encoding="utf-8")
    store = ResolvedStore(path=path)
    store._resolved["https://x/1"]["source"] = "mem-src"
    store.save()
    # deterministic tie-break: mutating (in-memory) instance wins
    assert ResolvedStore(path=path).get("https://x/1")["source"] == "mem-src"