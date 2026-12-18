"""T018 (RED): маркеры прогонов: .fetch_complete token-stamp с отпечатком
{st_dev, st_ino, st_size, st_mtime_ns}; устаревший stamp недействителен;
атомарная запись candidates.json/summary.json (data-model.md → Markers)."""
import json
import os
from pathlib import Path

import pytest

from careerpilot_core import artifacts


def test_stamp_valid_after_write(tmp_path):
    rd = tmp_path / "run"
    artifacts.write_run_artifacts(rd, {"candidates": []}, {"s": 1})
    assert artifacts.is_stamp_valid(rd) is True


def test_stale_stamp_invalid_after_candidates_change(tmp_path):
    rd = tmp_path / "run"
    artifacts.write_run_artifacts(rd, {"candidates": []}, {"s": 1})
    (rd / "candidates.json").write_text(json.dumps({"candidates": [{"url": "https://x/1"}]}))
    assert artifacts.is_stamp_valid(rd) is False


def test_missing_stamp_invalid(tmp_path):
    rd = tmp_path / "run"
    rd.mkdir()
    assert artifacts.is_stamp_valid(rd) is False


def test_missing_candidates_invalid(tmp_path):
    rd = tmp_path / "run"
    artifacts.write_run_artifacts(rd, {"candidates": []}, {"s": 1})
    (rd / "candidates.json").unlink()
    assert artifacts.is_stamp_valid(rd) is False


def test_atomic_candidates_no_partial_on_replace_crash(tmp_path, monkeypatch):
    rd = tmp_path / "run"
    rd.mkdir()
    (rd / "candidates.json").write_text('{"v": 0}')
    monkeypatch.setattr(os, "replace",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("crash in replace")))
    with pytest.raises(OSError):
        artifacts.write_run_artifacts(rd, {"v": 1}, {"s": 1})
    assert json.loads((rd / "candidates.json").read_text()) == {"v": 0}
    assert not [p for p in rd.iterdir() if p.suffix == ".tmp"]