"""Shared browser client for MCP servers.

Only Opera is supported for this project. Chrome/Chromium are forbidden.
Connects to Opera via CDP (port 9222 by default).
"""

import asyncio
import os
from pathlib import Path
from typing import Any
from patchright.async_api import async_playwright, Browser, BrowserContext, Page

CDP_PORT = 9222

# Common CDP ports to try
CDP_PORTS = [9225, 9222, 64544, 9223, 9224, 9225]


def find_cdp_port() -> int | None:
    """Find running Opera CDP port.
    
    Only Opera is allowed for this project.
    """
    import subprocess
    import urllib.request

    result = subprocess.run(
        ['lsof', '-i', 'TCP', '-nP'],
        capture_output=True, text=True
    )
    for line in result.stdout.split('\n'):
        if '(LISTEN)' not in line:
            continue
        parts = line.split()
        for p in parts:
            if ':' not in p:
                continue
            try:
                port = int(p.split(':')[-1])
            except ValueError:
                continue
            if not (port in CDP_PORTS or 9000 <= port <= 9999):
                continue
            for proc_part in parts:
                # Only match Opera processes
                if 'opera' in proc_part.lower():
                    try:
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:{port}/json/version", timeout=2
                        ) as resp:
                            data = resp.read().decode()
                            if 'webSocketDebuggerUrl' in data:
                                return port
                    except Exception:
                        pass
    return None

# Browser executable paths — ONLY OPERA IS ALLOWED
BROWSER_PATHS = {
    "opera": [
        "/Applications/Opera.app/Contents/MacOS/Opera",
        "/usr/bin/opera",
        "/usr/bin/opera-stable",
    ],
    # chrome/chromium are FORBIDDEN for this project
}


def find_browser(browser_type: str = "opera") -> str | None:
    """Find Opera browser executable on system.
    
    Only Opera is allowed for this project. Chrome/Chromium are forbidden.
    """
    if browser_type.lower() != "opera":
        raise ValueError(
            f"Browser type '{browser_type}' is not allowed. "
            "Only 'opera' is permitted for this project."
        )
    
    paths = BROWSER_PATHS.get("opera", [])
    for path in paths:
        if os.path.exists(path):
            return path
    return None


def is_browser_running(cdp_port: int = CDP_PORT) -> bool:
    """Check if browser with CDP debug port is running."""
    import urllib.request
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json/version", timeout=2
        ) as resp:
            return resp.status == 200
    except Exception:
        return False


async def start_browser(
    browser_type: str = "opera",
    profile_dir: Path | None = None,
    cdp_port: int = CDP_PORT,
) -> bool:
    """Start Opera browser with remote debugging enabled.
    
    Only Opera is allowed for this project. Chrome/Chromium are forbidden.
    """
    if browser_type.lower() != "opera":
        raise ValueError(
            f"Browser type '{browser_type}' is not allowed. "
            "Only 'opera' is permitted for this project."
        )
    
    import subprocess

    browser_path = find_browser(browser_type)
    if not browser_path:
        return False

    if profile_dir:
        profile_dir.mkdir(parents=True, exist_ok=True)

    args = [
        browser_path,
        f"--remote-debugging-port={cdp_port}",
    ]
    if profile_dir:
        args.append(f"--user-data-dir={profile_dir}")
    args.extend(["--no-first-run", "--no-default-browser-check"])

    subprocess.Popen(
        args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    for _ in range(10):
        if is_browser_running(cdp_port):
            return True
        await asyncio.sleep(0.5)

    return is_browser_running(cdp_port)


class SharedBrowser:
    """Browser client for MCP servers.

    Only Opera is supported. Connects to Opera via CDP.
    All MCP servers can share a single instance.

    Args:
        browser_type: 'opera' (only supported value)
        profile_dir: Browser profile directory
        cdp_port: CDP debug port (default 9222)
        timeout: Default timeout in ms (default 30000)
    """

    def __init__(
        self,
        browser_type: str = "opera",
        profile_dir: Path | None = None,
        cdp_port: int = CDP_PORT,
        timeout: int = 30000,
    ):
        self.browser_type = browser_type
        self.profile_dir = profile_dir
        self.cdp_port = cdp_port
        self.timeout = timeout
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._started = False

    async def start(self) -> Page:
        """Connect to browser via CDP or launch a new browser."""
        if self._started and self._page:
            return self._page

        # Try CDP connection: use configured port, then auto-detect
        port_to_try = self.cdp_port
        if not is_browser_running(port_to_try):
            auto_port = find_cdp_port()
            if auto_port:
                port_to_try = auto_port
                self.cdp_port = auto_port

        if is_browser_running(port_to_try):
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.connect_over_cdp(
                f"http://127.0.0.1:{self.cdp_port}"
            )

            contexts = self._browser.contexts
            if contexts:
                self._context = contexts[0]
                self._page = (
                    self._context.pages[0]
                    if self._context.pages
                    else await self._context.new_page()
                )
            else:
                self._context = await self._browser.new_context()
                self._page = await self._context.new_page()

            self._page.set_default_timeout(self.timeout)
            self._started = True
            return self._page

        # No fallback — Opera with CDP is required
        raise RuntimeError(
            f"Opera with CDP not available on port {self.cdp_port}. "
            "Start Opera with --remote-debugging-port=9222 before running."
        )

    async def get_page(self) -> Page:
        """Get or create page instance."""
        if not self._started or not self._page:
            return await self.start()
        return self._page

    async def close(self):
        """Disconnect from browser (doesn't close browser)."""
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._started = False

    async def navigate(self, url: str, wait_until: str = "domcontentloaded") -> Page:
        """Navigate to URL and return page."""
        page = await self.get_page()
        await page.goto(url, wait_until=wait_until)
        return page

    async def wait_for_selector(self, selector: str, timeout: int | None = None) -> Any:
        """Wait for element to appear."""
        page = await self.get_page()
        return await page.wait_for_selector(selector, timeout=timeout or self.timeout)

    async def extract_text(self, selector: str, default: str = "") -> str:
        """Extract text content from selector."""
        page = await self.get_page()
        try:
            element = await page.query_selector(selector)
            if element:
                return (await element.text_content() or "").strip()
        except Exception:
            pass
        return default

    async def extract_texts(self, selector: str) -> list[str]:
        """Extract text from all matching elements."""
        page = await self.get_page()
        elements = await page.query_selector_all(selector)
        texts = []
        for el in elements:
            text = await el.text_content()
            if text:
                texts.append(text.strip())
        return texts

    async def extract_attribute(self, selector: str, attribute: str, default: str = "") -> str:
        """Extract attribute value from selector."""
        page = await self.get_page()
        try:
            element = await page.query_selector(selector)
            if element:
                return (await element.get_attribute(attribute)) or default
        except Exception:
            pass
        return default

    async def get_page_content(self) -> str:
        """Get full page HTML content."""
        page = await self.get_page()
        return await page.content()


# Global browser instance
_browser: SharedBrowser | None = None


def get_browser(
    browser_type: str = "opera",
    profile_dir: Path | None = None,
    cdp_port: int = CDP_PORT,
    timeout: int = 30000,
) -> SharedBrowser:
    """Get or create global browser instance."""
    global _browser
    if _browser is None:
        _browser = SharedBrowser(
            browser_type=browser_type,
            profile_dir=profile_dir,
            cdp_port=cdp_port,
            timeout=timeout,
        )
    return _browser


async def close_browser():
    """Close global browser instance."""
    global _browser
    if _browser:
        await _browser.close()
        _browser = None
