"""cmd_report recovery-sweep + resolve tests (T020/T026/T030): restore, guards,
corruption, idempotency. Архитектура: оркестрация в core.report, store-операции
через store-layer, вход — shim run_e2e.cmd_report (вход cron сохранён)."""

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
from fixtures import WWR_MD  # noqa: E402
from store_layer import api as layer  # noqa: E402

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
    """Изолированный конфиг (CAREERPILOT_CONFIG_DIR) + fake report writer."""
    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    (cfg / "MATCH_FILTER.md").write_text(MATCH_MD, encoding="utf-8")
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(cfg))
    (cfg / "runs").mkdir(parents=True, exist_ok=True)

    written: list = []

    def fake_write(jobs, started_at, jobs_dir=None):
        written.extend(jobs)
        return tmp_path / "Jobs" / "2026-12-16.md"

    monkeypatch.setattr(run_e2e, "write_run_report", fake_write)
    return SimpleNamespace(cfg=cfg, tmp=tmp_path, written=written)


def _pending_entries():
    return layer.read_pending().entries()


def _resolved_entries():
    return layer.read_resolved().entries()


def _score(url: str, match: float):
    layer.write_scores_add(url, match, [], "agent score")


def _make_run(env, name: str, candidates=None, broken=False, missing=False):
    run_dir = env.cfg / "runs" / name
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


def _run_report(env, run_dir):
    args = SimpleNamespace(run_dir=str(run_dir), notify=False)
    return run_e2e.cmd_report(args)


