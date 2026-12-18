"""Upwork adapter-auth — проверка авторизации и логика входа на Upwork (вариант C, D-T035-1).

Логика сессии/логина — ответственность Upwork-адаптера; SharedBrowser остаётся чистым
транспортом (без платформенной авторизации). Логика перенесена из UpworkBrowser.is_logged_in
без изменения поведения (best-matches poll + Cloudflare/login-URL проверки).
"""
from __future__ import annotations

import asyncio

UPWORK_LOGIN_CHECK_URL = "https://www.upwork.com/nx/find-work/best-matches"


class UpworkAuthenticator:
    """Проверяет авторизацию Upwork через BrowserSession-контракт."""

    def __init__(self, settle_polls: int = 10, poll_delay: float = 2.0):
        self.settle_polls = settle_polls
        self.poll_delay = poll_delay

    async def is_logged_in(self, session) -> bool:
        """True если пользователь аутентифицирован на Upwork (как в legacy-проверке)."""
        try:
            page = await session.page()
            await page.goto(UPWORK_LOGIN_CHECK_URL, wait_until="domcontentloaded")
            for _ in range(self.settle_polls):
                await asyncio.sleep(self.poll_delay)
                title = await page.title()
                if "moment" not in title.lower():
                    break
            current_url = page.url.lower()
            title = await page.title()
            if "moment" in title.lower():
                print("Cloudflare challenge detected. Please solve it in the browser window.")
                return False
            if "login" in current_url or "ab/account-security" in current_url:
                return False
            return True
        except Exception as e:  # noqa: BLE001
            print(f"Login check error: {e}")
            return False

    async def ensure_logged_in(self, session) -> bool:
        if not await self.is_logged_in(session):
            raise RuntimeError(
                "Not logged in to Upwork. Authenticate in the Opera profile used by CareerPilot."
            )
        return True


_AUTHENTICATOR = UpworkAuthenticator()


async def ensure_upwork_login(session) -> bool:
    """Единая точка входа tools: проверка логина через adapter-auth."""
    return await _AUTHENTICATOR.ensure_logged_in(session)