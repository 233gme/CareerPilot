"""Deduplication store for job URLs.

Persists seen URLs to ``dead_urls.json`` (Obsidian Config folder by default).
Schema (IDEA.md §8): ``{"last_search": <iso|null>, "urls": [...]}``.

Both upwork-mcp and linkedin-mcp write to the same file, so saves are atomic
(tmp file + ``os.replace``). Concurrent writers are rare (cron 30 min + manual
runs); last writer wins.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

# Default Obsidian Config dir; override with CAREERPILOT_CONFIG_DIR env var
# or an explicit path argument.
DEFAULT_CONFIG_DIR = (
    Path.home()
    / "Library/Mobile Documents/iCloud~md~obsidian/Documents/Agent/CareerPilot/Config"
)

# Keep the file bounded: most recent N URLs win.
MAX_URLS = 5000


def normalize_url(url: str) -> str:
    """Canonical form for dedup: no query string, no fragment, no trailing slash.

    LinkedIn URLs carry tracking params (?trk=...) that differ per search but
    point to the same job; Upwork job URLs are stable paths.
    """
    if not url:
        return ""
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


class DedupStore:
    """Seen-URLs store with load / filter_new / mark_seen / save lifecycle."""

    def __init__(self, path: str | Path | None = None):
        if path is not None:
            self.path = Path(path)
        else:
            base = os.environ.get("CAREERPILOT_CONFIG_DIR")
            self.path = Path(base) / "dead_urls.json" if base else DEFAULT_CONFIG_DIR / "dead_urls.json"
        self._urls: list[str] = []
        self._seen: set[str] = set()
        self._last_search: str | None = None
        self._read_failed = False
        self._load()

    # --- lifecycle -----------------------------------------------------

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            urls = [u for u in raw.get("urls", []) if isinstance(u, str)]
            self._urls = urls
            self._seen = {normalize_url(u) for u in urls}
            self._last_search = raw.get("last_search")
        except json.JSONDecodeError:
            # Genuinely corrupt file: keep a backup, start fresh.
            try:
                self.path.rename(self.path.with_suffix(".json.bak"))
            except OSError:
                pass
            self._urls, self._seen, self._last_search = [], set(), None
        except OSError as exc:
            # Transient read failure (e.g. iCloud dataless stub): the file may
            # be perfectly fine. Keep it untouched, start empty in memory and
            # refuse to save over it — history must not be destroyed by a
            # unreadable stub.
            self._read_failed = True
            self._urls, self._seen, self._last_search = [], set(), None
            print(
                f"warning: dedup: cannot read {self.path} ({exc}); "
                "history preserved, save disabled for this process",
                file=sys.stderr,
            )

    def save(self) -> None:
        """Atomic write: tmp file in the same dir + os.replace."""
        if self._read_failed:
            print(
                f"warning: dedup: refusing to overwrite unreadable {self.path}",
                file=sys.stderr,
            )
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_search": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "urls": self._urls[-MAX_URLS:],
        }
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # --- API -----------------------------------------------------------

    def is_seen(self, url: str) -> bool:
        return normalize_url(url) in self._seen

    def filter_new(self, jobs: list[dict], url_key: str = "url") -> list[dict]:
        """Return only jobs whose URL has not been seen before."""
        return [j for j in jobs if not self.is_seen(j.get(url_key, ""))]

    def mark_seen(self, urls: list[str]) -> int:
        """Add URLs to the store. Returns count of newly added URLs."""
        added = 0
        for url in urls:
            key = normalize_url(url)
            if key and key not in self._seen:
                self._seen.add(key)
                self._urls.append(url.strip())
                added += 1
        return added

    def stats(self) -> dict:
        return {"path": str(self.path), "total_urls": len(self._urls), "last_search": self._last_search}