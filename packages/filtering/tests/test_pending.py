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