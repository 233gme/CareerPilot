"""Telegram summary of an E2E run (Блок 3, IDEA.md этап 5 / cron)."""

from __future__ import annotations

from datetime import datetime

from .writer import ReportJob

_SOURCE_ICONS = {
    "upwork": "🟣",
    "linkedin": "🔵",
    "remoteok": "🌐",
    "weworkremotely": "📡",
}


def build_run_summary(
    summary: dict[str, dict[str, int]],
    report_items: list[ReportJob],
    report_path: str,
    started_at: datetime,
    query: str = "",
    max_items: int = 10,
) -> str:
    """Plain-text run summary for Telegram (notify channel).

    `summary` maps source -> counts (fetched/new/pass/skip/pending[, cf]);
    `report_items` are the Pass jobs (report content). Truncates long pass
    lists with a "+N more" line.
    """
    header = f"CareerPilot run {started_at:%Y-%m-%d %H:%M}"
    if query:
        header += f" | query: {query}"
    lines = [header]
    for source, counts in summary.items():
        icon = _SOURCE_ICONS.get(source, "•")
        counts_str = " ".join(f"{k}={v}" for k, v in counts.items())
        lines.append(f"{icon} {source}: {counts_str}")
    lines.append(f"Pass: {len(report_items)}")
    for item in report_items[:max_items]:
        lines.append(f"  - {item.title} — {item.match_percent:.0f}% ({item.source})")
    if len(report_items) > max_items:
        lines.append(f"  ... +{len(report_items) - max_items} more")
    lines.append(f"report: {report_path}")
    return "\n".join(lines)