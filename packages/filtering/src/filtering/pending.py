"""Pending queue store — jobs that could not be decided yet.

Pending is NOT a positive result. Entries wait for the Hermes Agent:
missing hard-filter data is refetched via MCP, and Match-unknown entries are
scored against MATCH_FILTER.md via `filtering.cli score`. `filtering.cli
retry` re-runs the hard pipeline and resolves entries whose score is already
recorded. Only after a successful Match + blocker check does a job become
Pass or Skip.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .config import resolve_config_dir

MAX_PENDING = 1000


class PendingStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else resolve_config_dir() / "pending.json"
        self._entries: list[dict] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._entries = data.get("entries", [])
        except (json.JSONDecodeError, OSError):
            # Corrupt store: back it up and start fresh (never lose silently)
            backup = self.path.with_suffix(".json.bak")
            try:
                os.replace(self.path, backup)
            except OSError:
                pass
            self._entries = []

    def entries(self) -> list[dict]:
        return list(self._entries)

    def add(self, job: dict, source: str, stage: str, reasons: list[str]) -> None:
        url = str(job.get("url") or "unknown")
        self._entries = [e for e in self._entries if e.get("url") != url]
        self._entries.append(
            {
                "url": url,
                "source": source,
                "stage": stage,
                "reasons": reasons,
                "job": job,
                "attempts": 1,
                "added_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        if len(self._entries) > MAX_PENDING:
            self._entries = self._entries[-MAX_PENDING:]
        self.save()

    def remove(self, url: str) -> None:
        self._entries = [e for e in self._entries if e.get("url") != url]
        self.save()

    def bump_attempts(self, url: str) -> None:
        for entry in self._entries:
            if entry.get("url") == url:
                entry["attempts"] = entry.get("attempts", 0) + 1
                entry["last_retry_at"] = datetime.now(timezone.utc).isoformat()
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"updated_at": datetime.now(timezone.utc).isoformat(), "entries": self._entries},
            ensure_ascii=False,
            indent=2,
        )
        # Atomic write (same pattern as dedup)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise