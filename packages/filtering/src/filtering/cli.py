"""CLI: `python -m filtering.cli retry|list`.

retry — re-runs the pipeline for every Pending entry (rules may be fixed,
job data may now be complete, LM Studio/Bonsai may be available again).
Resolved entries (Pass/Skip) are removed from the queue and printed;
still-Pending entries keep their attempt counter.

Hermes Agent workflow: run `retry`; for entries still Pending due to missing
job data, fetch details via MCP tools and re-add the updated job; for Match
unknown, ensure Bonsai is loaded in LM Studio and retry again.
"""

from __future__ import annotations

import argparse
import json
import sys

from .engine import filter_job
from .pending import PendingStore


def cmd_retry() -> int:
    store = PendingStore()
    entries = store.entries()
    resolved, still_pending = [], []
    for entry in entries:
        decision = filter_job(entry["job"], entry["source"])
        if decision.status.value in ("pass", "skip"):
            store.remove(entry["url"])
            resolved.append(decision.to_dict())
        else:
            store.bump_attempts(entry["url"])
            still_pending.append(
                {"url": entry["url"], "source": entry["source"],
                 "reasons": decision.reasons, "attempts": entry.get("attempts", 1) + 1}
            )
    print(json.dumps({"resolved": resolved, "still_pending": still_pending},
                     ensure_ascii=False, indent=2))
    return 0


def cmd_list() -> int:
    store = PendingStore()
    print(json.dumps(store.entries(), ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="filtering")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("retry", help="re-process pending jobs")
    sub.add_parser("list", help="show pending queue")
    args = parser.parse_args(argv)
    if args.command == "retry":
        return cmd_retry()
    return cmd_list()


if __name__ == "__main__":
    sys.exit(main())