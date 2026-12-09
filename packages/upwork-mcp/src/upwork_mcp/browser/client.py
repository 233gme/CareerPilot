"""Browser client for Upwork automation via shared-browser."""

import asyncio
from pathlib import Path

# Import shared browser
from shared_browser.client import get_browser

PROFILE_DIR = Path.home() / ".upwork-mcp" / "opera-profile"
CDP_PORT = 9222


# Keep backward compatibility — wrap shared-browser
class UpworkBrowser:
    """Upwork-specific browser (wraps shared-browser)."""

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
        """Check if user is authenticated on Upwork."""
        sb = get_browser(browser_type="opera", profile_dir=PROFILE_DIR, cdp_port=CDP_PORT)
        page = await sb.get_page()
        try:
            await page.goto("https://www.upwork.com/nx/find-work/best-matches", wait_until="domcontentloaded")
            for _ in range(10):
                await asyncio.sleep(2)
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
        except Exception as e:
            print(f"Login check error: {e}")
            return False

    async def ensure_logged_in(self):
        if not await self.is_logged_in():
            raise RuntimeError(
                "Not logged in to Upwork. Run 'uvx upwork-mcp --login' to authenticate."
            )
        return True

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
