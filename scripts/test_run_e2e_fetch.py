"""Retry/fetch-контракт в нейтральном Core (T008 → T026/T030 перенос).

Контракт: каждому источнику — ровно один retry; вечно падающий источник пропускается
(error=1 в summary прогона), остальные источники работают; провалившийся hard-check
даёт терминальный SKIP. Детерминированно: без сети, без браузеров (источники и sleep
запатчены); store-операции — через store-layer на изолированном CAREERPILOT_CONFIG_DIR.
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
from careerpilot_core import fetch as core_fetch  # noqa: E402
from fixtures import WWR_MD  # noqa: E402
from filtering.models import FilterDecision  # noqa: E402


@pytest.fixture
def no_sleep(monkeypatch):
    calls: list[float] = []

    async def fake_sleep(delay):
        calls.append(delay)

    monkeypatch.setattr(core_fetch.asyncio, "sleep", fake_sleep)
    return calls


def test_retry_two_attempts_then_gives_up(no_sleep):
    calls: list[int] = []

    async def failing():
        calls.append(1)
        raise ConnectionError("source down")

    result, exc = asyncio.run(core_fetch._with_retry("src", failing, retry_delay=5.0))

    assert len(calls) == 2  # attempt 1 + one retry, no third call
    assert result is None
    assert isinstance(exc, ConnectionError)
    assert no_sleep == [5]  # single wait between the two attempts


def test_retry_succeeds_on_second_attempt(no_sleep):
    calls: list[int] = []

    async def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("transient")
        return [{"url": "https://x.example/1"}]

    result, exc = asyncio.run(core_fetch._with_retry("src", flaky, retry_delay=5.0))

    assert len(calls) == 2
    assert exc is None
    assert result == [{"url": "https://x.example/1"}]


def test_fetch_sources_failing_source_skipped_others_continue(monkeypatch, no_sleep):
    from adapter_upwork import platform as up

    calls = {"remoteok": 0, "wwr": 0}

    async def boom(limit=50, tags=None):
        calls["remoteok"] += 1
        raise ConnectionError("remoteok down")

    async def wwr_ok(limit=50, category=None):
        calls["wwr"] += 1
        return []

    monkeypatch.setattr(up, "remote_ok_fetch_adapter", boom)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", wwr_ok)

    sources, errors = asyncio.run(core_fetch.fetch_sources("q", 5, browser=False))

    assert calls["remoteok"] == 2  # attempt + one retry, then skipped
    assert calls["wwr"] == 1
    assert "remoteok" in errors and "remoteok" not in sources
    assert "weworkremotely" in sources and "weworkremotely" not in errors


def _fetch_cfg(monkeypatch, tmp_path):
    cfg = tmp_path / "Config"
    (cfg / "Filters").mkdir(parents=True, exist_ok=True)
    (cfg / "Filters" / "WE_WORK_REMOTELY.md").write_text(WWR_MD, encoding="utf-8")
    (cfg / "MATCH_FILTER.md").write_text(
        "# Match rubric (test fixture)\n\n"
        "| Dimension | Weight |\n|---|---|\n"
        "| Profile fit | 40% |\n| Tech match | 30% |\n\nMatch > 69%\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(cfg))
    monkeypatch.setattr(run_e2e, "_browser_available", lambda: False)
    return cfg


def test_cmd_fetch_summary_error_flag_and_terminal_skip(monkeypatch, tmp_path, no_sleep):
    from adapter_upwork import platform as up

    cfg = _fetch_cfg(monkeypatch, tmp_path)

    async def boom(limit=50, tags=None):
        raise ConnectionError("remoteok down")

    async def wwr(limit=50, category=None):
        # location fails the WWR hard filter (pass = "Anywhere in the World")
        return [{"url": "https://wwr.example/job/1", "title": "Bad geo job",
                 "location": "Europe only"}]

    monkeypatch.setattr(up, "remote_ok_fetch_adapter", boom)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", wwr)

    import notify
    monkeypatch.setattr(notify, "send_telegram", lambda *a, **k: None)

    decisions: list[tuple[str, FilterDecision]] = []
    real_filter_job = core_fetch.filter_job

    def recording_filter(job, source, **kwargs):
        decision = real_filter_job(job, source, **kwargs)
        decisions.append((source, decision))
        return decision

    monkeypatch.setattr(core_fetch, "filter_job", recording_filter)

    rc = asyncio.run(run_e2e.cmd_fetch(SimpleNamespace(query="test query", limit=1)))
    assert rc == 0

    run_dirs = sorted(p for p in (cfg / "runs").glob("*") if p.is_dir())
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
    dead = json.loads((cfg / "dead_urls.json").read_text(encoding="utf-8"))
    assert dead["urls"] == ["https://wwr.example/job/1"]


def test_fetch_overflow_notifies_fails_soft(monkeypatch, tmp_path, no_sleep):
    from adapter_upwork import platform as up
    import filtering.pending as pp

    cfg = _fetch_cfg(monkeypatch, tmp_path)

    async def wwr(limit=50, category=None):
        # no location field → hard check UNKNOWN → pending (queue add)
        return [{"url": "https://wwr.example/job/2", "title": "No geo job"}]

    async def remoteok(limit=50, tags=None):
        return []

    monkeypatch.setattr(up, "remote_ok_fetch_adapter", remoteok)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", wwr)
    monkeypatch.setattr(pp, "MAX_PENDING", 0)

    sent: list[str] = []
    import notify
    monkeypatch.setattr(
        notify, "send_telegram", lambda *a, **k: sent.append(a[0] if a else "")
    )

    rc = asyncio.run(run_e2e.cmd_fetch(SimpleNamespace(query="test query", limit=1)))
    assert rc == 0
    assert any("overflow" in m for m in sent), sent
    pending = json.loads((cfg / "pending.json").read_text(encoding="utf-8"))
    assert len(pending["entries"]) == 1


# --- stage 5: variant B — hard-pass candidate mirrored into Pending ---

PASS_JOB = {
    "url": "https://wwr.example/job/pass-1",
    "title": "Good geo job",
    "location": "Anywhere in the World",
    "date": "just posted",
}


def _make_fetch_env(monkeypatch, tmp_path, events=None, seen_save_raises=False):
    """WWR-only fetch env; store-операции реальные на изолированном конфиге;
    опциональный журнал событий для проверки порядка pending → seen."""
    import dedup.store as ds
    from adapter_upwork import platform as up
    import filtering.pending as fp

    cfg = _fetch_cfg(monkeypatch, tmp_path)

    async def wwr(limit=50, category=None):
        return [dict(PASS_JOB)]

    async def remoteok(limit=50, tags=None):
        return []

    monkeypatch.setattr(up, "remote_ok_fetch_adapter", remoteok)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", wwr)

    real_add = fp.PendingStore.add
    real_mark = ds.DedupStore.mark_seen
    real_save = ds.DedupStore.save

    def rec_add(self, job, source, stage, reasons):
        if events is not None:
            events.append(("pending_add", (job.get("url"),)))
        return real_add(self, job, source, stage, reasons)

    def rec_mark(self, urls):
        if events is not None:
            events.append(("mark_seen", tuple(urls)))
        return real_mark(self, urls)

    def rec_save(self):
        if events is not None:
            events.append(("seen_save", ()))
        if seen_save_raises:
            raise OSError("seen store unreadable (simulated)")
        return real_save(self)

    monkeypatch.setattr(fp.PendingStore, "add", rec_add)
    monkeypatch.setattr(ds.DedupStore, "mark_seen", rec_mark)
    monkeypatch.setattr(ds.DedupStore, "save", rec_save)
    return tmp_path


def test_fetch_hard_pass_candidate_queued_before_seen(monkeypatch, tmp_path, no_sleep):
    """Variant B: кандидат попадает в Pending ДО mark_seen/save; очередь переживает
    fetch без report (дефект C закрыт)."""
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
    assert add_i < seen_i < save_i  # очередь зафиксирована до Seen
    cfg = tmp_path / "Config"
    pending = json.loads((cfg / "pending.json").read_text(encoding="utf-8"))
    assert len(pending["entries"]) == 1
    entry = pending["entries"][0]
    assert entry["url"] == PASS_JOB["url"]
    assert entry["stage"] == "match"
    assert any("awaiting agent score" in r for r in entry["reasons"])
    dead = json.loads((cfg / "dead_urls.json").read_text(encoding="utf-8"))
    assert PASS_JOB["url"] in dead["urls"]
    # candidates-артефакт всё ещё пишется для агента
    run_dirs = sorted(p for p in (cfg / "runs").glob("*") if p.is_dir())
    cands = json.loads((run_dirs[0] / "candidates.json").read_text(encoding="utf-8"))
    assert len(cands) == 1


def test_fetch_seen_save_failure_keeps_pending(monkeypatch, tmp_path, no_sleep):
    """Сбой seen-хранилища не теряет кандидата в очереди (fails-safe)."""
    _make_fetch_env(monkeypatch, tmp_path, seen_save_raises=True)
    rc = asyncio.run(run_e2e.cmd_fetch(SimpleNamespace(query="q", limit=1)))
    assert rc == 0  # fetch деградирует с предупреждением, не падая
    cfg = tmp_path / "Config"
    pending = json.loads((cfg / "pending.json").read_text(encoding="utf-8"))
    assert len(pending["entries"]) == 1  # очередь пережила сбой seen
    dead_path = cfg / "dead_urls.json"
    assert not dead_path.exists() or json.loads(
        dead_path.read_text(encoding="utf-8")
    )["urls"] == []


def test_repeat_fetch_idempotent(monkeypatch, tmp_path, no_sleep):
    """Повторный fetch того же job: seen блокирует повтор, очередь остаётся одиночной."""
    _make_fetch_env(monkeypatch, tmp_path)
    cfg = tmp_path / "Config"
    args = SimpleNamespace(query="q", limit=1)
    assert asyncio.run(run_e2e.cmd_fetch(args)) == 0
    first = json.loads((cfg / "pending.json").read_text(encoding="utf-8"))["entries"]
    assert len(first) == 1 and first[0]["attempts"] == 1
    assert asyncio.run(run_e2e.cmd_fetch(args)) == 0
    second = json.loads((cfg / "pending.json").read_text(encoding="utf-8"))["entries"]
    assert len(second) == 1
    assert second[0]["attempts"] == 1  # история не сбрасывается повтором