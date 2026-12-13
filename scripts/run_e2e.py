"""CareerPilot E2E runner (BRIEF #9).

Pipeline: fetch (4 sources) → dedup → hard filters → Match (Bonsai) → report.

Usage:
    uv run python scripts/run_e2e.py [--limit N] [--query TEXT]

Writes the run report to <vault>/Agent/CareerPilot/Jobs/YYYY-MM-DD/HH-MM.md
(passed jobs only) and prints a per-source summary. Pending jobs are recorded
by the filtering engine into Config/pending.json for retry; skipped URLs go
into dead_urls.json via the dedup store.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime

from dedup import DedupStore
from filtering import PendingStore, filter_job
from lmstudio import LMStudioClient
from reporting import ReportJob, build_run_summary, write_run_report


async def fetch_all(query: str, limit: int) -> dict[str, list[dict]]:
    from upwork_mcp.tools.jobs import JobSearchParams as UpworkParams
    from upwork_mcp.tools.jobs import search_jobs as upwork_search
    from upwork_mcp.tools.remote_boards import fetch_remoteok, fetch_weworkremotely
    from linkedin_mcp.tools.jobs import JobSearchParams as LinkedinParams
    from linkedin_mcp.tools.jobs import search_jobs as linkedin_search

    sources: dict[str, list[dict]] = {}
    sources["upwork"] = await upwork_search(UpworkParams(query=query, limit=limit))
    sources["linkedin"] = await linkedin_search(
        LinkedinParams(keywords=query, time_posted="past_week", limit=limit)
    )
    sources["remoteok"] = await fetch_remoteok(limit=limit * 4)
    sources["weworkremotely"] = await fetch_weworkremotely(limit=limit * 4)
    return sources


def _is_cf(result: list[dict] | dict) -> bool:
    from shared_browser.cloudflare import is_cloudflare

    return is_cloudflare(result)


async def main() -> int:
    parser = argparse.ArgumentParser(description="CareerPilot E2E run")
    parser.add_argument("--limit", type=int, default=5, help="jobs per browser source")
    parser.add_argument("--query", default="backend", help="search query")
    parser.add_argument(
        "--notify",
        action="store_true",
        help="send Telegram summary of the run after writing the report",
    )
    args = parser.parse_args()

    started_at = datetime.now()
    sources = await fetch_all(args.query, args.limit)

    store = DedupStore()
    pending_store = PendingStore()
    client = LMStudioClient()
    report_items: list[ReportJob] = []
    summary: dict[str, dict[str, int]] = {}

    for source, jobs in sources.items():
        if _is_cf(jobs):
            summary[source] = {"fetched": 0, "new": 0, "pass": 0, "skip": 0, "pending": 0, "cf": 1}
            print(f"[{source}] CLOUDFLARE challenge — moved on (guard notified)")
            continue

        new_jobs = store.filter_new(jobs)
        counts = {"fetched": len(jobs), "new": len(new_jobs), "pass": 0, "skip": 0, "pending": 0}
        seen_urls: list[str] = []

        for job in new_jobs:
            decision = filter_job(job, source=source, match_client=client)
            status = decision.status.value
            counts[status] = counts.get(status, 0) + 1
            if status == "pending":
                pending_store.add(job, source, decision.stage, decision.reasons)
            item = ReportJob.from_decision(decision.to_dict(), job)
            if item is not None:
                report_items.append(item)
            if status in ("pass", "skip"):
                seen_urls.append(job.get("url", ""))
            print(
                f"[{source}] {status.upper():7s} {str(job.get('title'))[:60]} "
                f"| match={ (decision.to_dict().get('match') or {}).get('match_percent') }"
            )

        store.mark_seen(seen_urls)
        summary[source] = counts

    store.save()
    report_path = write_run_report(report_items, started_at)

    print("\n=== SUMMARY ===")
    for source, counts in summary.items():
        print(f"  {source}: {counts}")
    print(f"  report: {report_path}")
    print(f"  passed into report: {len(report_items)}")

    if args.notify:
        from notify import send_telegram

        text = build_run_summary(
            summary, report_items, str(report_path), started_at, query=args.query
        )
        ok = send_telegram(text)
        print(f"  notify: {'sent' if ok else 'FAILED'}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))