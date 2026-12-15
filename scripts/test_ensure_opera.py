"""Tests for the Opera CDP gate and degraded fetch (scripts/run_e2e.py)."""

import asyncio

import ensure_opera
import run_e2e


def _stub(items):
    async def fn(*args, **kwargs):
        return items
    return fn


def test_fetch_all_degraded_skips_browser_sources(monkeypatch):
    import linkedin_mcp.tools.jobs as lj
    import upwork_mcp.tools.jobs as uj
    import upwork_mcp.tools.remote_boards as rb

    monkeypatch.setattr(uj, "search_jobs", _stub([{"url": "up"}]))
    monkeypatch.setattr(lj, "search_jobs", _stub([{"url": "li"}]))
    monkeypatch.setattr(rb, "fetch_remoteok", _stub([{"url": "ro"}]))
    monkeypatch.setattr(rb, "fetch_weworkremotely", _stub([{"url": "wwr"}]))

    sources = asyncio.run(run_e2e.fetch_all("q", 1, browser=False))
    assert set(sources) == {"remoteok", "weworkremotely"}

    sources = asyncio.run(run_e2e.fetch_all("q", 1, browser=True))
    assert set(sources) == {"upwork", "linkedin", "remoteok", "weworkremotely"}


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