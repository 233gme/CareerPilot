"""Tests for browser client (live Opera CDP; browser tests skipped when :9222 is down)."""

import urllib.request

import pytest
from pathlib import Path

CDP_URL = "http://127.0.0.1:9222/json/version"


def _cdp_alive() -> bool:
    try:
        with urllib.request.urlopen(CDP_URL, timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


requires_cdp = pytest.mark.skipif(
    not _cdp_alive(), reason="Opera CDP :9222 unavailable"
)


@pytest.mark.asyncio
async def test_profile_dir_exists():
    """Test that profile directory can be created."""
    from upwork_mcp.browser.client import PROFILE_DIR

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    assert PROFILE_DIR.exists()


@requires_cdp
@pytest.mark.asyncio
async def test_browser_launch(browser):
    """Test that browser can launch."""
    page = await browser.start()
    assert page is not None


@requires_cdp
@pytest.mark.asyncio
async def test_browser_navigation(browser):
    """Navigation works (neutral page: upwork.com may serve a CF challenge)."""
    page = await browser.start()
    await page.goto("https://example.com")
    title = await page.title()
    assert "Example" in title


@requires_cdp
@pytest.mark.asyncio
async def test_browser_close(browser):
    """Test that browser closes cleanly."""
    await browser.start()
    await browser.close()
    assert browser._browser is None
    assert not browser._started
