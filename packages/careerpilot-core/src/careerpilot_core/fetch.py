"""CareerPilot Core fetch: оркестрация fetch-цикла по `contracts/lock-protocol.md` (S1–S6).

Порядок захватов (единственно разрешённый): global (store-фаза P5) → освобождение global →
per-run NB (резервация каталога + артефакты + stamp). Store-операции — только через
Shared Store Layer; per-run lock-файлы не удаляются.
"""
from pathlib import Path

from store_layer import api as layer
from store_layer.locks import global_lock, per_run_lock

from . import artifacts


def store_phase(jobs, seen_urls):
    """S2: store-фаза ПОД global lock: fresh-load → pending-записи → seen mark+save.

    Реентрантна: безопасна внутри уже захваченного global lock (T008-fix).
    Порядок (T017): pending-add персистентен ДО seen-save — crash между ними не
    помечает seen кандидата, которого нет в очереди, и не теряет его из очереди.
    """
    with global_lock():
        for job in jobs:
            layer.write_pending_add(
                job,
                job.get("source", "unknown"),
                job.get("stage", "pass"),
                job.get("reasons", []),
            )
        layer.write_seen_mark(list(seen_urls))


def fetch_cycle(jobs, seen_urls, run_name, runs_root, candidates, summary):
    """S1–S6 по контракту. Занятый per-run lock → возврат 'retry' (store-фаза вне
    global НЕ повторяется; повторный захват global в том же цикле не выполняется)."""
    store_phase(jobs, seen_urls)  # S1 захват global → S2 store-фаза → S3 освобождение
    try:
        with per_run_lock(run_name, runs_root=runs_root, blocking=False):  # S4
            run_dir = Path(runs_root) / run_name  # S5: P3 резервация каталога
            artifacts.write_run_artifacts(run_dir, candidates, summary)  # P4 артефакты + stamp
    except BlockingIOError:
        return "retry"  # S6: per-run освобождён на выходе контекста; цикл прерван
    return "ok"


# ============================================================================
# T026/T030: нейтральная оркестрация fetch — источники через адаптеры,
# store-операции через store-layer, артефакты атомарно (перенос из run_e2e cmd_fetch).
# ============================================================================

import asyncio
from datetime import datetime

from filtering import filter_job
from filtering.config import resolve_config_dir

from . import artifacts as _artifacts


def _is_cf(result) -> bool:
    from shared_browser.cloudflare import is_cloudflare

    return is_cloudflare(result)


async def _with_retry(name: str, fn, attempts: int = 2, retry_delay: float = 5.0):
    """Один источник: retry, затем отказ — цикл продолжается (ошибка источника не убивает run)."""
    last = None
    for attempt in range(1, attempts + 1):
        try:
            return await fn(), None
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"[{name}] attempt {attempt}/{attempts} failed: "
                  f"{type(exc).__name__}: {exc}")
            if attempt < attempts and retry_delay:
                await asyncio.sleep(retry_delay)
    return None, last


async def fetch_sources(query: str, limit: int, browser: bool = True,
                        retry_delay: float = 5.0):
    """Запрос всех источников через адаптеры (Core → Platform Adapters).

    Возвращает (sources, errors): источник с ошибкой/success=False попадает в errors.
    """
    from adapter_linkedin import platform as li
    from adapter_upwork import platform as up

    tasks: list[tuple[str, object]] = []
    if browser:
        tasks.append(("upwork", lambda: up.search_jobs_adapter(query, limit=limit)))
        tasks.append((
            "linkedin",
            lambda: li.search_jobs_direct_adapter(
                {"keywords": query, "time_posted": "past_week", "limit": limit}
            ),
        ))
    tasks.append(("remoteok", lambda: up.remote_ok_fetch_adapter(limit=limit * 4)))
    tasks.append(("weworkremotely", lambda: up.weworkremotely_fetch_adapter(limit=limit * 4)))

    sources: dict[str, list[dict]] = {}
    errors: dict[str, str] = {}
    for name, fn in tasks:
        result, exc = await _with_retry(name, fn, retry_delay=retry_delay)
        if exc is not None:
            errors[name] = f"{type(exc).__name__}: {exc}"
        elif isinstance(result, dict):
            if result.get("success") is True:
                sources[name] = result.get("data") or []
            else:
                errors[name] = str(result.get("error"))
        else:
            sources[name] = result
    return sources, errors


