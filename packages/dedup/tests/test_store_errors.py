"""dedup store resilience: a transient read error must not destroy history."""

import json
from pathlib import Path

from dedup import DedupStore


def test_oserror_read_keeps_file_and_refuses_save(tmp_path, monkeypatch):
    p = tmp_path / "dead_urls.json"
    original = json.dumps({"last_search": None, "urls": ["https://a/1"]})
    p.write_text(original, encoding="utf-8")

    def boom(self, *args, **kwargs):
        raise OSError("dataless stub")

    monkeypatch.setattr(Path, "read_text", boom)
    store = DedupStore(p)
    monkeypatch.undo()

    assert store.stats()["total_urls"] == 0
    store.mark_seen(["https://b/2"])
    store.save()
    # unreadable stub preserved byte-for-byte, no backup, no overwrite
    assert p.read_text(encoding="utf-8") == original
    assert not (tmp_path / "dead_urls.json.bak").exists()


def test_json_decode_error_backs_up_and_starts_fresh(tmp_path):
    p = tmp_path / "dead_urls.json"
    p.write_text("{not json", encoding="utf-8")
    store = DedupStore(p)
    assert store.stats()["total_urls"] == 0
    assert (tmp_path / "dead_urls.json.bak").exists()


def test_healthy_load_then_save_roundtrip(tmp_path):
    p = tmp_path / "dead_urls.json"
    store = DedupStore(p)
    store.mark_seen(["https://a/1", "https://a/1?trk=x"])
    store.save()
    reloaded = DedupStore(p)
    assert reloaded.stats()["total_urls"] == 1
    assert reloaded.is_seen("https://a/1?trk=x")