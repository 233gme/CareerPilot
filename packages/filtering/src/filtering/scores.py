"""Agent-scored Match store — Config/scores.json, keyed by URL.

The Hermes Agent (Qwen) evaluates candidates in context against
Config/MATCH_FILTER.md and records the result via `filtering.cli score`.
The pipeline consumes scores by URL: critical blocker → Skip,
Match% <= threshold → Skip, otherwise Pass. A URL without a score stays
Pending ("awaiting agent score") — Pending is never a positive result.

No local model server is involved: the LLM judgement lives in the agent,
Python only validates and applies the rules from MATCH_FILTER.md.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .config import resolve_config_dir

MAX_SCORES = 2000


class ScoreError(ValueError):
    """A score entry failed validation (bad range, wrong types)."""


class ScoreStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else resolve_config_dir() / "scores.json"
        self._scores: dict[str, dict] = {}
        self._unreadable = False
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._scores = data.get("scores", {})
        except json.JSONDecodeError:
            # Corrupt store: back it up and start fresh (never lose silently)
            backup = self.path.with_suffix(".json.bak")
            try:
                os.replace(self.path, backup)
            except OSError:
                pass
            self._scores = {}
        except OSError:
            # Unreadable right now (e.g. iCloud dataless): keep in memory,
            # refuse to save over it (same policy as the dedup store).
            self._unreadable = True
            self._scores = {}

    def get(self, url: str) -> dict | None:
        return self._scores.get(url)

    def by_url(self) -> dict[str, dict]:
        return dict(self._scores)

    def add(
        self,
        url: str,
        match_percent: float,
        blockers: list[str] | None = None,
        reason: str = "",
    ) -> dict:
        if not isinstance(match_percent, (int, float)) or isinstance(match_percent, bool):
            raise ScoreError(f"match_percent must be a number, got {match_percent!r}")
        match_percent = float(match_percent)
        if not 0.0 <= match_percent <= 100.0:
            raise ScoreError(f"match_percent out of [0, 100]: {match_percent}")
        if blockers is None:
            blockers = []
        if not isinstance(blockers, list) or not all(isinstance(b, str) for b in blockers):
            raise ScoreError("blockers must be a list of strings")
        if not isinstance(reason, str):
            raise ScoreError("reason must be a string")

        url = str(url)
        entry = {
            "match_percent": match_percent,
            "blockers": list(blockers),
            "reason": reason,
            "scored_at": datetime.now(timezone.utc).isoformat(),
        }
        self._scores[url] = entry
        if len(self._scores) > MAX_SCORES:
            self._prune_protecting_active()
        self.save()
        return entry

    def _prune_protecting_active(self):
        """T015: prune защищает активные URL (FR-001/SC-003) через store_layer.active_url_guard
        под global lock. Лимит применяется к неактивным URL; защищённые сохраняются даже при
        превышении лимита (FR-002). Реентрантный global lock безопасен при вызове из write-API."""
        from store_layer import api as layer

        with layer.global_lock():
            ordered = sorted(
                self._scores, key=lambda u: self._scores[u]["scored_at"], reverse=True
            )
            keep_set = set(ordered[:MAX_SCORES])
            for u in ordered[MAX_SCORES:]:  # oldest first
                if layer.active_url_guard(u):
                    keep_set.add(u)
            self._scores = {u: self._scores[u] for u in self._scores if u in keep_set}

    def remove(self, url: str) -> None:
        self._scores.pop(url, None)
        self.save()

    def save(self) -> None:
        if self._unreadable:
            raise ScoreError(
                f"refusing to save over unreadable store: {self.path}"
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"updated_at": datetime.now(timezone.utc).isoformat(), "scores": self._scores},
            ensure_ascii=False,
            indent=2,
        )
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