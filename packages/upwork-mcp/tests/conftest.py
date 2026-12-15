"""Pytest configuration and fixtures for Upwork MCP tests."""

import pytest
import pytest_asyncio
from pathlib import Path
import sys

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


@pytest_asyncio.fixture
async def browser():
    """Create browser instance for tests."""
    from upwork_mcp.browser.client import UpworkBrowser

    browser = UpworkBrowser(headless=True, timeout=30000)
    yield browser
    await browser.close()
