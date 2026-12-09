"""Tests for browser client."""

import pytest
from pathlib import Path


@pytest.mark.asyncio
async def test_profile_dir_exists():
    """Test that profile directory can be created."""
    from upwork_mcp.browser.client import PROFILE_DIR

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    assert PROFILE_DIR.exists()


@pytest.mark.asyncio
async def test_browser_launch(browser):
    """Test that browser can launch."""
    page = await browser.start()
    assert page is not None


@pytest.mark.asyncio
async def test_browser_navigation(browser):
    """Test that browser can navigate."""
    page = await browser.start()
    await page.goto("https://www.upwork.com")
    title = await page.title()
    assert "Upwork" in title or "Work" in title


@pytest.mark.asyncio
async def test_browser_close(browser):
    """Test that browser closes cleanly."""
    await browser.start()
    await browser.close()
    assert browser._page is None
    assert browser._context is None


@pytest.mark.asyncio
async def test_start_chrome_from_running_loop(monkeypatch):
    """Regression: start_chrome_with_debug() must work when called from inside a
    running event loop (Python 3.14 raises 'This event loop is already running'
    for run_until_complete on the live loop).

    Uses mocks so no real Chrome process is spawned.
    """
    from upwork_mcp.browser import client

    state = {"popen": False, "polls": 0}

    monkeypatch.setattr(client, "find_chrome", lambda: "/fake/chrome")

    class _FakePopen:
        def __init__(self, *args, **kwargs):
            state["popen"] = True

    monkeypatch.setattr(client.subprocess, "Popen", _FakePopen)

    def _fake_is_running():
        # First poll: Chrome not up yet (forces one sleep iteration), then ready.
        state["polls"] += 1
        return state["polls"] >= 2

    monkeypatch.setattr(client, "is_chrome_running_with_debug", _fake_is_running)

    assert await client.start_chrome_with_debug() is True
    assert state["popen"] is True
