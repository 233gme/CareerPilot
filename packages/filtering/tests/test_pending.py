"""PendingStore tests: add/list/remove, persistence, corruption backup."""

import json

from filtering.pending import PendingStore


def test_add_and_persist(tmp_path):
    path = tmp_path / "pending.json"
    store = PendingStore(path=path)
    store.add({"url": "https://x/1", "budget": "Hourly"}, "upwork", "hard", ["payment: no data"])
    store.add({"url": "https://x/2"}, "linkedin", "match", ["Match unknown: unavailable"])

    raw = json.loads(path.read_text())
    assert len(raw["entries"]) == 2

    reloaded = PendingStore(path=path)
    assert {e["url"] for e in reloaded.entries()} == {"https://x/1", "https://x/2"}
    assert reloaded.entries()[0]["attempts"] == 1


def test_add_same_url_replaces(tmp_path):
    path = tmp_path / "pending.json"
    store = PendingStore(path=path)
    store.add({"url": "https://x/1"}, "upwork", "hard", ["a"])
    store.add({"url": "https://x/1"}, "upwork", "hard", ["b"])
    assert len(store.entries()) == 1
    assert store.entries()[0]["reasons"] == ["b"]


def test_remove_and_bump(tmp_path):
    path = tmp_path / "pending.json"
    store = PendingStore(path=path)
    store.add({"url": "https://x/1"}, "upwork", "hard", ["a"])
    store.add({"url": "https://x/2"}, "upwork", "hard", ["b"])
    store.bump_attempts("https://x/1")
    store.remove("https://x/1")
    urls = {e["url"] for e in store.entries()}
    assert urls == {"https://x/2"}


def test_corrupt_file_backed_up(tmp_path):
    path = tmp_path / "pending.json"
    path.write_text("{not json", encoding="utf-8")
    store = PendingStore(path=path)
    assert store.entries() == []
    assert (tmp_path / "pending.bak.json").exists() or (tmp_path / "pending.json.bak").exists()


def test_empty_store(tmp_path):
    store = PendingStore(path=tmp_path / "pending.json")
    assert store.entries() == []


def test_merge_add_preserves_attempts_history(tmp_path):
    """Re-add keeps attempts/added_at/last_retry_at, updates job/stage/reasons."""
    store = PendingStore(path=tmp_path / "pending.json")
    store.add({"url": "https://x/1", "t": "a"}, "upwork", "hard", ["a"])
    store.bump_attempts("https://x/1")
    store.bump_attempts("https://x/1")
    first = store.entries()[0]
    added_at, last_retry = first["added_at"], first.get("last_retry_at")

    store.add({"url": "https://x/1", "t": "b"}, "upwork", "match", ["b"])
    entries = store.entries()
    assert len(entries) == 1
    e = entries[0]
    assert e["attempts"] == 3
    assert e["added_at"] == added_at
    assert e["last_retry_at"] == last_retry
    assert e["job"] == {"url": "https://x/1", "t": "b"}
    assert e["stage"] == "match"
    assert e["reasons"] == ["b"]
    assert "updated_at" in e


def test_merge_add_normalized_no_duplicate(tmp_path):
    """Tracking-param variant and canonical URL merge into one entry."""
    store = PendingStore(path=tmp_path / "pending.json")
    store.add({"url": "https://x/1?trk=abc"}, "upwork", "hard", ["a"])
    store.add({"url": "https://x/1"}, "upwork", "hard", ["b"])
    assert len(store.entries()) == 1
    assert store.entries()[0]["url"] == "https://x/1"


def test_overflow_no_eviction(tmp_path, monkeypatch):
    """Over the warning threshold: nothing is evicted, overflow is counted."""
    import filtering.pending as pp

    monkeypatch.setattr(pp, "MAX_PENDING", 3)
    store = PendingStore(path=tmp_path / "pending.json")
    for i in range(5):
        store.add({"url": f"https://x/{i}"}, "upwork", "hard", ["a"])
    assert len(store.entries()) == 5
    assert store.overflow_count() == 2
    assert PendingStore(path=tmp_path / "pending.json").overflow_count() == 2


def test_old_format_without_updated_at(tmp_path):
    """Legacy entries without updated_at load and merge cleanly."""
    path = tmp_path / "pending.json"
    path.write_text(json.dumps({
        "updated_at": "2026-01-01T00:00:00+00:00",
        "entries": [{
            "url": "https://x/1", "source": "upwork", "stage": "hard",
            "reasons": ["a"], "job": {"url": "https://x/1"},
            "attempts": 2, "added_at": "2026-01-01T00:00:00+00:00",
        }],
    }), encoding="utf-8")
    store = PendingStore(path=path)
    assert "updated_at" not in store.entries()[0]
    store.add({"url": "https://x/1"}, "upwork", "match", ["b"])
    e = store.entries()[0]
    assert e["attempts"] == 2
    assert "updated_at" in e


def test_load_merges_normalized_duplicates(tmp_path):
    """Old file with raw-variant duplicates collapses on load (newest wins)."""
    path = tmp_path / "pending.json"
    path.write_text(json.dumps({
        "updated_at": "2026-01-01T00:00:00+00:00",
        "entries": [
            {"url": "https://x/1?trk=old", "source": "upwork", "stage": "hard",
             "reasons": ["a"], "job": {"url": "https://x/1?trk=old"},
             "attempts": 1, "added_at": "2026-01-01T00:00:00+00:00"},
            {"url": "https://x/1", "source": "upwork", "stage": "hard",
             "reasons": ["b"], "job": {"url": "https://x/1"},
             "attempts": 4, "added_at": "2026-06-01T00:00:00+00:00"},
        ],
    }), encoding="utf-8")
    store = PendingStore(path=path)
    assert len(store.entries()) == 1
    assert store.entries()[0]["url"] == "https://x/1"
    assert store.entries()[0]["attempts"] == 4


def test_remove_and_bump_use_normalization(tmp_path):
    store = PendingStore(path=tmp_path / "pending.json")
    store.add({"url": "https://x/1?trk=a"}, "upwork", "hard", ["a"])
    store.remove("https://x/1")
    assert store.entries() == []
    store.add({"url": "https://x/2?trk=a"}, "upwork", "hard", ["b"])
    store.bump_attempts("https://x/2")
    assert store.entries()[0]["attempts"] == 2