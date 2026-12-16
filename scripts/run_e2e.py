"""CareerPilot E2E runner — two-phase pipeline with agent-scored Match.

Phase `fetch`: fetch (4 sources) → dedup → hard filters (deterministic Python).
  Hard SKIP  → dead_urls.json (seen);
  Hard PENDING (rules/hard unknown) → Config/pending.json;
  Hard PASS  → candidates for the Hermes Agent: Qwen scores them in context
  against Config/MATCH_FILTER.md and records each via
  `uv run python -m filtering.cli score --url ... --match N ...`.
  Writes <config>/runs/<YYYY-MM-DD_HH-MM>/candidates.json + summary.json.

Phase `report`: reads the run's candidates + Config/scores.json and resolves
  each decision (blocker/low Match → Skip, Match > threshold → Pass,
  unscored → Pending). Writes/append the passed jobs to
  <vault>/Agent/CareerPilot/Jobs/YYYY-MM-DD.md (one file per date,
  appended across runs; the first run of a day creates the file even with
  zero passed jobs — frontmatter only) and prints the summary.

No local model server: the LLM judgement lives in the Hermes Agent.

Usage:
    uv run python scripts/run_e2e.py fetch [--limit N] [--query TEXT]
    uv run python scripts/run_e2e.py report [--run-dir DIR] [--notify]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from dedup import DedupStore
from dedup.store import normalize_url
from filtering import PendingStore, ResolvedError, ResolvedStore, filter_job
from filtering.config import resolve_config_dir
from filtering.scores import ScoreStore
from reporting import ReportJob, build_run_summary, write_run_report

# Recovery-sweep window: how many recent run dirs are scanned per report.
SWEEP_RUNS_LIMIT = 50


async def _fetch_with_retry(name: str, fn, attempts: int = 2):
    """Fetch one source: one retry, then give up on it — the run continues."""
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return await fn(), None
        except Exception as exc:  # a failing source must never kill the run
            last = exc
            print(f"[{name}] attempt {attempt}/{attempts} failed: "
                  f"{type(exc).__name__}: {exc}")
            if attempt < attempts:
                await asyncio.sleep(5)
    return None, last


async def fetch_all(
    query: str, limit: int, browser: bool = True
) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """Fetch all sources; returns (sources, errors).

    Every source gets one retry; a source that keeps failing is reported in
    `errors` and skipped — the remaining sources still run.
    """
    from upwork_mcp.tools.jobs import JobSearchParams as UpworkParams
    from upwork_mcp.tools.jobs import search_jobs as upwork_search
    from upwork_mcp.tools.remote_boards import fetch_remoteok, fetch_weworkremotely
    from linkedin_mcp.tools.jobs import JobSearchParams as LinkedinParams
    from linkedin_mcp.tools.jobs import search_jobs as linkedin_search

    tasks: list[tuple[str, object]] = []
    if browser:
        tasks.append(("upwork", lambda: upwork_search(UpworkParams(query=query, limit=limit))))
        tasks.append((
            "linkedin",
            lambda: linkedin_search(
                LinkedinParams(keywords=query, time_posted="past_week", limit=limit)
            ),
        ))
    tasks.append(("remoteok", lambda: fetch_remoteok(limit=limit * 4)))
    tasks.append(("weworkremotely", lambda: fetch_weworkremotely(limit=limit * 4)))

    sources: dict[str, list[dict]] = {}
    errors: dict[str, str] = {}
    for name, fn in tasks:
        result, exc = await _fetch_with_retry(name, fn)
        if exc is not None:
            errors[name] = f"{type(exc).__name__}: {exc}"
        else:
            sources[name] = result
    return sources, errors


def _browser_available() -> bool:
    """Ensure Opera with CDP via scripts/ensure_opera.py; False if still dead."""
    import subprocess

    script = Path(__file__).resolve().parent / "ensure_opera.py"
    try:
        result = subprocess.run(
            [sys.executable, str(script)], timeout=120, check=False,
        )
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0


def _is_cf(result: list[dict] | dict) -> bool:
    from shared_browser.cloudflare import is_cloudflare

    return is_cloudflare(result)


def _runs_dir() -> Path:
    return resolve_config_dir() / "runs"


def _recovery_sweep(pending_store, resolved_store, runs_root: Path) -> int:
    """Variant D: re-queue hard-pass candidates missing from Pending AND Resolved.

    Scans the newest SWEEP_RUNS_LIMIT run dirs. Missing/broken candidates.json
    artifacts are skipped with diagnostics. When the resolved journal is
    unreadable the sweep is disabled entirely: without it the resolved state
    cannot be verified and re-queueing could resurrect resolved vacancies.
    Idempotent: URLs already queued are skipped, so repeat reports add nothing.
    """
    if resolved_store.unreadable:
        print("  sweep disabled: resolved journal unreadable — "
              "cannot verify resolved state safely")
        return 0
    run_dirs = (
        sorted(runs_root.glob("*"), reverse=True)[:SWEEP_RUNS_LIMIT]
        if runs_root.exists() else []
    )
    queue_urls = {
        normalize_url(str(e.get("url") or "")) for e in pending_store.entries()
    }
    recovered = 0
    for run_dir in run_dirs:
        cand_path = run_dir / "candidates.json"
        if not cand_path.exists():
            if run_dir.is_dir():
                print(f"  sweep: skip {run_dir.name}: candidates.json missing")
            continue
        try:
            candidates = json.loads(cand_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"  sweep: skip {run_dir.name}: unreadable candidates.json ({exc})")
            continue
        if not isinstance(candidates, list):
            print(f"  sweep: skip {run_dir.name}: candidates.json is not a list")
            continue
        for item in candidates:
            job = (item or {}).get("job") or {}
            source = (item or {}).get("source") or ""
            url = str(job.get("url") or "")
            key = normalize_url(url)
            if not url or key in queue_urls or resolved_store.contains(url):
                continue
            pending_store.add(job, source, "match", ["recovered: awaiting agent score"])
            queue_urls.add(key)
            recovered += 1
    return recovered


async def cmd_fetch(args) -> int:
    started_at = datetime.now()
    browser_ok = _browser_available()
    if not browser_ok:
        print("[fetch] Opera CDP still dead after restart — degraded run "
              "(remoteok + weworkremotely only)")
        from notify import send_telegram

        send_telegram(
            "CareerPilot: Opera CDP unavailable after restart — degraded run: "
            "RemoteOK + We Work Remotely only"
        )
    sources, fetch_errors = await fetch_all(args.query, args.limit, browser=browser_ok)

    store = DedupStore()
    pending_store = PendingStore()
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

        new_jobs = store.filter_new(jobs)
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
                # Pending persists per add(), so a crash after this point
                # still leaves the candidate in the queue.
                counts["candidate"] += 1
                candidates.append({"job": job, "source": source})
                try:
                    pending_store.add(job, source, stage, decision.reasons)
                except Exception as exc:
                    print(f"[{source}] WARN: pending add failed for {url[:60]}: "
                          f"{exc}; URL left unseen for refetch")
                    continue
                source_seen.append(url)
                print(f"[{source}] CANDIDATE {str(job.get('title'))[:60]} → agent score")
            elif status == "pending":
                counts["pending"] += 1
                pending_store.add(job, source, stage, decision.reasons)
                print(f"[{source}] PENDING {str(job.get('title'))[:60]} ({stage})")
            else:
                counts[status] += 1

        try:
            store.mark_seen(source_seen)
        except OSError as exc:
            print(f"[{source}] WARN: mark_seen failed: {exc}; queued URLs stay safe")
        summary[source] = counts

    try:
        store.save()
    except OSError as exc:
        print(f"WARN: seen store save failed: {exc}; queued URLs stay safe "
              "(seen will be rebuilt on the next fetch)")

    overflow = pending_store.overflow_count()
    if overflow:
        try:
            from notify import send_telegram

            send_telegram(
                f"CareerPilot: pending queue overflow — {overflow} entries above "
                "warning threshold (nothing evicted)"
            )
        except Exception:
            pass  # fails-soft: overflow notice must never kill the fetch

    run_dir = _runs_dir() / started_at.strftime("%Y-%m-%d_%H-%M")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "candidates.json").write_text(
        json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (run_dir / "summary.json").write_text(
        json.dumps({"started_at": started_at.isoformat(), "query": args.query,
                    "summary": summary}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n=== FETCH SUMMARY ===")
    for source, counts in summary.items():
        print(f"  {source}: {counts}")
    print(f"  run dir: {run_dir}")
    print(f"  candidates for agent scoring: {len(candidates)}")
    print("Next: score each candidate against MATCH_FILTER.md via")
    print("  uv run python -m filtering.cli score --url <url> --match <N> ...")
    print("Then: uv run python scripts/run_e2e.py report --run-dir", run_dir)
    return 0


def cmd_report(args) -> int:
    run_dir = Path(args.run_dir) if args.run_dir else None
    if run_dir is None:
        runs = sorted(_runs_dir().glob("*")) if _runs_dir().exists() else []
        if not runs:
            print("error: no runs found; run `fetch` first", file=sys.stderr)
            return 2
        run_dir = runs[-1]

    candidates = json.loads((run_dir / "candidates.json").read_text(encoding="utf-8"))
    meta = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    started_at = datetime.fromisoformat(meta["started_at"])

    scores = ScoreStore().by_url()
    pending_store = PendingStore()
    resolved_store = ResolvedStore()
    overflow = pending_store.overflow_count()
    if overflow:
        print(
            f"  pending overflow: {overflow} entries above warning threshold "
            "(nothing evicted)"
        )
    store = DedupStore()

    recovered = _recovery_sweep(pending_store, resolved_store, _runs_dir())
    if recovered:
        print(f"  sweep: recovered {recovered} candidate(s) into pending")
    report_items: list[ReportJob] = []
    summary: dict[str, dict[str, int]] = {
        src: dict(counts) for src, counts in meta["summary"].items()
    }
    queued = {
        normalize_url(str(e.get("url") or "")) for e in pending_store.entries()
    }

    for item in candidates:
        job, source = item["job"], item["source"]
        url = str(job.get("url", ""))
        if resolved_store.contains(url):
            print(f"[{source}] RESOLVED {str(job.get('title'))[:60]} "
                  "(already in resolved journal — not re-queued)")
            continue
        decision = filter_job(job, source=source, scores=scores)
        status = decision.status.value
        if status == "pending":
            key = normalize_url(url)
            if key not in queued:
                pending_store.add(job, source, decision.stage, decision.reasons)
                queued.add(key)
        else:
            # Journal first: the resolution must be persisted before the
            # candidate is reported/seen, otherwise a crash here loses it.
            try:
                resolved_store.add(
                    url, status, run_dir=run_dir.name, source=source,
                    stage=decision.stage,
                    match_percent=decision.match.match_percent if decision.match else None,
                    reason="; ".join(decision.reasons),
                )
            except (OSError, ResolvedError) as exc:
                print(
                    f"[{source}] WARNING resolved journal write failed for "
                    f"{url}: {exc} — candidate re-queued for safety"
                )
                key = normalize_url(url)
                if key not in queued:
                    pending_store.add(
                        job, source, decision.stage,
                        [f"resolved journal write failed: {exc}"],
                    )
                    queued.add(key)
                continue
        summary.setdefault(source, {"fetched": 0, "new": 0, "pass": 0, "skip": 0,
                                    "pending": 0, "candidate": 0})
        summary[source][status] = summary[source].get(status, 0) + 1
        report_item = ReportJob.from_decision(
            decision.to_dict(), job, found_at=started_at.strftime("%H:%M")
        )
        if report_item is not None:
            report_items.append(report_item)
        print(f"[{source}] {status.upper():7s} {str(job.get('title'))[:60]} "
              f"| match={(decision.to_dict().get('match') or {}).get('match_percent')}")

    # Resolve the pending queue: entries that already carry an agent score
    # are decided here (scores recorded between runs by the agent).
    # Resolved entries leave the queue; Skip URLs go to dead_urls; Pass
    # items join this run's report. Still-unscored entries stay pending.
    for entry in pending_store.entries():
        job, source = entry.get("job") or {}, entry.get("source", "")
        url = entry.get("url", "")
        decision = filter_job(job, source=source, scores=scores)
        status = decision.status.value
        if status not in ("pass", "skip"):
            continue
        # Journal before removal: never drop a Pending entry whose resolution
        # could not be persisted.
        try:
            resolved_store.add(
                url, status, run_dir=run_dir.name, source=source,
                stage=decision.stage,
                match_percent=decision.match.match_percent if decision.match else None,
                reason="; ".join(decision.reasons),
            )
        except (OSError, ResolvedError) as exc:
            print(
                f"[{source}] WARNING resolved journal write failed for "
                f"{url}: {exc} — entry kept in pending"
            )
            continue
        pending_store.remove(url)
        store.mark_seen([url])
        summary.setdefault(source, {"fetched": 0, "new": 0, "pass": 0, "skip": 0,
                                    "pending": 0, "candidate": 0})
        summary[source][status] = summary[source].get(status, 0) + 1
        report_item = ReportJob.from_decision(
            decision.to_dict(), job, found_at=started_at.strftime("%H:%M")
        )
        if report_item is not None:
            report_items.append(report_item)
        print(f"[{source}] {status.upper():7s} (pending resolved) "
              f"{str(job.get('title'))[:60]} "
              f"| match={(decision.to_dict().get('match') or {}).get('match_percent')}")

    store.save()
    report_path = write_run_report(report_items, started_at)

    print("\n=== REPORT SUMMARY ===")
    for source, counts in summary.items():
        print(f"  {source}: {counts}")
    print(f"  report: {report_path or 'none (0 passed)'}")
    print(f"  passed into report: {len(report_items)}")

    if args.notify:
        from notify import send_telegram

        text = build_run_summary(
            summary, report_items,
            str(report_path) if report_path else "no report (0 passed)",
            started_at, query=meta.get("query"), overflow=overflow
        )
        ok = send_telegram(text)
        print(f"  notify: {'sent' if ok else 'FAILED'}")
    return 0


async def main() -> int:
    parser = argparse.ArgumentParser(description="CareerPilot E2E runner")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch_p = sub.add_parser("fetch", help="fetch → dedup → hard filters → candidates")
    fetch_p.add_argument("--limit", type=int, default=5, help="jobs per browser source")
    fetch_p.add_argument("--query", default="backend", help="search query")
    report_p = sub.add_parser("report", help="resolve scored candidates → report")
    report_p.add_argument("--run-dir", default=None, help="run dir (default: latest)")
    report_p.add_argument(
        "--notify", action="store_true",
        help="send Telegram summary of the run after writing the report",
    )
    args = parser.parse_args()
    if args.command == "fetch":
        return await cmd_fetch(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))