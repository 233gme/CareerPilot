"""Telegram summary of an E2E run (Блок 3, IDEA.md этап 5 / cron).

Format (user decision 2026-12-15): status header, date/query line, one
"- source: k=v ..." line per source, Pass count (+ items), "report: ready".
"""

from __future__ import annotations

from datetime import datetime

from .writer import ReportJob


def build_run_summary(
    summary: dict[str, dict[str, int]],
    report_items: list[ReportJob],
    report_path: str,
    started_at: datetime,
    query: str = "",
    max_items: int = 10,
    overflow: int = 0,
) -> str:
    """Plain-text run summary for Telegram (notify channel).

    `summary` maps source -> counts (fetched/new/pass/skip/pending[, cf]);
    `report_items` are the Pass jobs (report content). Truncates long pass
    lists with a "+N more" line. `report_path` is kept for callers; the
    message itself says "report: ready" (the file lives in the vault).
    `overflow` > 0 adds a pending-queue overflow warning line (no eviction).
    """
    stamp = f"{started_at:%Y-%m-%d %H:%M}"
    lines = ["CareerPilot - done", f"{stamp} | query: {query}" if query else stamp]
    for source, counts in summary.items():
        counts_str = " ".join(f"{k}={v}" for k, v in counts.items())
        lines.append(f"- {source}: {counts_str}")
    if overflow:
        lines.append(
            f"- pending overflow: {overflow} entries above warning threshold "
            "(nothing evicted)"
        )
    lines.append(f"Pass: {len(report_items)} | Report: ready")
    for item in report_items[:max_items]:
        lines.append(f"  - {item.title} — {item.match_percent:.0f}% ({item.source})")
    if len(report_items) > max_items:
        lines.append(f"  ... +{len(report_items) - max_items} more")
    return "\n".join(lines)