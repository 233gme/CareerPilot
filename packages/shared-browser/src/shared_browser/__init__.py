"""Shared browser client for MCP servers."""

from .client import (
    SharedBrowser,
    get_browser,
    close_browser,
    find_browser,
    is_browser_running,
    start_browser,
)

__all__ = [
    "SharedBrowser",
    "get_browser",
    "close_browser",
    "find_browser",
    "is_browser_running",
    "start_browser",
]
