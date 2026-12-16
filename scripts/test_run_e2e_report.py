"""cmd_report recovery-sweep tests (variant D): restore, guards, corruption, idempotency."""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "scripts"))
sys.path.insert(0, str(_REPO / "packages" / "filtering" / "tests"))

import run_e2e  # noqa: E402
from filtering.resolved import ResolvedStore  # noqa: E402
from fixtures import WWR_MD  # noqa: E402

MATCH_MD = (
    "# Match rubric (test fixture)\n\n"
    "| Dimension | Weight |\n|---|---|\n"
    "| Profile fit | 40% |\n| Tech match | 30% |\n\n"
    "Match > 69%\n"
)
JOB = {
    "url": "https://wwr.example/job/recover-1",
    "title": "Recovered job",
    "location": "Anywhere in the World",
    "date": "just posted",
}
STARTED = datetime(2026, 12, 16, 10, 0)


def _report_env(monkeypatch, tmp_path):
    """cmd_report env: hermetic config + tmp stores + fake report writer."""
    import filtering.engine as fengine
    from dedup import DedupStore
    from filtering.pending import PendingStore
    from filtering.resolved import ResolvedStore
    from filtering.scores import ScoreStore

    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    (cfg / "MATCH_FILTER.md").write_text(MATCH_MD, encoding="utf-8")
    monkeypatch.setattr(fengine, "resolve_config_dir", lambda: cfg)

    monkeypatch.setattr(run_e2e, "DedupStore", lambda: DedupStore(path=tmp_path / "dead.json"))
    monkeypatch.setattr(run_e2e, "PendingStore", lambda: PendingStore(path=tmp_path / "pending.json"))
    monkeypatch.setattr(run_e2e, "ResolvedStore", lambda: ResolvedStore(path=tmp_path / "resolved.json"))
    monkeypatch.setattr(run_e2e, "ScoreStore", lambda: ScoreStore(path=tmp_path / "scores.json"))
    monkeypatch.setattr(run_e2e, "_runs_dir", lambda: tmp_path / "runs")

    written: list = []

    def fake_write(jobs, started_at, jobs_dir=None):
        written.extend(jobs)
        return tmp_path / "Jobs" / "2026-12-16.md"

    monkeypatch.setattr(run_e2e, "write_run_report", fake_write)
    return SimpleNamespace(
        cfg=cfg, tmp=tmp_path, written=written,
        pending_path=tmp_path / "pending.json",
        resolved_path=tmp_path / "resolved.json",
        scores_path=tmp_path / "scores.json",
        dead_path=tmp_path / "dead.json",
    )


def _pending_entries(path):
    """Pending entries; empty list when the store never saved a file."""
    return json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []

def _make_run(tmp_path: Path, name: str, candidates=None, broken=False, missing=False):
    run_dir = tmp_path / "runs" / name
    run_dir.mkdir(parents=True, exist_ok=True)
    if not missing:
        if broken:
            content = "{not json"
        elif candidates is None:
            content = json.dumps([{"job": dict(JOB), "source": "weworkremotely"}])
        else:
            content = json.dumps(candidates)
        (run_dir / "candidates.json").write_text(content, encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({
        "started_at": STARTED.isoformat(),
        "query": "q",
        "summary": {"weworkremotely": {
            "fetched": 1, "new": 1, "pass": 0, "skip": 0,
            "pending": 0, "candidate": 1}},
    }), encoding="utf-8")
    return run_dir


def _run_report(tmp_path, run_dir):
    args = SimpleNamespace(run_dir=str(run_dir), notify=False)
    return run_e2e.cmd_report(args)


