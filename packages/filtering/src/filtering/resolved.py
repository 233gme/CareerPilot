"""Resolved journal store — Config/resolved.json (architecture decision 2026-12-16).

Single source of truth for COMPLETED processing of vacancies: a URL recorded
here has reached a terminal decision (pass/skip) and must never re-enter the
Pending queue via Recovery-sweep. The journal is independent of scores.json,
so it survives score pruning (defect E).

Contract:
- Key: NORMALIZED URL (dedup.normalize_url).
- Entry: status, resolved_at, run_dir, source, stage, match_percent, reason,
  events. `events` is an append-only history; the last event defines the
  current status.
- add() is idempotent per (status, match_percent): an identical repeat
  resolution refreshes the current state but appends no event.
- save() is atomic (tmp + os.replace) and MERGES ON SAVE: the on-disk journal
  is re-read and merged by normalized URL so a stale in-memory instance can
  never drop another process's entries. Events are unioned (chronological,
  deduplicated); the current state comes from the entry with the newest
  resolved_at (tie-break: more events, then the in-memory entry).
- Corruption policy: JSONDecodeError -> backup + fresh start; OSError ->
  _unreadable: writes are refused (ResolvedError) so callers keep the Pending
  entry and Recovery-sweep must stay disabled.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dedup.store import normalize_url

from .config import resolve_config_dir

# Rotation thresholds (architecture decision 2026-12-16): both criteria are
# used. Entries are moved to Config/resolved_archive_YYYY-MM.json (month of
# the entry's resolved_at); history is never dropped, only relocated.
MAX_ACTIVE = 30000
MAX_AGE_DAYS = 80


class ResolvedError(ValueError):
    """The journal cannot be written safely (unreadable store, bad status)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_ts(value) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def _event_tuple(event: dict) -> tuple:
    return (
        str(event.get("resolved_at") or ""),
        str(event.get("status") or ""),
        event.get("match_percent"),
        str(event.get("run_dir") or ""),
    )


def _merge_entries(disk: dict | None, mem: dict | None) -> dict | None:
    """Combine two journal entries for the same normalized URL."""
    if disk is None:
        return mem
    if mem is None:
        return disk
    # Current state: newest resolved_at wins; ties -> more events; then mem.
    base = mem
    if (str(disk.get("resolved_at") or ""), len(disk.get("events") or [])) > (
        str(mem.get("resolved_at") or ""), len(mem.get("events") or [])
    ):
        base = disk
    events = list(disk.get("events") or []) + list(mem.get("events") or [])
    seen: set[tuple] = set()
    merged_events: list[dict] = []
    for event in sorted(events, key=_event_tuple):
        key = _event_tuple(event)
        if key in seen:
            continue
        seen.add(key)
        merged_events.append(event)
    entry = dict(base)
    entry["events"] = merged_events
    if merged_events:
        last = merged_events[-1]
        entry["status"] = last.get("status", base.get("status"))
        entry["match_percent"] = last.get("match_percent", base.get("match_percent"))
        entry["resolved_at"] = last.get("resolved_at", base.get("resolved_at"))
        entry["run_dir"] = last.get("run_dir", base.get("run_dir"))
    return entry


class ResolvedStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else resolve_config_dir() / "resolved.json"
        self._resolved: dict[str, dict] = {}
        self._unreadable = False
        self._archive_cache: dict[str, dict] | None = None
        self._load()

    # --- lifecycle -----------------------------------------------------

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._resolved = {
                normalize_url(str(url)): entry
                for url, entry in (data.get("resolved") or {}).items()
                if isinstance(entry, dict)
            }
        except json.JSONDecodeError:
            # Corrupt journal: back it up and start fresh (never lose silently)
            backup = self.path.with_suffix(".json.bak")
            try:
                os.replace(self.path, backup)
            except OSError:
                pass
            self._resolved = {}
        except OSError:
            # Unreadable now (e.g. iCloud dataless): keep in memory empty,
            # refuse to save over it — history must not be destroyed.
            self._unreadable = True
            self._resolved = {}

    def _read_disk_for_merge(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            backup = self.path.with_suffix(".json.bak")
            try:
                os.replace(self.path, backup)
            except OSError:
                pass
            return {}
        except OSError:
            raise ResolvedError(
                f"refusing to merge over unreadable store: {self.path}"
            ) from None
        return {
            normalize_url(str(url)): entry
            for url, entry in (data.get("resolved") or {}).items()
            if isinstance(entry, dict)
        }

    # --- API -----------------------------------------------------------

    @property
    def unreadable(self) -> bool:
        return self._unreadable

    def entries(self) -> dict[str, dict]:
        return dict(self._resolved)

    def get(self, url: str) -> dict | None:
        key = normalize_url(str(url or ""))
        entry = self._resolved.get(key)
        if entry is not None:
            return entry
        return self._archived().get(key)

    def contains(self, url: str) -> bool:
        key = normalize_url(str(url or ""))
        return key in self._resolved or key in self._archived()

    # --- archives ------------------------------------------------------

    def _archived(self) -> dict[str, dict]:
        """Lazy-loaded view over resolved_archive_*.json (guard participation)."""
        if self._archive_cache is None:
            cache: dict[str, dict] = {}
            for apath in sorted(self.path.parent.glob("resolved_archive_*.json")):
                try:
                    data = json.loads(apath.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    backup = apath.with_suffix(".json.bak")
                    try:
                        os.replace(apath, backup)
                    except OSError:
                        pass
                    continue
                except OSError:
                    continue  # unreadable archive: skipped, active journal safe
                for url, entry in (data.get("resolved") or {}).items():
                    if isinstance(entry, dict):
                        key = normalize_url(str(url))
                        combined = _merge_entries(cache.get(key), entry)
                        cache[key] = combined if combined is not None else entry
            self._archive_cache = cache
        return self._archive_cache

    def _read_archive(self, apath: Path) -> dict[str, dict]:
        if not apath.exists():
            return {}
        try:
            data = json.loads(apath.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            backup = apath.with_suffix(".json.bak")
            try:
                os.replace(apath, backup)
            except OSError:
                pass
            return {}
        except OSError:
            raise ResolvedError(
                f"refusing to merge over unreadable archive: {apath}"
            ) from None
        return {
            normalize_url(str(url)): entry
            for url, entry in (data.get("resolved") or {}).items()
            if isinstance(entry, dict)
        }

    def _entries_to_archive(self) -> list[str]:
        """Age criterion (> MAX_AGE_DAYS) plus oldest-until-under-MAX_ACTIVE."""
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=MAX_AGE_DAYS)
        chosen = [
            url for url, entry in self._resolved.items()
            if (_ts := _parse_ts(entry.get("resolved_at"))) is not None and _ts < cutoff
        ]
        chosen_set = set(chosen)
        over = len(self._resolved) - len(chosen) - MAX_ACTIVE
        if over > 0:
            rest = [u for u in self._resolved if u not in chosen_set]
            rest.sort(
                key=lambda u: _parse_ts(self._resolved[u].get("resolved_at"))
                or datetime.max.replace(tzinfo=timezone.utc)
            )
            chosen.extend(rest[:over])
        return chosen

    def rotate(self) -> int:
        """Move qualifying entries to monthly archives; returns count moved.

        Archive files are written BEFORE the active journal is trimmed, so a
        failure mid-rotation leaves the active entries untouched. Re-running
        with nothing qualifying is a no-op (idempotent).
        """
        chosen = self._entries_to_archive()
        if not chosen:
            return 0
        by_month: dict[str, list[str]] = {}
        for url in chosen:
            ts = _parse_ts(self._resolved[url].get("resolved_at"))
            month = (ts or datetime.now(timezone.utc)).strftime("%Y-%m")
            by_month.setdefault(month, []).append(url)
        written: list[str] = []
        for month, urls in sorted(by_month.items()):
            apath = self.path.parent / f"resolved_archive_{month}.json"
            try:
                existing = self._read_archive(apath)
            except ResolvedError as exc:
                print(f"warning: resolved archive: {exc}", file=sys.stderr)
                continue
            merged: dict[str, dict] = {}
            for url in set(existing) | set(urls):
                combined = _merge_entries(existing.get(url), self._resolved.get(url))
                if combined is not None:
                    merged[url] = combined
            payload = json.dumps(
                {"updated_at": _now(), "resolved": merged},
                ensure_ascii=False, indent=2,
            )
            try:
                apath.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=str(apath.parent), suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                os.replace(tmp, apath)
            except OSError as exc:
                print(
                    f"warning: resolved archive write failed for {month}: {exc}; "
                    "active journal untouched",
                    file=sys.stderr,
                )
                continue
            written.extend(urls)
        if written:
            for url in written:
                self._resolved.pop(url, None)
            self.save(merge=False)  # disk still holds the moved entries: no merge
            self._archive_cache = None
        return len(written)

    def _maybe_rotate(self) -> None:
        if len(self._resolved) <= MAX_ACTIVE and not self._entries_to_archive():
            return
        self.rotate()

    def add(
        self,
        url: str,
        status: str,
        run_dir: str,
        source: str = "",
        stage: str = "",
        match_percent: float | None = None,
        reason: str = "",
    ) -> dict:
        """Record a terminal resolution; returns the stored entry."""
        if status not in ("pass", "skip"):
            raise ResolvedError(f"status must be pass or skip, got {status!r}")
        if self._unreadable:
            raise ResolvedError(
                f"refusing to write to unreadable resolved store: {self.path}"
            )
        key = normalize_url(str(url or ""))
        now = _now()
        event = {
            "status": status,
            "resolved_at": now,
            "run_dir": run_dir,
            "match_percent": match_percent,
        }
        existing = self._resolved.get(key)
        if existing is None:
            entry: dict = {
                "status": status,
                "resolved_at": now,
                "run_dir": run_dir,
                "source": source,
                "stage": stage,
                "match_percent": match_percent,
                "reason": reason,
                "events": [event],
            }
            self._resolved[key] = entry
        else:
            last = (existing.get("events") or [{}])[-1]
            changed = (
                last.get("status") != status
                or last.get("match_percent") != match_percent
            )
            events = list(existing.get("events") or [])
            if changed:
                events.append(event)
            entry = {
                "status": status,
                "resolved_at": now,
                "run_dir": run_dir,
                "source": source or existing.get("source", ""),
                "stage": stage or existing.get("stage", ""),
                "match_percent": match_percent,
                "reason": reason or existing.get("reason", ""),
                "events": events,
            }
            self._resolved[key] = entry
        self.save()
        self._maybe_rotate()
        return entry

    def save(self, merge: bool = True) -> None:
        if self._unreadable:
            raise ResolvedError(
                f"refusing to save over unreadable store: {self.path}"
            )
        if merge:
            disk = self._read_disk_for_merge()
            archived = self._archived()
            merged: dict[str, dict] = {}
            for url in set(disk) | set(self._resolved):
                mem = self._resolved.get(url)
                on_disk = disk.get(url)
                arch = archived.get(url)
                # Anti-resurrection: a copy already archived and at least as
                # new as this one is stale — it must not re-enter the active
                # journal on a later save (stale in-memory instance included).
                if arch is not None:
                    arch_ts = _parse_ts(arch.get("resolved_at"))
                    for name in ("mem", "disk"):
                        cand = mem if name == "mem" else on_disk
                        if cand is None or arch_ts is None:
                            continue
                        cand_ts = _parse_ts(cand.get("resolved_at"))
                        if cand_ts is not None and arch_ts >= cand_ts:
                            if name == "mem":
                                mem = None
                            else:
                                on_disk = None
                combined = _merge_entries(on_disk, mem)
                if combined is not None:
                    merged[url] = combined
            self._resolved = merged
        else:
            merged = dict(self._resolved)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"updated_at": _now(), "resolved": merged},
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