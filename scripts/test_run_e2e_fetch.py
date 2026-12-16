"""Unit tests for the retry contract in scripts/run_e2e.py (T008).

Contract (spec US2 / data-model.md): every source gets exactly one retry;
a source that keeps failing is skipped (recorded with error=1 in the run's
summary.json) while the remaining sources still run; a failed hard check
produces a terminal SKIP FilterDecision. Deterministic: no network, no real
browsers, no external services (all source functions and sleeps are patched).
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "scripts"))
sys.path.insert(0, str(_REPO / "packages" / "filtering" / "tests"))

import run_e2e  # noqa: E402
from fixtures import WWR_MD  # noqa: E402
from filtering.models import FilterDecision  # noqa: E402


@pytest.fixture
def no_sleep(monkeypatch):
    """Patch asyncio.sleep so retries do not wait 5 real seconds."""
    calls: list[float] = []

    async def fake_sleep(delay):
        calls.append(delay)

    monkeypatch.setattr(run_e2e.asyncio, "sleep", fake_sleep)
    return calls


def test_retry_two_attempts_then_gives_up(no_sleep):
    """One retry max: failing source is called exactly twice, then skipped."""
    calls: list[int] = []

    async def failing():
        calls.append(1)
        raise ConnectionError("source down")

    result, exc = asyncio.run(run_e2e._fetch_with_retry("src", failing))

    assert len(calls) == 2  # attempt 1 + one retry, no third call
    assert result is None
    assert isinstance(exc, ConnectionError)
    assert no_sleep == [5]  # single wait between the two attempts


def test_retry_succeeds_on_second_attempt(no_sleep):
    """A transient failure is retried once and the result is used."""
    calls: list[int] = []

    async def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("transient")
        return [{"url": "https://x.example/1"}]

    result, exc = asyncio.run(run_e2e._fetch_with_retry("src", flaky))

    assert len(calls) == 2
    assert exc is None
    assert result == [{"url": "https://x.example/1"}]


def test_fetch_all_failing_source_skipped_others_continue(monkeypatch, no_sleep):
    """A source that keeps failing lands in `errors`; others still run."""
    import upwork_mcp.tools.remote_boards as rb

    calls = {"remoteok": 0, "wwr": 0}

    def boom(limit=None):
        calls["remoteok"] += 1
        raise ConnectionError("remoteok down")

    async def wwr_ok(limit=None):
        calls["wwr"] += 1
        return []

    monkeypatch.setattr(rb, "fetch_remoteok", boom)
    monkeypatch.setattr(rb, "fetch_weworkremotely", wwr_ok)

    sources, errors = asyncio.run(run_e2e.fetch_all("q", 5, browser=False))

    assert calls["remoteok"] == 2  # attempt + one retry, then skipped
    assert calls["wwr"] == 1
    assert "remoteok" in errors and "remoteok" not in sources
    assert "weworkremotely" in sources and "weworkremotely" not in errors


def test_cmd_fetch_summary_error_flag_and_terminal_skip(monkeypatch, tmp_path, no_sleep):
    """summary.json records error=1 for the dead source; hard-skip is terminal."""
    import upwork_mcp.tools.remote_boards as rb

    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    runs = tmp_path / "runs"

    def boom(limit=None):
        raise ConnectionError("remoteok down")

    async def wwr(limit=None):
        # location fails the WWR hard filter (pass = "Anywhere in the World")
        return [{
            "url": "https://wwr.example/job/1",
            "title": "Bad geo job",
            "location": "Europe only",
        }]

    monkeypatch.setattr(rb, "fetch_remoteok", boom)
    monkeypatch.setattr(rb, "fetch_weworkremotely", wwr)
    monkeypatch.setattr(run_e2e, "_browser_available", lambda: False)

    import notify
    monkeypatch.setattr(notify, "send_telegram", lambda *a, **k: None)
    monkeypatch.setattr(run_e2e, "_runs_dir", lambda: runs)

    seen: list[str] = []

    class FakeDedup:
        def filter_new(self, jobs):
            return list(jobs)

        def mark_seen(self, urls):
            seen.extend(urls)

        def save(self):
            pass

    class FakePending:
        def add(self, *args, **kwargs):
            pass

        def overflow_count(self):
            return 0

    monkeypatch.setattr(run_e2e, "DedupStore", FakeDedup)
    monkeypatch.setattr(run_e2e, "PendingStore", FakePending)

    decisions: list[tuple[str, FilterDecision]] = []
    real_filter_job = run_e2e.filter_job

    def recording_filter(job, source, **kwargs):
        decision = real_filter_job(job, source, config_dir=cfg, **kwargs)
        decisions.append((source, decision))
        return decision

    monkeypatch.setattr(run_e2e, "filter_job", recording_filter)

    args = SimpleNamespace(query="test query", limit=1)
    rc = asyncio.run(run_e2e.cmd_fetch(args))
    assert rc == 0

    run_dirs = sorted(runs.glob("*"))
    assert len(run_dirs) == 1
    summary = json.loads((run_dirs[0] / "summary.json").read_text())["summary"]
    assert summary["remoteok"]["error"] == 1  # dead source flagged in artifacts
    assert "error" not in summary["weworkremotely"]
    assert summary["weworkremotely"]["fetched"] == 1
    assert summary["weworkremotely"]["skip"] == 1

    # terminal SKIP: failed hard check → skip status, job goes to seen ledger
    assert decisions and decisions[0][0] == "weworkremotely"
    decision = decisions[0][1]
    assert decision.status.value == "skip"
    assert decision.stage == "hard"
    assert seen == ["https://wwr.example/job/1"]


def test_fetch_overflow_notifies_fails_soft(monkeypatch, tmp_path, no_sleep):
    """Pending over the warning threshold: fetch survives, overflow notified."""
    import filtering.pending as pp
    import upwork_mcp.tools.remote_boards as rb

    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    runs = tmp_path / "runs"

    async def wwr(limit=None):
        # no location field → hard check UNKNOWN → pending stage (queue add)
        return [{"url": "https://wwr.example/job/2", "title": "No geo job"}]

    async def remoteok(limit=None):
        return []

    monkeypatch.setattr(rb, "fetch_remoteok", remoteok)
    monkeypatch.setattr(rb, "fetch_weworkremotely", wwr)
    monkeypatch.setattr(run_e2e, "_browser_available", lambda: False)
    monkeypatch.setattr(pp, "MAX_PENDING", 0)
    monkeypatch.setattr(run_e2e, "_runs_dir", lambda: runs)

    from dedup import DedupStore
    from filtering.pending import PendingStore

    monkeypatch.setattr(
        run_e2e, "DedupStore", lambda: DedupStore(path=tmp_path / "dead.json")
    )
    monkeypatch.setattr(
        run_e2e, "PendingStore", lambda: PendingStore(path=tmp_path / "pending.json")
    )
    import filtering.engine as fengine
    monkeypatch.setattr(fengine, "resolve_config_dir", lambda: cfg)

    sent: list[str] = []
    import notify
    monkeypatch.setattr(notify, "send_telegram", lambda *a, **k: sent.append(a[0] if a else ""))

    args = SimpleNamespace(query="test query", limit=1)
    rc = asyncio.run(run_e2e.cmd_fetch(args))
    assert rc == 0
    assert any("overflow" in m for m in sent), sent
    pending = json.loads((tmp_path / "pending.json").read_text())
    assert len(pending["entries"]) == 1


# --- stage 5: variant B — hard-pass candidate mirrored into Pending ---

PASS_JOB = {
    "url": "https://wwr.example/job/pass-1",
    "title": "Good geo job",
    "location": "Anywhere in the World",
    "date": "just posted",
}


def _make_fetch_env(monkeypatch, tmp_path, events=None, seen_save_raises=False):
    """WWR-only fetch env with real stores on tmp paths; optional order log."""
    import filtering.engine as fengine
    import upwork_mcp.tools.remote_boards as rb
    from dedup import DedupStore
    from filtering.pending import PendingStore

    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    # hermetic match rubric so a hard-pass job reaches the "awaiting agent
    # score" branch instead of a rules error
    (cfg / "MATCH_FILTER.md").write_text(
        "# Match rubric (test fixture)\n\n"
        "| Dimension | Weight |\n|---|---|\n"
        "| Profile fit | 40% |\n| Tech match | 30% |\n\n"
        "Match > 69%\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(fengine, "resolve_config_dir", lambda: cfg)

    async def wwr(limit=None):
        return [dict(PASS_JOB)]

    async def remoteok(limit=None):
        return []

    monkeypatch.setattr(rb, "fetch_remoteok", remoteok)
    monkeypatch.setattr(rb, "fetch_weworkremotely", wwr)
    monkeypatch.setattr(run_e2e, "_browser_available", lambda: False)
    monkeypatch.setattr(run_e2e, "_runs_dir", lambda: tmp_path / "runs")

    class RecDedup(DedupStore):
        def mark_seen(self, urls):
            if events is not None:
                events.append(("mark_seen", tuple(urls)))
            return super().mark_seen(urls)

        def save(self):
            if events is not None:
                events.append(("seen_save", ()))
            if seen_save_raises:
                raise OSError("seen store unreadable (simulated)")
            return super().save()

    class RecPending(PendingStore):
        def add(self, job, source, stage, reasons):
            if events is not None:
                events.append(("pending_add", (job.get("url"),)))
            return super().add(job, source, stage, reasons)

    monkeypatch.setattr(run_e2e, "DedupStore", lambda: RecDedup(path=tmp_path / "dead.json"))
    monkeypatch.setattr(run_e2e, "PendingStore", lambda: RecPending(path=tmp_path / "pending.json"))
    monkeypatch.setattr(run_e2e, "resolve_config_dir", lambda: cfg, raising=False)
    return tmp_path


def test_fetch_hard_pass_candidate_queued_before_seen(monkeypatch, tmp_path, no_sleep):
    """Variant B: candidate enters Pending BEFORE mark_seen/save; queue survives
    a fetch with no report (defect C closed)."""
    events: list = []
    _make_fetch_env(monkeypatch, tmp_path, events=events)
    rc = asyncio.run(run_e2e.cmd_fetch(SimpleNamespace(query="q", limit=1)))
    assert rc == 0
    add_i = events.index(("pending_add", (PASS_JOB["url"],)))
    seen_i = next(
        i for i, e in enumerate(events)
        if e[0] == "mark_seen" and PASS_JOB["url"] in e[1]
    )
    save_i = events.index(("seen_save", ()))
    assert add_i < seen_i < save_i  # queue persisted before Seen, per URL
    pending = json.loads((tmp_path / "pending.json").read_text())
    assert len(pending["entries"]) == 1
    entry = pending["entries"][0]
    assert entry["url"] == PASS_JOB["url"]
    assert entry["stage"] == "match"
    assert any("awaiting agent score" in r for r in entry["reasons"])
    # seen persisted only after the queue entry
    dead = json.loads((tmp_path / "dead.json").read_text())
    assert PASS_JOB["url"] in dead["urls"]
    # candidates artifact still written for the agent
    run_dirs = sorted((tmp_path / "runs").glob("*"))
    cands = json.loads((run_dirs[0] / "candidates.json").read_text())
    assert len(cands) == 1


def test_fetch_seen_save_failure_keeps_pending(monkeypatch, tmp_path, no_sleep):
    """Seen-store save failure must not lose the queued candidate (fails-safe)."""
    _make_fetch_env(monkeypatch, tmp_path, seen_save_raises=True)
    rc = asyncio.run(run_e2e.cmd_fetch(SimpleNamespace(query="q", limit=1)))
    assert rc == 0  # fetch degrades with a warning, does not crash
    pending = json.loads((tmp_path / "pending.json").read_text())
    assert len(pending["entries"]) == 1  # queue survived the seen failure
    assert not (tmp_path / "dead.json").exists() or json.loads(
        (tmp_path / "dead.json").read_text()
    )["urls"] == []


def test_repeat_fetch_idempotent(monkeypatch, tmp_path, no_sleep):
    """Second fetch of the same job: seen blocks refetch, queue stays single."""
    _make_fetch_env(monkeypatch, tmp_path)
    args = SimpleNamespace(query="q", limit=1)
    assert asyncio.run(run_e2e.cmd_fetch(args)) == 0
    first = json.loads((tmp_path / "pending.json").read_text())["entries"]
    assert len(first) == 1 and first[0]["attempts"] == 1
    assert asyncio.run(run_e2e.cmd_fetch(args)) == 0
    second = json.loads((tmp_path / "pending.json").read_text())["entries"]
    assert len(second) == 1
    assert second[0]["attempts"] == 1  # history not reset by a repeat