def test_sweep_recovers_unscored_candidate(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    entries = _pending_entries()
    assert len(entries) == 1
    assert entries[0]["url"] == JOB["url"]
    assert entries[0]["reasons"] == ["recovered: awaiting agent score"]
    assert entries[0]["stage"] == "match"


def test_sweep_skips_active_resolved(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    layer.write_resolved_add(JOB["url"], "pass", "r", match_percent=80.0)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    assert _pending_entries() == []


def test_sweep_skips_archived_resolved(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    archive = env.cfg / "resolved_archive_2026-11.json"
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
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    assert _pending_entries() == []


def test_sweep_disabled_when_resolved_unreadable(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    (env.cfg / "resolved.json").mkdir()  # unreadable → sweep must stay off
    old = _make_run(env, "2026-12-01_10-00")
    current = _make_run(env, "2026-12-16_10-00", candidates=[])
    assert _run_report(env, current) == 0
    out = capsys.readouterr().out
    assert "sweep disabled" in out
    assert _pending_entries() == []
    assert old.is_dir()


def test_sweep_skips_broken_and_missing_artifacts(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)
    _make_run(env, "2026-11-01_10-00", broken=True)
    _make_run(env, "2026-11-02_10-00", missing=True)
    good = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, good) == 0
    out = capsys.readouterr().out
    assert "candidates.json" in out  # диагностика пропущенного битого артефакта
    entries = _pending_entries()
    assert len(entries) == 1 and entries[0]["url"] == JOB["url"]


def test_sweep_idempotent_on_repeat(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    assert _run_report(env, run_dir) == 0
    entries = _pending_entries()
    assert len(entries) == 1
    assert entries[0]["attempts"] == 1


def test_sweep_recovers_scored_orphan_and_resolves(monkeypatch, tmp_path):
    """Scored-but-unqueued candidate is re-queued and resolved in the same report."""
    env = _report_env(monkeypatch, tmp_path)
    _score(JOB["url"], 80.0)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    assert _pending_entries() == []
    dead = json.loads((env.cfg / "dead_urls.json").read_text(encoding="utf-8"))
    assert JOB["url"] in dead["urls"]


def test_report_candidate_pass_writes_resolved_and_seen(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    _score(JOB["url"], 80.0)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    from dedup.store import normalize_url

    entry = _resolved_entries()[normalize_url(JOB["url"])]
    assert entry["status"] == "pass"
    assert entry["match_percent"] == 80.0
    assert entry["run_dir"] == run_dir.name
    assert len(entry["events"]) == 1
    assert _pending_entries() == []
    dead = json.loads((env.cfg / "dead_urls.json").read_text(encoding="utf-8"))
    assert JOB["url"] in dead["urls"]


def test_report_candidate_skip_writes_resolved(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    _score(JOB["url"], 10.0)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    from dedup.store import normalize_url

    entry = _resolved_entries()[normalize_url(JOB["url"])]
    assert entry["status"] == "skip"
    assert _pending_entries() == []


def test_report_candidate_journal_failure_keeps_candidate_safe(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)

    def boom(*a, **k):
        raise OSError("journal write failed")

    monkeypatch.setattr(layer, "write_resolved_add", boom)
    _score(JOB["url"], 80.0)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    out = capsys.readouterr().out
    assert "resolved journal write failed" in out
    assert not (env.cfg / "resolved.json").exists()
    entries = _pending_entries()
    assert len(entries) == 1 and entries[0]["url"] == JOB["url"]
    assert env.written == []


def test_report_pending_resolution_writes_resolved_before_remove(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    layer.write_pending_add(dict(JOB), "weworkremotely", "match",
                            ["awaiting agent score"])
    _score(JOB["url"], 80.0)
    current = _make_run(env, "2026-12-16_10-00", candidates=[])
    assert _run_report(env, current) == 0
    from dedup.store import normalize_url

    entry = _resolved_entries()[normalize_url(JOB["url"])]
    assert entry["status"] == "pass"
    assert _pending_entries() == []
    dead = json.loads((env.cfg / "dead_urls.json").read_text(encoding="utf-8"))
    assert JOB["url"] in dead["urls"]


def test_report_pending_resolution_journal_failure_keeps_entry(monkeypatch, tmp_path, capsys):
    env = _report_env(monkeypatch, tmp_path)

    def boom(*a, **k):
        raise OSError("journal write failed")

    monkeypatch.setattr(layer, "write_resolved_add", boom)
    layer.write_pending_add(dict(JOB), "weworkremotely", "match",
                            ["awaiting agent score"])
    _score(JOB["url"], 80.0)
    current = _make_run(env, "2026-12-16_10-00", candidates=[])
    assert _run_report(env, current) == 0
    assert "resolved journal write failed" in capsys.readouterr().out
    assert not (env.cfg / "resolved.json").exists()
    assert len(_pending_entries()) == 1


def test_report_repeat_pass_writes_single_event(monkeypatch, tmp_path):
    env = _report_env(monkeypatch, tmp_path)
    _score(JOB["url"], 80.0)
    run_dir = _make_run(env, "2026-12-01_10-00")
    assert _run_report(env, run_dir) == 0
    assert _run_report(env, run_dir) == 0
    from dedup.store import normalize_url

    entry = _resolved_entries()[normalize_url(JOB["url"])]
    assert len(entry["events"]) == 1
    assert _pending_entries() == []


# --- T020: recovery sweep вне окна KEEP/сканирования; идемпотентность; guard'ы ---

def test_recovery_sweep_outside_window_idempotent_and_guarded(tmp_path, monkeypatch):
    from datetime import timedelta, timezone

    from careerpilot_core import artifacts as art
    from careerpilot_core import sweep

    cfg = tmp_path / "cfg"
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(cfg))
    runs = cfg / "runs"
    runs.mkdir(parents=True)
    now = datetime.now(timezone.utc)
    # 55 свежих каталогов вытесняют целевой прогон за окно newest-50
    for i in range(55):
        (runs / (now - timedelta(minutes=i)).strftime("%Y-%m-%d_%H-%M")).mkdir()
    target = (now - timedelta(days=8)).strftime("%Y-%m-%d_%H-%M")
    rd = runs / target
    jobs = [
        {"url": "https://x/in-pending", "title": "t", "source": "upwork", "stage": "pass", "reasons": []},
        {"url": "https://x/in-journal", "title": "t", "source": "upwork", "stage": "pass", "reasons": []},
        {"url": "https://x/fresh", "title": "t", "source": "upwork", "stage": "pass", "reasons": []},
    ]
    art.write_run_artifacts(rd, {"candidates": jobs}, {"s": 1})
    layer.write_pending_add(jobs[0], "upwork", "pass", ["existing"])
    layer.write_resolved_add(jobs[1]["url"], "pass", "seed")

    n = sweep.run_recovery_sweep(runs)
    urls = [e["url"] for e in layer.read_pending().entries()]
    assert "https://x/fresh" in urls                 # свежий кандидат re-queue
    assert urls.count("https://x/in-pending") == 1  # guard: дублей нет
    assert "https://x/in-journal" not in urls       # guard: журнал (включая архивы)
    assert n == 1

    sweep.run_recovery_sweep(runs)  # повторный sweep идементен
    assert [e["url"] for e in layer.read_pending().entries()] == urls
    assert (rd / ".recovered").exists()