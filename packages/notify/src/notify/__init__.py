"""Telegram notifications for CareerPilot.

Credentials come from environment variables only:
- CAREERPILOT_TG_BOT_TOKEN — bot token
- CAREERPILOT_TG_CHAT_ID — target chat id

When either is missing, send() returns False and logs a warning to stderr —
callers must never crash the pipeline because notifications are unavailable.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request

BOT_TOKEN_ENV = "CAREERPILOT_TG_BOT_TOKEN"
CHAT_ID_ENV = "CAREERPILOT_TG_CHAT_ID"
API_URL = "https://api.telegram.org/bot{token}/sendMessage"


def _config() -> tuple[str, str] | None:
    token = os.environ.get(BOT_TOKEN_ENV, "").strip()
    chat_id = os.environ.get(CHAT_ID_ENV, "").strip()
    if not token or not chat_id:
        token, chat_id = _from_hermes_env()
    if not token or not chat_id:
        return None
    return token, chat_id


def _from_hermes_env() -> tuple[str, str]:
    """Fallback: read CAREERPILOT_TG_* from ~/.hermes/.env (where the user
    keeps the credentials). Dependency-free KEY=*** parse."""
    path = os.path.expanduser("~/.hermes/.env")
    values: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        return "", ""
    return values.get(BOT_TOKEN_ENV, ""), values.get(CHAT_ID_ENV, "")


def send_telegram(text: str, timeout: int = 10) -> bool:
    """Send a plain-text Telegram message. Returns True on accepted send.

    Never raises: missing config or network errors return False.
    """
    config = _config()
    if config is None:
        print(
            f"notify: {BOT_TOKEN_ENV}/{CHAT_ID_ENV} not set — message dropped: {text[:80]}",
            file=sys.stderr,
        )
        return False
    token, chat_id = config
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode()
    request = urllib.request.Request(
        API_URL.format(token=token),
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            body = json.loads(resp.read().decode())
            return bool(body.get("ok"))
    except Exception as exc:  # network/API errors must not break the pipeline
        print(f"notify: send failed: {exc}", file=sys.stderr)
        return False