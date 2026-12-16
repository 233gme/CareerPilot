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