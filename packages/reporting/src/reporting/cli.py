"""CLI: `python -m reporting.cli write [--file decisions.json] [--started-at ISO]`.

Input JSON: list of filtering decisions (filter_job(...).to_dict() shape)
paired with job data, or a pre-built list of report items:
    [{"source": "upwork", "title": "...", "url": "...", "match_percent": 92,
      "found_at": "10:30"}, ...]

Appends passed jobs to Jobs/<YYYY-MM-DD>.md (one file per date) and prints
the path. Cron calls this after search → dedup → filter; pass only Pass
decisions.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .writer import ReportJob, write_run_report


def _load_items(payload) -> list[ReportJob]:
    items: list[ReportJob] = []
    for entry in payload:
        if "match_percent" in entry and "source" in entry:
            items.append(
                ReportJob(
                    source=entry["source"],
                    title=entry.get("title", ""),
                    url=entry.get("url", ""),
                    match_percent=float(entry["match_percent"]),
                    found_at=entry.get("found_at", ""),
                )
            )
        elif "decision" in entry and "job" in entry:
            job = ReportJob.from_decision(
                entry["decision"], entry["job"],
                found_at=entry.get("found_at", ""),
            )
            if job:
                items.append(job)
        else:
            raise ValueError(f"unrecognized report entry: {str(entry)[:120]}")
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reporting")
    sub = parser.add_subparsers(dest="command", required=True)
    write = sub.add_parser("write", help="write a cron run report")
    write.add_argument("--file", help="JSON file with report items (default: stdin)")
    write.add_argument("--started-at", help="run start time, ISO 8601 (default: now)")
    args = parser.parse_args(argv)

    raw = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    payload = json.loads(raw)
    if not isinstance(payload, list):
        print("error: JSON must be a list", file=sys.stderr)
        return 1

    items = _load_items(payload)
    started_at = datetime.fromisoformat(args.started_at) if args.started_at else datetime.now()
    path = write_run_report(items, started_at)
    print(str(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())