"""Store Layer API (контракт `contracts/store-layer.md`).

Единственная точка чтения/записи четырёх shared stores (DedupStore, PendingStore,
ScoreStore, ResolvedStore). Write-операции сериализуются global lock'ом и делают
fresh-load под захватом; read-операции — свежие экземпляры store'ов без lock'а (чистое
чтение вне мутационных циклов). Атомарная запись артефактов/файлов — `atomic_write_json`.
"""
import json
import os
import tempfile
from pathlib import Path

from dedup.store import DedupStore
from filtering.pending import PendingStore
from filtering.resolved import ResolvedStore
from filtering.scores import ScoreStore

from . import instrument
from .locks import global_lock


def atomic_write_json(path, payload) -> None:
    """Атомарная запись JSON: tmp в том же каталоге + os.replace; при сбое tmp удаляется."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# --- read-API (fresh load; чистое чтение вне мутационных циклов) ---

def read_pending() -> PendingStore:
    instrument.record("pending", "read")
    return PendingStore()


def read_scores() -> ScoreStore:
    instrument.record("scores", "read")
    return ScoreStore()


def read_seen() -> DedupStore:
    instrument.record("dead_urls", "read")
    return DedupStore()


def read_resolved() -> ResolvedStore:
    instrument.record("resolved", "read")
    return ResolvedStore()


# --- write-API (global lock + fresh load под захватом) ---

def write_pending_add(job: dict, source: str, stage: str, reasons: list) -> None:
    instrument.record("pending", "write")
    with global_lock():
        PendingStore().add(job, source, stage, reasons)


def write_pending_remove(url: str) -> None:
    instrument.record("pending", "write")
    with global_lock():
        PendingStore().remove(url)


def write_pending_bump(url: str) -> None:
    instrument.record("pending", "write")
    with global_lock():
        PendingStore().bump_attempts(url)


def write_scores_add(url: str, match_percent: float, blockers=None, reason: str = "") -> dict:
    instrument.record("scores", "write")
    with global_lock():
        return ScoreStore().add(url, match_percent, blockers, reason)


def write_resolved_add(url: str, status: str, run_dir: str, source: str = "",
                       stage: str = "", match_percent=None, reason: str = "") -> dict:
    instrument.record("resolved", "write")
    with global_lock():
        return ResolvedStore().add(url, status, run_dir, source, stage, match_percent, reason)


def write_seen_mark(urls: list) -> int:
    instrument.record("dead_urls", "write")
    with global_lock():
        store = DedupStore()
        n = store.mark_seen(urls)
        store.save()
        return n


# --- защита оценок (FR-001) ---

def active_url_guard(url: str) -> bool:
    """True если URL в активной очереди pending (защита от prune).

    Клаузула «в разрешённом журнале как неразрешённый» пуста по схеме resolved-журнала
    (статусы только pass/skip), поэтому защищён набор pending; resolved/unknown не
    защищены (edge case: prune удаляет только resolved/unknown).
    """
    return any(e.get("url") == url for e in read_pending().entries())


# --- аудиторные события карантина (FR-013/SC-009, T010) ---

AUDIT_KEY_PREFIX = "__audit__"


def _audit_key(run_dir: str) -> str:
    return f"{AUDIT_KEY_PREFIX}{run_dir}"


def audit_record_for(run_dir: str):
    """Существующая аудиторная запись run_dir или None (в существующем журнале)."""
    return read_resolved().entries().get(_audit_key(run_dir))


def append_audit_event(run_dir: str, entries: list) -> dict:
    """Идемпотентная запись аудиторного события в СУЩЕСТВУЮЩИЙ журнал (resolved.json).

    Одна запись на run (ключ `__audit__<run_dir>`); entries=[{url, reasons[]}];
    один URL хранится один раз (dedup (run_dir, url)); новые причины для существующего
    URL/add-new-url добавляются additive; повторяющиеся причины не добавляются;
    существующие причины/entries не перезаписываются и не удаляются; retry/crash не
    создают дублей. Удаление run разрешено только после фиксации полного набора URL и
    причин (гейт `audit_record_complete`, используется quarantine T022).
    """
    instrument.record("resolved", "write")
    from datetime import datetime, timezone

    key = _audit_key(run_dir)
    with global_lock():
        store = ResolvedStore()
        rec = store._resolved.get(key)
        if rec is None:
            rec = {
                "type": "audit_quarantine_delete",
                "run_dir": run_dir,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "entries": [],
            }
            store._resolved[key] = rec
        by_url = {e["url"]: e for e in rec["entries"]}
        for item in entries:
            url = str(item["url"])
            reasons = list(item.get("reasons") or [])
            existing = by_url.get(url)
            if existing is None:
                fresh = {"url": url, "reasons": list(dict.fromkeys(reasons))}
                rec["entries"].append(fresh)
                by_url[url] = fresh
            else:
                seen = set(existing["reasons"])
                for r in reasons:
                    if r not in seen:
                        existing["reasons"].append(r)
                        seen.add(r)
        store.save(merge=True)
    return rec


def audit_record_complete(run_dir: str, expected_urls: list) -> bool:
    """Полнота: все expected_urls зафиксированы в аудиторной записи run_dir (гейт удаления)."""
    rec = audit_record_for(run_dir)
    if not rec:
        return False
    have = {e.get("url") for e in rec.get("entries", [])}
    return set(expected_urls) <= have