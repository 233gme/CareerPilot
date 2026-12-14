"""ScoreStore + CLI score tests: validation, persistence, retry consumption."""

import json

import pytest

from filtering.cli import main as cli_main
from filtering.scores import ScoreError, ScoreStore


def test_add_and_get(tmp_path):
    store = ScoreStore(tmp_path / "scores.json")
    entry = store.add("https://x/1", 82.5, ["blocker a"], "strong fit")
    assert entry["match_percent"] == 82.5
    assert store.get("https://x/1")["reason"] == "strong fit"
    # persisted and re-readable
    again = ScoreStore(tmp_path / "scores.json")
    assert again.get("https://x/1")["blockers"] == ["blocker a"]


def test_validation_rejects_bad_input(tmp_path):
    store = ScoreStore(tmp_path / "scores.json")
    with pytest.raises(ScoreError):
        store.add("u", 101)
    with pytest.raises(ScoreError):
        store.add("u", -1)
    with pytest.raises(ScoreError):
        store.add("u", "80")
    with pytest.raises(ScoreError):
        store.add("u", 80, blockers="not-a-list")
    with pytest.raises(ScoreError):
        store.add("u", 80, reason=5)


def test_remove(tmp_path):
    store = ScoreStore(tmp_path / "scores.json")
    store.add("u", 90)
    store.remove("u")
    assert store.get("u") is None


def test_cli_score_roundtrip(tmp_path, monkeypatch):
    import filtering.scores as scores_mod

    monkeypatch.setattr(scores_mod, "resolve_config_dir", lambda: tmp_path)
    rc = cli_main(["score", "--url", "https://x/2", "--match", "71",
                   "--blockers", "a;b", "--reason", "ok"])
    assert rc == 0
    data = json.loads((tmp_path / "scores.json").read_text(encoding="utf-8"))
    assert data["scores"]["https://x/2"]["match_percent"] == 71.0
    assert data["scores"]["https://x/2"]["blockers"] == ["a", "b"]


def test_cli_score_bad_range_returns_2(tmp_path, monkeypatch):
    import filtering.scores as scores_mod

    monkeypatch.setattr(scores_mod, "resolve_config_dir", lambda: tmp_path)
    rc = cli_main(["score", "--url", "u", "--match", "150"])
    assert rc == 2