"""Вариант C (D-T035-1): BrowserSession-контракт + Upwork adapter-auth.

Проверяет: контракт сессии (protocol + транспортный обёртка), auth-логику Upwork
(logged-in / Cloudflare-moment / login-URL), singleton-фабрику сессии и отсутствие
остаточных вызовов SharedBrowser-логина в Upwork tools.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from adapter_upwork.auth import UpworkAuthenticator, ensure_upwork_login
from adapter_upwork.browser.client import UpworkBrowser, get_upwork_session
from shared_browser.session import BrowserSession, PlaywrightBrowserSession

TOOLS = Path(__file__).resolve().parents[1] / "src" / "adapter_upwork" / "tools"


class StubPage:
    def __init__(self, title: str, url: str):
        self._title = title
        self.url = url

    async def goto(self, url: str, wait_until: str = "domcontentloaded"):
        return None

    async def title(self) -> str:
        return self._title

    async def content(self) -> str:
        return "<html></html>"


class StubSession:
    def __init__(self, page: StubPage):
        self._page = page

    async def page(self):
        return self._page

    async def goto(self, url, wait_until="domcontentloaded"):
        return await self._page.goto(url, wait_until)

    async def title(self):
        return await self._page.title()

    async def url(self):
        return self._page.url

    async def html(self):
        return await self._page.content()

    async def close(self):
        return None


def _auth(polls=1, delay=0.0):
    return UpworkAuthenticator(settle_polls=polls, poll_delay=delay)


def test_session_protocol_implementations():
    assert isinstance(StubSession(StubPage("t", "u")), BrowserSession)
    assert isinstance(PlaywrightBrowserSession(object()), BrowserSession)
    assert isinstance(get_upwork_session(), BrowserSession)


def test_authenticator_logged_in():
    session = StubSession(StubPage("Find Work | Upwork",
                                   "https://www.upwork.com/nx/find-work/best-matches"))
    assert asyncio.run(_auth().is_logged_in(session)) is True
    assert asyncio.run(ensure_upwork_login(session)) is True


def test_authenticator_cloudflare_moment_not_logged_in():
    session = StubSession(StubPage("Just a moment...",
                                   "https://www.upwork.com/nx/find-work/best-matches"))
    assert asyncio.run(_auth().is_logged_in(session)) is False
    with pytest.raises(RuntimeError):
        asyncio.run(ensure_upwork_login(session))


def test_authenticator_login_url_not_logged_in():
    session = StubSession(StubPage("Upwork Login",
                                   "https://www.upwork.com/login"))
    assert asyncio.run(_auth().is_logged_in(session)) is False


def test_factory_singleton():
    assert get_upwork_session() is get_upwork_session()


def test_tools_use_session_and_adapter_auth():
    for name in ("profile.py", "messages.py", "proposals.py", "contracts.py", "jobs.py"):
        src = (TOOLS / name).read_text(encoding="utf-8")
        assert "get_upwork_session" in src, name
        assert "from ..browser.client import get_browser" not in src, name
        if name != "jobs.py":
            assert "ensure_upwork_login(session)" in src, name
            assert "browser.ensure_logged_in" not in src, name