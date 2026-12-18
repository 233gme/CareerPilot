"""BrowserSession — нейтральный контракт браузерной сессии (переходный, заметки 003).

Контракт описывает операции с браузерной страницей/сессией БЕЗ платформенной логики
и без привязки к конкретному браузеру/механизму автоматизации (CDP/Playwright/WebDriver).
Реализации: `PlaywrightBrowserSession` (транспортный обёртка над `SharedBrowser`) и
адаптерные сессии (например, `UpworkBrowser` в adapter-upwork). Авторизация/логин —
ответственность адаптера (adapter-auth), НЕ SharedBrowser и НЕ этого контракта.
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class BrowserSession(Protocol):
    """Минимальный контракт сессии, необходимый текущим вызовам CareerPilot."""

    async def page(self) -> Any:
        """Playwright Page (переходная совместимость с существующим Page API)."""
        ...

    async def goto(self, url: str, wait_until: str = "domcontentloaded") -> Any:
        ...

    async def title(self) -> str:
        ...

    async def url(self) -> str:
        ...

    async def html(self) -> str:
        ...

    async def close(self) -> None:
        ...


class PlaywrightBrowserSession:
    """Транспортный обёртка над SharedBrowser; платформенной логики не содержит."""

    def __init__(self, browser_client):
        self._sb = browser_client

    async def page(self):
        return await self._sb.get_page()

    async def goto(self, url: str, wait_until: str = "domcontentloaded"):
        page = await self._sb.get_page()
        return await page.goto(url, wait_until=wait_until)

    async def title(self) -> str:
        page = await self._sb.get_page()
        return await page.title()

    async def url(self) -> str:
        page = await self._sb.get_page()
        return page.url

    async def html(self) -> str:
        return await self._sb.get_page_content()

    async def close(self) -> None:
        await self._sb.close()