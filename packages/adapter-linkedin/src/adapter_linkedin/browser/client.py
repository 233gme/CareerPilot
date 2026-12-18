"""LinkedIn browser client using shared-browser."""

import asyncio
from pathlib import Path
from shared_browser.client import get_browser, close_browser

PROFILE_DIR = Path.home() / ".upwork-mcp" / "opera-profile"
CDP_PORT = 9222


class LinkedInBrowser:
    """Manages browser instance for LinkedIn automation via CDP.

    Wraps shared-browser for backward compatibility.
    """

    def __init__(self, headless: bool = False, timeout: int = 30000):
        self.headless = headless
        self.timeout = timeout
        self._browser = None
        self._started = False
        self._session_cookie = None

    async def start(self):
        if self._started and self._browser:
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
        page = await self.get_page()
        try:
            await page.goto("https://www.linkedin.com/jobs/", wait_until="domcontentloaded")
            for _ in range(5):
                await asyncio.sleep(2)
                title = await page.title()
                if "moment" not in title.lower():
                    break
            if "moment" in title.lower():
                return False
            if "login" in page.url.lower():
                return False
            return True
        except Exception:
            return False

    async def navigate(self, url: str, wait_until: str = "domcontentloaded"):
        return await self._browser.navigate(url, wait_until=wait_until)

    async def extract_text(self, selector: str, default: str = ""):
        return await self._browser.extract_text(selector, default)

    async def extract_texts(self, selector: str):
        return await self._browser.extract_texts(selector)

    async def get_page_content(self):
        return await self._browser.get_page_content()


_browser: LinkedInBrowser | None = None


def get_linkedIn_browser(headless: bool = False, timeout: int = 30000) -> LinkedInBrowser:
    global _browser
    if _browser is None:
        _browser = LinkedInBrowser(headless=headless, timeout=timeout)
    return _browser


async def close_browser():
    global _browser
    if _browser:
        await _browser.close()
        _browser = None
