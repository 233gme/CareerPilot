"""Tests for the Opera CDP gate and degraded fetch (scripts/run_e2e.py)."""

import asyncio

import ensure_opera
import run_e2e


def _stub(items):
    async def fn(*args, **kwargs):
        return items
    return fn


def test_fetch_all_degraded_skips_browser_sources(monkeypatch):
    from adapter_linkedin import platform as li
    from adapter_upwork import platform as up
    from careerpilot_core import fetch as core_fetch

    async def stub_up(query, **k):
        return [{"url": "up"}]

    async def stub_li(req):
        return {"success": True, "data": [{"url": "li"}]}

    async def stub_ro(limit=50, tags=None):
        return [{"url": "ro"}]

    async def stub_wwr(limit=50, category=None):
        return [{"url": "wwr"}]

    monkeypatch.setattr(up, "search_jobs_adapter", stub_up)
    monkeypatch.setattr(li, "search_jobs_direct_adapter", stub_li)
    monkeypatch.setattr(up, "remote_ok_fetch_adapter", stub_ro)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", stub_wwr)

    sources, errors = asyncio.run(core_fetch.fetch_sources("q", 1, browser=False))
    assert set(sources) == {"remoteok", "weworkremotely"}
    assert errors == {}

    sources, errors = asyncio.run(core_fetch.fetch_sources("q", 1, browser=True))
    assert set(sources) == {"upwork", "linkedin", "remoteok", "weworkremotely"}
    assert errors == {}


def test_failing_source_retried_once_then_skipped(monkeypatch):
    from adapter_linkedin import platform as li
    from adapter_upwork import platform as up
    from careerpilot_core import fetch as core_fetch

    attempts = {"n": 0}

    async def dead(*args, **kwargs):
        attempts["n"] += 1
        raise ConnectionError("browser gone")

    async def stub_li(req):
        return {"success": True, "data": [{"url": "li"}]}

    async def stub_ro(limit=50, tags=None):
        return [{"url": "ro"}]

    async def stub_wwr(limit=50, category=None):
        return [{"url": "wwr"}]

    monkeypatch.setattr(up, "search_jobs_adapter", dead)
    monkeypatch.setattr(li, "search_jobs_direct_adapter", stub_li)
    monkeypatch.setattr(up, "remote_ok_fetch_adapter", stub_ro)
    monkeypatch.setattr(up, "weworkremotely_fetch_adapter", stub_wwr)
    monkeypatch.setattr(core_fetch.asyncio, "sleep", _no_sleep)

    sources, errors = asyncio.run(core_fetch.fetch_sources("q", 1, browser=True))
    assert attempts["n"] == 2  # exactly one retry
    assert "upwork" not in sources and "upwork" in errors
    assert set(sources) == {"linkedin", "remoteok", "weworkremotely"}


async def _no_sleep(_seconds):
    return None


def test_ensure_opera_alive(monkeypatch):
    monkeypatch.setattr(ensure_opera, "cdp_alive", lambda timeout=3: True)
    monkeypatch.setattr(
        ensure_opera, "restart_opera",
        lambda wait=45: pytest_fail("restart must not run when CDP is alive"),
    )
    assert ensure_opera.main() == 0


def pytest_fail(msg):
    raise AssertionError(msg)


def test_ensure_opera_dead_returns_1(monkeypatch):
    monkeypatch.setattr(ensure_opera, "cdp_alive", lambda timeout=3: False)
    monkeypatch.setattr(ensure_opera, "restart_opera", lambda wait=45: False)
    assert ensure_opera.main() == 1


def test_ensure_opera_dead_but_restart_ok(monkeypatch):
    states = {"n": 0}

    def fake_cdp(timeout=3):
        states["n"] += 1
        return states["n"] > 1  # first check dead, after restart alive

    monkeypatch.setattr(ensure_opera, "cdp_alive", fake_cdp)
    monkeypatch.setattr(ensure_opera, "restart_opera", lambda wait=45: fake_cdp())
    assert ensure_opera.main() == 0