async def run_fetch_cycle(query: str, limit: int, browser_ok: bool = True,
                          retry_delay: float = 5.0) -> dict:
    """Полный fetch-цикл: источники → dedup (read-only) → hard-фильтры → pending/seen
    через store-layer → атомарные артефакты + stamp. Формат вывода сохранён."""
    started_at = datetime.now()
    sources, fetch_errors = await fetch_sources(
        query, limit, browser=browser_ok, retry_delay=retry_delay
    )

    seen = layer.read_seen()
    candidates: list[dict] = []
    summary: dict[str, dict[str, int]] = {}

    for source, err in fetch_errors.items():
        summary[source] = {"fetched": 0, "new": 0, "pass": 0, "skip": 0,
                           "pending": 0, "candidate": 0, "error": 1}
        print(f"[{source}] UNAVAILABLE after retry — moving on ({err[:80]})")

    for source, jobs in sources.items():
        if _is_cf(jobs):
            summary[source] = {"fetched": 0, "new": 0, "pass": 0, "skip": 0,
                               "pending": 0, "candidate": 0, "cf": 1}
            print(f"[{source}] CLOUDFLARE challenge — moved on (guard notified)")
            continue

        new_jobs = seen.filter_new(jobs)  # read-only (FR-010: записи только через layer)
        counts = {"fetched": len(jobs), "new": len(new_jobs), "pass": 0,
                  "skip": 0, "pending": 0, "candidate": 0}
        source_seen: list[str] = []

        for job in new_jobs:
            decision = filter_job(job, source=source)
            status = decision.status.value
            stage = decision.stage
            url = str(job.get("url", ""))
            if status == "skip":
                counts[status] += 1
                source_seen.append(url)
                print(f"[{source}] SKIP    {str(job.get('title'))[:60]}")
            elif status == "pending" and stage == "match":
                # hard-passed, waiting for the agent's Match score:
                # mirror into Pending BEFORE the URL goes to Seen (defect C).
                counts["candidate"] += 1
                candidates.append({"job": job, "source": source})
                try:
                    layer.write_pending_add(job, source, stage, decision.reasons)
                except Exception as exc:  # noqa: BLE001
                    print(f"[{source}] WARN: pending add failed for {url[:60]}: "
                          f"{exc}; URL left unseen for refetch")
                    continue
                source_seen.append(url)
                print(f"[{source}] CANDIDATE {str(job.get('title'))[:60]} → agent score")
            elif status == "pending":
                counts["pending"] += 1
                layer.write_pending_add(job, source, stage, decision.reasons)
                print(f"[{source}] PENDING {str(job.get('title'))[:60]} ({stage})")
            else:
                counts[status] += 1

        try:
            if source_seen:  # пустой набор не переписывает seen-журнал (last_search)
                layer.write_seen_mark(source_seen)
        except OSError as exc:
            print(f"[{source}] WARN: mark_seen failed: {exc}; queued URLs stay safe")
        summary[source] = counts

    overflow = layer.read_pending().overflow_count()
    if overflow:
        try:
            from notify import send_telegram

            send_telegram(
                f"CareerPilot: pending queue overflow — {overflow} entries above "
                f"warning threshold (nothing evicted)"
            )
        except Exception:  # noqa: BLE001
            pass  # fails-soft: overflow notice must never kill the fetch

    run_dir = resolve_config_dir() / "runs" / started_at.strftime("%Y-%m-%d_%H-%M")
    _artifacts.write_run_artifacts(
        run_dir, candidates,
        {"started_at": started_at.isoformat(), "query": query, "summary": summary},
    )

    print("\n=== FETCH SUMMARY ===")
    for source, counts in summary.items():
        print(f"  {source}: {counts}")
    print(f"  run dir: {run_dir}")
    print(f"  candidates for agent scoring: {len(candidates)}")
    return {
        "run_dir": str(run_dir),
        "summary": summary,
        "candidates": len(candidates),
        "sources": sources,
        "errors": fetch_errors,
    }