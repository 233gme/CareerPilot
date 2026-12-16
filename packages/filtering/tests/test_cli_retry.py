"""cmd_retry integration with ResolvedStore + Seen sync (stage 7, TDD)."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO / "scripts"))
sys.path.insert(0, str(_REPO / "packages" / "filtering" / "tests"))

from filtering import cli  # noqa: E402
from filtering.pending import PendingStore  # noqa: E402
from filtering.resolved import ResolvedStore  # noqa: E402
from filtering.scores import ScoreStore  # noqa: E402
from dedup import DedupStore  # noqa: E402
from dedup.store import normalize_url  # noqa: E402
from fixtures import WWR_MD  # noqa: E402

MATCH_MD = (
    "# Match rubric (test fixture)\n\n"
    "| Dimension | Weight |\n|---|---|\n"
    "| Profile fit | 40% |\n| Tech match | 30% |\n\n"
    "Match > 69%\n"
)
JOB = {
    "url": "https://wwr.example/job/retry-1",
    "title": "Retry job",
    "location": "Anywhere in the World",
    "date": "just posted",
}


class BrokenResolved(ResolvedStore):
    """Journal whose writes always fail (storage error scenario)."""

    def add(self, *args, **kwargs):
        raise OSError("journal write failed")


def _retry_env(monkeypatch, tmp_path):
    import filtering.engine as fengine

    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    (cfg / "MATCH_FILTER.md").write_text(MATCH_MD, encoding="utf-8")
    monkeypatch.setattr(fengine, "resolve_config_dir", lambda: cfg)

    monkeypatch.setattr(cli, "PendingStore", lambda: PendingStore(path=tmp_path / "pending.json"))
    monkeypatch.setattr(cli, "ScoreStore", lambda: ScoreStore(path=tmp_path / "scores.json"))
    monkeypatch.setattr(cli, "ResolvedStore", lambda: ResolvedStore(path=tmp_path / "resolved.json"))
    monkeypatch.setattr(cli, "DedupStore", lambda: DedupStore(path=tmp_path / "dead.json"))
    return SimpleNamespace(
        pending_path=tmp_path / "pending.json",
        scores_path=tmp_path / "scores.json",
        resolved_path=tmp_path / "resolved.json",
        dead_path=tmp_path / "dead.json",
    )


def _seed_pending(env, job=None):
    PendingStore(path=env.pending_path).add(
        dict(job or JOB), "weworkremotely", "match", ["awaiting agent score"]
    )


def _resolved_entries(env):
    return json.loads(env.resolved_path.read_text(encoding="utf-8"))["resolved"]


def test_retry_pass_records_resolved_removes_and_marks_seen(monkeypatch, tmp_path, capsys):
    env = _retry_env(monkeypatch, tmp_path)
    _seed_pending(env)
    ScoreStore(path=env.scores_path).add(JOB["url"], 80.0, [], "agent score")
    assert cli.main(["retry"]) == 0
    entry = _resolved_entries(env)[normalize_url(JOB["url"])]
    assert entry["status"] == "pass"
    assert len(entry["events"]) == 1
    assert json.loads(env.pending_path.read_text())["entries"] == []
    assert JOB["url"] in json.loads(env.dead_path.read_text())["urls"]


def test_retry_skip_records_resolved_and_marks_seen(monkeypatch, tmp_path):
    env = _retry_env(monkeypatch, tmp_path)
    _seed_pending(env)
    ScoreStore(path=env.scores_path).add(JOB["url"], 10.0, [], "agent score")
    assert cli.main(["retry"]) == 0
    entry = _resolved_entries(env)[normalize_url(JOB["url"])]
    assert entry["status"] == "skip"
    assert json.loads(env.pending_path.read_text())["entries"] == []
    assert JOB["url"] in json.loads(env.dead_path.read_text())["urls"]


def test_retry_journal_failure_keeps_pending(monkeypatch, tmp_path, capsys):
    env = _retry_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "ResolvedStore", lambda: BrokenResolved(path=env.resolved_path))
    _seed_pending(env)
    ScoreStore(path=env.scores_path).add(JOB["url"], 80.0, [], "agent score")
    assert cli.main(["retry"]) == 0
    out = capsys.readouterr().out
    assert "resolved journal write failed" in out
    assert not env.resolved_path.exists()
    entries = json.loads(env.pending_path.read_text())["entries"]
    assert len(entries) == 1
    assert JOB["url"] not in json.loads(env.dead_path.read_text())["urls"] \
        if env.dead_path.exists() else True


def test_retry_pending_decision_keeps_entry_and_bumps(monkeypatch, tmp_path):
    env = _retry_env(monkeypatch, tmp_path)
    _seed_pending(env)
    assert cli.main(["retry"]) == 0
    entries = json.loads(env.pending_path.read_text())["entries"]
    assert len(entries) == 1 and entries[0]["attempts"] == 2
    assert not env.resolved_path.exists()


def test_retry_repeat_is_idempotent_single_event(monkeypatch, tmp_path):
    env = _retry_env(monkeypatch, tmp_path)
    _seed_pending(env)
    ScoreStore(path=env.scores_path).add(JOB["url"], 80.0, [], "agent score")
    assert cli.main(["retry"]) == 0
    assert cli.main(["retry"]) == 0  # entry already gone; nothing re-resolved
    entry = _resolved_entries(env)[normalize_url(JOB["url"])]
    assert len(entry["events"]) == 1