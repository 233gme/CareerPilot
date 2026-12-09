"""Tests for DedupStore."""

import json

from dedup import DedupStore
from dedup.store import normalize_url


def test_normalize_url_strips_tracking_and_fragment():
    assert normalize_url("https://www.linkedin.com/jobs/view/123/?trk=abc#frag") == (
        "https://www.linkedin.com/jobs/view/123"
    )
    assert normalize_url("https://www.upwork.com/jobs/~01234567890/") == (
        "https://www.upwork.com/jobs/~01234567890"
    )
    assert normalize_url("") == ""


def test_filter_new_and_mark_seen(tmp_path):
    store = DedupStore(path=tmp_path / "dead_urls.json")
    jobs = [
        {"url": "https://www.upwork.com/jobs/~000000000000000001"},
        {"url": "https://www.upwork.com/jobs/~000000000000000002"},
    ]
    assert len(store.filter_new(jobs)) == 2

    added = store.mark_seen([j["url"] for j in jobs])
    assert added == 2
    # Same URLs again — all seen
    assert store.filter_new(jobs) == []
    # Re-marking is a no-op
    assert store.mark_seen([j["url"] for j in jobs]) == 0

    store.save()
    raw = json.loads((tmp_path / "dead_urls.json").read_text())
    assert len(raw["urls"]) == 2
    assert raw["last_search"] is not None


def test_reload_from_disk(tmp_path):
    path = tmp_path / "dead_urls.json"
    store = DedupStore(path=path)
    store.mark_seen(["https://www.upwork.com/jobs/~000000000000000001"])
    store.save()

    store2 = DedupStore(path=path)
    assert store2.is_seen("https://www.upwork.com/jobs/~000000000000000001/")
    assert store2.stats()["total_urls"] == 1


def test_corrupt_file_backed_up(tmp_path):
    path = tmp_path / "dead_urls.json"
    path.write_text("{not json")
    store = DedupStore(path=path)
    assert store.stats()["total_urls"] == 0
    assert (tmp_path / "dead_urls.json.bak").exists()


def test_max_urls_cap(tmp_path):
    path = tmp_path / "dead_urls.json"
    path.write_text(json.dumps({"last_search": None, "urls": [f"https://x/{i}" for i in range(5000)]}))
    store = DedupStore(path=path)
    store.mark_seen(["https://x/5000"])
    store.save()
    raw = json.loads(path.read_text())
    assert len(raw["urls"]) == 5000
    assert raw["urls"][-1] == "https://x/5000"
    assert raw["urls"][0] == "https://x/1"