def test_sweep_recovers_unscored_candidate(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    entries = _pending_entries(env.pending_path)
    assert len(entries) == 1
    assert entries[0]["url"] == JOB["url"]
    assert entries[0]["reasons"] == ["recovered: awaiting agent score"]
    assert entries[0]["stage"] == "match"


def test_sweep_skips_active_resolved(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    from filtering.resolved import ResolvedStore
    ResolvedStore(path=env.resolved_path).add(JOB["url"], "pass", run_dir="r", match_percent=80.0)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    assert _pending_entries(env.pending_path) == []


def test_sweep_skips_archived_resolved(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    archive = tmp_path / "resolved_archive_2026-11.json"
    entry = {
        "status": "pass", "resolved_at": "2026-11-01T00:00:00+00:00",
        "run_dir": "r", "source": "weworkremotely", "stage": "match",
        "match_percent": 80.0, "reason": "",
        "events": [{"status": "pass", "resolved_at": "2026-11-01T00:00:00+00:00",
                    "run_dir": "r", "match_percent": 80.0}],
    }
    archive.write_text(json.dumps({
        "updated_at": "2026-11-30T00:00:00+00:00",
        "resolved": {JOB["url"]: entry},
    }), encoding="utf-8")
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    assert _pending_entries(env.pending_path) == []


def test_sweep_disabled_when_resolved_unreadable(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    env.resolved_path.mkdir()  # unreadable → sweep must stay off
    old = _make_run(tmp_path, "2026-12-01_10-00")
    current = _make_run(tmp_path, "2026-12-16_10-00", candidates=[])
    assert _run_report(tmp_path, current) == 0
    out = capsys.readouterr().out
    assert "sweep disabled" in out
    # old candidate NOT recovered (sweep off); current run has no candidates
    assert _pending_entries(env.pending_path) == []
    assert old.is_dir()


def test_sweep_skips_broken_and_missing_artifacts(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    _make_run(tmp_path, "2026-11-01_10-00", broken=True)
    _make_run(tmp_path, "2026-11-02_10-00", missing=True)
    good = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, good) == 0
    out = capsys.readouterr().out
    assert "candidates.json" in out  # diagnostics for skipped artifacts
    entries = _pending_entries(env.pending_path)
    assert len(entries) == 1 and entries[0]["url"] == JOB["url"]


def test_sweep_idempotent_on_repeat(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    assert _run_report(tmp_path, run_dir) == 0
    entries = _pending_entries(env.pending_path)
    assert len(entries) == 1
    assert entries[0]["attempts"] == 1


def test_sweep_recovers_scored_orphan_and_resolves(monkeypatch, tmp_path):
    """Scored-but-unqueued candidate is re-queued and resolved in the same report."""
    env = _report_env(monkeypatch, tmp_path)
    from filtering.scores import ScoreStore
    ScoreStore(path=env.scores_path).add(JOB["url"], 80.0, [], "ok")
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    assert _pending_entries(env.pending_path) == []
    dead = json.loads(env.dead_path.read_text())
    assert JOB["url"] in dead["urls"]


class BrokenResolved(ResolvedStore):
    """Journal whose writes always fail (storage error scenario)."""

    def add(self, *args, **kwargs):
        raise OSError("journal write failed")


def _score(env, url: str, match: float):
    from filtering.scores import ScoreStore
    ScoreStore(path=env.scores_path).add(url, match, [], "agent score")


def _resolved_entries(env):
    return json.loads(env.resolved_path.read_text(encoding="utf-8"))["resolved"]


def test_report_candidate_pass_writes_resolved_and_seen(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    _score(env, JOB["url"], 80.0)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    entries = _resolved_entries(env)
    from dedup.store import normalize_url
    entry = entries[normalize_url(JOB["url"])]
    assert entry["status"] == "pass"
    assert entry["match_percent"] == 80.0
    assert entry["run_dir"] == run_dir.name
    assert len(entry["events"]) == 1
    assert _pending_entries(env.pending_path) == []
    assert JOB["url"] in json.loads(env.dead_path.read_text())["urls"]


def test_report_candidate_skip_writes_resolved(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    _score(env, JOB["url"], 10.0)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    from dedup.store import normalize_url
    entry = _resolved_entries(env)[normalize_url(JOB["url"])]
    assert entry["status"] == "skip"
    assert _pending_entries(env.pending_path) == []


def test_report_candidate_journal_failure_keeps_candidate_safe(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    monkeypatch.setattr(run_e2e, "ResolvedStore", lambda: BrokenResolved(path=env.resolved_path))
    _score(env, JOB["url"], 80.0)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    out = capsys.readouterr().out
    assert "resolved journal write failed" in out
    assert not env.resolved_path.exists()
    # candidate must not be lost: it stays queued (sweep or failure re-queue),
    # no report item, no journal write
    entries = _pending_entries(env.pending_path)
    assert len(entries) == 1 and entries[0]["url"] == JOB["url"]
    assert env.written == []


def test_report_pending_resolution_writes_resolved_before_remove(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    from filtering.pending import PendingStore
    from filtering.scores import ScoreStore
    PendingStore(path=env.pending_path).add(
        dict(JOB), "weworkremotely", "match", ["awaiting agent score"]
    )
    _score(env, JOB["url"], 80.0)
    current = _make_run(tmp_path, "2026-12-16_10-00", candidates=[])
    assert _run_report(tmp_path, current) == 0
    from dedup.store import normalize_url
    entry = _resolved_entries(env)[normalize_url(JOB["url"])]
    assert entry["status"] == "pass"
    assert _pending_entries(env.pending_path) == []
    assert JOB["url"] in json.loads(env.dead_path.read_text())["urls"]


def test_report_pending_resolution_journal_failure_keeps_entry(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    monkeypatch.setattr(run_e2e, "ResolvedStore", lambda: BrokenResolved(path=env.resolved_path))
    from filtering.pending import PendingStore
    from filtering.scores import ScoreStore
    PendingStore(path=env.pending_path).add(
        dict(JOB), "weworkremotely", "match", ["awaiting agent score"]
    )
    _score(env, JOB["url"], 80.0)
    current = _make_run(tmp_path, "2026-12-16_10-00", candidates=[])
    assert _run_report(tmp_path, current) == 0
    assert "resolved journal write failed" in capsys.readouterr().out
    assert not env.resolved_path.exists()
    assert len(_pending_entries(env.pending_path)) == 1


def test_report_repeat_pass_writes_single_event(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    _score(env, JOB["url"], 80.0)
    run_dir = _make_run(tmp_path, "2026-12-01_10-00")
    assert _run_report(tmp_path, run_dir) == 0
    assert _run_report(tmp_path, run_dir) == 0
    from dedup.store import normalize_url
    entry = _resolved_entries(env)[normalize_url(JOB["url"])]
    assert len(entry["events"]) == 1
    assert _pending_entries(env.pending_path) == []