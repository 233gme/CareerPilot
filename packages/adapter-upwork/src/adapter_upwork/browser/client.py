"""Browser client for Upwork automation via shared-browser.

Вариант C (D-T035-1): UpworkBrowser реализует нейтральный BrowserSession-контракт
(shared_browser.session) и делегирует авторизацию UpworkAuthenticator (adapter-auth).
SharedBrowser остаётся транспортом без платформенной логики логина.
"""

import asyncio
from pathlib import Path

# Import shared browser
from shared_browser.client import get_browser
from shared_browser.session import BrowserSession

from ..auth import UpworkAuthenticator

PROFILE_DIR = Path.home() / ".upwork-mcp" / "opera-profile"
CDP_PORT = 9222

_AUTH = UpworkAuthenticator()


# Keep backward compatibility — wrap shared-browser
class UpworkBrowser:
    """Upwork-specific browser: BrowserSession-контракт + legacy-методы."""

    def __init__(self, headless: bool = False, timeout: int = 30000):
        self.timeout = timeout
        self._browser = None
        self._started = False

    async def start(self):
        if self._started:
            return await self._browser.get_page()
        self._browser = get_browser(
            browser_type="opera",
            profile_dir=PROFILE_DIR,
            cdp_port=CDP_PORT,
            timeout=self.timeout,
        )
        self._started = True
        return await self._browser.get_page()

    async def get_page(self):
        if not self._started or not self._browser:
            return await self.start()
        return await self._browser.get_page()

    async def close(self):
        if self._browser:
            await self._browser.close()
            self._browser = None
        self._started = False

    async def is_logged_in(self):
        """Check if user is authenticated on Upwork (делегировано adapter-auth)."""
        return await _AUTH.is_logged_in(self)

    async def ensure_logged_in(self):
        return await _AUTH.ensure_logged_in(self)

    # --- BrowserSession contract (shared_browser.session) ---
    async def page(self):
        return await self.get_page()

    async def goto(self, url: str, wait_until: str = "domcontentloaded"):
        page = await self.get_page()
        return await page.goto(url, wait_until=wait_until)

    async def title(self) -> str:
        page = await self.get_page()
        return await page.title()

    async def url(self) -> str:
        page = await self.get_page()
        return page.url

    async def html(self) -> str:
        page = await self.get_page()
        return await page.content()

    async def navigate(self, url: str, wait_until: str = "domcontentloaded"):
        return await self._browser.navigate(url, wait_until=wait_until)

    async def wait_for_selector(self, selector: str, timeout: int | None = None):
        return await self._browser.wait_for_selector(selector, timeout=timeout)

    async def extract_text(self, selector: str, default: str = ""):
        return await self._browser.extract_text(selector, default)

    async def extract_texts(self, selector: str):
        return await self._browser.extract_texts(selector)

    async def extract_attribute(self, selector: str, attribute: str, default: str = ""):
        return await self._browser.extract_attribute(selector, attribute, default)


# Keep backward compatibility functions
def _check_cdp_running(port=CDP_PORT):
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


async def _start_browser_opera():
    from shared_browser.client import start_browser as sb_start
    return await sb_start(
        browser_type="opera",
        profile_dir=PROFILE_DIR,
        cdp_port=CDP_PORT,
    )


async def close_browser():
    """Close the shared browser instance."""
    from shared_browser.client import close_browser as sb_close
    await sb_close()


is_chrome_running_with_debug = _check_cdp_running
start_chrome_with_debug = _start_browser_opera
find_chrome = lambda: __import__('shared_browser', fromlist=['find_browser']).find_browser('opera')

_UPWORK_SESSION: UpworkBrowser | None = None


def get_upwork_session() -> BrowserSession:
    """Единая точка получения Upwork-сессии (BrowserSession-контракт, singleton).

    Tools используют сессию + adapter-auth (ensure_upwork_login), а не SharedBrowser
    напрямую (устранение D-T035-1).
    """
    global _UPWORK_SESSION
    if _UPWORK_SESSION is None:
        _UPWORK_SESSION = UpworkBrowser()
    return _UPWORK_SESSION
