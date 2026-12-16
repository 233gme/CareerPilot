"""Pending queue store — jobs that could not be decided yet.

Pending is NOT a positive result. Entries wait for the Hermes Agent:
missing hard-filter data is refetched via MCP, and Match-unknown entries are
scored against MATCH_FILTER.md via `filtering.cli score`. `filtering.cli
retry` re-runs the hard pipeline and resolves entries whose score is already
recorded. Only after a successful Match + blocker check does a job become
Pass or Skip.

Queue semantics (architecture decision 2026-12-16):
- `add()` is an upsert by NORMALIZED URL: re-adding an existing entry keeps
  `attempts`, `added_at` and `last_retry_at` and refreshes `job`/`stage`/
  `reasons` plus `updated_at` — retry history is never reset.
- `MAX_PENDING` is a WARNING threshold, not an eviction cap: entries above
  it are never dropped or rejected. `overflow_count()` reports the excess;
  callers notify fails-soft and surface it in the run summary.
- Loading merges raw-URL duplicates (tracking-param variants) by normalized
  key; the entry with the newest `added_at` wins.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from dedup.store import normalize_url

from .config import resolve_config_dir

# Warning threshold for queue size — overflow is reported, never evicted.
MAX_PENDING = 1000


def _entry_key(entry: dict) -> str:
    raw = str(entry.get("url") or "")
    return normalize_url(raw) or raw or "unknown"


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
            entries = data.get("entries", [])
        except (json.JSONDecodeError, OSError):
            # Corrupt store: back it up and start fresh (never lose silently)
            backup = self.path.with_suffix(".json.bak")
            try:
                os.replace(self.path, backup)
            except OSError:
                pass
            self._entries = []
            return
        merged: dict[str, dict] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            key = _entry_key(entry)
            current = merged.get(key)
            if current is None or str(entry.get("added_at") or "") >= str(
                current.get("added_at") or ""
            ):
                merged[key] = entry
        self._entries = list(merged.values())

    def entries(self) -> list[dict]:
        return list(self._entries)

    def overflow_count(self) -> int:
        """Entries above the warning threshold (never evicted)."""
        return max(0, len(self._entries) - MAX_PENDING)

    def add(self, job: dict, source: str, stage: str, reasons: list[str]) -> None:
        url = str(job.get("url") or "unknown")
        key = normalize_url(url) or url
        now = datetime.now(timezone.utc).isoformat()
        idx = next(
            (i for i, e in enumerate(self._entries) if _entry_key(e) == key), None
        )
        entry: dict = {
            "url": url,
            "source": source,
            "stage": stage,
            "reasons": reasons,
            "job": job,
        }
        if idx is None:
            entry.update({"attempts": 1, "added_at": now, "updated_at": now})
            self._entries.append(entry)
        else:
            old = self._entries[idx]
            entry.update({
                "attempts": old.get("attempts", 1),
                "added_at": old.get("added_at", now),
                "updated_at": now,
            })
            if old.get("last_retry_at"):
                entry["last_retry_at"] = old["last_retry_at"]
            self._entries[idx] = entry
        self.save()

    def remove(self, url: str) -> None:
        key = normalize_url(str(url or ""))
        self._entries = [e for e in self._entries if _entry_key(e) != key]
        self.save()

    def bump_attempts(self, url: str) -> None:
        key = normalize_url(str(url or ""))
        for entry in self._entries:
            if _entry_key(entry) == key:
                entry["attempts"] = entry.get("attempts", 0) + 1
                entry["last_retry_at"] = datetime.now(timezone.utc).isoformat()
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "entries": self._entries,
            },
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