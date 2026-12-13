"""Unified Cloudflare guard for ALL sources (workflow rule, 2026-12-12).

Rule (user decision 2026-12-12): when a Cloudflare verification is hit on any
platform (Upwork, LinkedIn, RemoteOK, WWR, ...):
1. send a Telegram notification (packages/notify; env CAREERPILOT_TG_*),
2. retry twice within a five-minute window (90s + 120s),
3. if the challenge is not cleared, return the challenge result so the caller
   moves on — never block the pipeline indefinitely.

The same algorithm is used by every platform tool; detection lives here once.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from notify import send_telegram

# Two retries inside a five-minute window (90 + 120 = 210s < 300s).
CF_RETRY_WAITS_S = (90, 120)

# Codes used by platform detectors (upwork utils.py uses 'bot_challenge';
# 'soft_block' = empty listing on a live search, user decision 2026-12-13)
CF_CODES = frozenset({"cloudflare", "bot_challenge", "soft_block"})


def is_cloudflare(result: Any) -> bool:
    """True when a tool result is a Cloudflare challenge marker.

    Handles browser tools (dict or [dict]) and urllib fetches ([{...}]).
    """
    if isinstance(result, dict):
        return result.get("code") in CF_CODES
    if isinstance(result, list) and result and isinstance(result[0], dict):
        return result[0].get("code") in CF_CODES
    return False


def is_cloudflare_html(html: str) -> bool:
    """Detect challenge markers in raw HTML (for urllib-based fetches)."""
    low = (html or "").lower()
    return any(
        marker in low
        for marker in ("cf-browser-verification", "cf-turnstile", "checking your browser", "just a moment")
    )


async def with_cloudflare_retry(
    factory: Callable[[], Awaitable[Any]], source: str
) -> Any:
    """Run `factory()`; on a Cloudflare challenge notify, retry twice (≤5 min),
    then give up and return the challenge result (caller moves on)."""
    result = await factory()
    if not is_cloudflare(result):
        return result

    first = result[0] if isinstance(result, list) and result else result
    reason = str(first.get("error") or "") if isinstance(first, dict) else ""
    send_telegram(
        f"CareerPilot: block/challenge on {source}"
        + (f": {reason}" if reason else "")
        + f". Retrying {len(CF_RETRY_WAITS_S)} times within 5 minutes."
    )
    for wait in CF_RETRY_WAITS_S:
        await asyncio.sleep(wait)
        result = await factory()
        if not is_cloudflare(result):
            return result

    send_telegram(
        f"CareerPilot: Cloudflare on {source} not cleared after retries — moving on."
    )
    return result