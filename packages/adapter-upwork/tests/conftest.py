"""Pytest fixtures for adapter-upwork tests (T046: миграция из packages/upwork-mcp)."""
import pytest_asyncio


@pytest_asyncio.fixture
async def browser():
    """Create browser instance for tests (обёртка UpworkBrowser адаптера)."""
    from adapter_upwork.browser.client import UpworkBrowser

    b = UpworkBrowser(headless=True, timeout=30000)
    yield b
    await b.close()