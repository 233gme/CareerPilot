"""T009: read/write API Shared Store Layer: атомарная запись, fresh-load, active_url_guard.
Тесты только с изолированным CAREERPILOT_CONFIG_DIR (production state не затрагивается)."""
import json
import os
from pathlib import Path

import pytest

from store_layer import api
from store_layer.api import (
    active_url_guard,
    atomic_write_json,
    read_pending,
    read_resolved,
    read_scores,
    read_seen,
    write_pending_add,
    write_pending_remove,
    write_resolved_add,
    write_scores_add,
    write_seen_mark,
)


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    d = tmp_path / "config"
    d.mkdir()
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(d))
    return d


def test_atomic_write_json_ok(cfg):
    p = cfg / "a.json"
    atomic_write_json(p, {"x": 1})
    assert json.loads(p.read_text()) == {"x": 1}


def test_atomic_write_json_crash_leaves_original_and_no_tmp(cfg, monkeypatch):
    p = cfg / "a.json"
    atomic_write_json(p, {"x": 0})

    def boom(a, b):
        raise OSError("crash during replace")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        atomic_write_json(p, {"x": 1})
    assert json.loads(p.read_text()) == {"x": 0}
    assert not list(cfg.glob("*.tmp"))
    assert not list(cfg.glob(".a.json.*"))


def test_write_and_fresh_read_pending(cfg):
    write_pending_add({"url": "https://x/1", "title": "t"}, "upwork", "pass", ["r"])
    entries = read_pending().entries()
    assert [e["url"] for e in entries] == ["https://x/1"]
    write_pending_remove("https://x/1")
    assert read_pending().entries() == []


def test_write_scores_and_resolved_and_seen(cfg):
    write_scores_add("https://x/2", 80.0, None, "ok")
    assert "https://x/2" in read_scores().by_url()
    write_resolved_add("https://x/2", "pass", "runs/2026-12-17_10-00")
    assert read_resolved().contains("https://x/2")
    write_seen_mark(["https://x/3"])
    assert read_seen().filter_new([{"url": "https://x/3"}]) == []


def test_active_url_guard(cfg):
    write_pending_add({"url": "https://x/active"}, "upwork", "pass", [])
    write_resolved_add("https://x/resolved", "pass", "runs/r1")
    assert active_url_guard("https://x/active") is True
    assert active_url_guard("https://x/resolved") is False  # resolved не защищён (edge case: prune)
    assert active_url_guard("https://x/unknown") is False   # unknown не защищён (prune)