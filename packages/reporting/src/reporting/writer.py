"""Cron run report writer.

Structure (user decision 2026-12-10):
    Jobs/YYYY-MM-DD/HH-MM.md
where HH-MM is the run START time (local). Each cron run creates a new file.

Only passed (Pass) vacancies go into the report — skip/pending are tracked
via dead_urls.json / pending.json and are NOT written here. Per source, jobs
are listed under a "Match (70-100%)" group, sorted by match percent descending
so the best matches are on top.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import resolve_jobs_dir

# Canonical source order and headings (same emoji as Jobs/_templates/daily.md)
SOURCES: list[tuple[str, str]] = [
    ("linkedin", "🔵 LinkedIn"),
    ("upwork", "🟣 Upwork"),
    ("remoteok", "🌐 RemoteOK"),
    ("weworkremotely", "📡 We Work Remotely"),
]

EMPTY_SOURCE_NOTE = "_Нет подходящих вакансий_"


@dataclass(frozen=True)
class ReportJob:
    source: str
    title: str
    url: str
    match_percent: float

    @classmethod
    def from_decision(cls, decision_dict: dict, job: dict) -> "ReportJob | None":
        """Build a report item from a filtering decision + job dict.

        Returns None for anything that is not a Pass (skip/pending never
        reach the report).
        """
        if decision_dict.get("status") != "pass":
            return None
        source = decision_dict.get("source") or job.get("source") or ""
        match = (decision_dict.get("match") or {}).get("match_percent")
        return cls(
            source=source,
            title=str(job.get("title") or decision_dict.get("url") or "unknown"),
            url=str(decision_dict.get("url") or job.get("url") or ""),
            match_percent=float(match) if match is not None else 0.0,
        )


def render_report(jobs: list[ReportJob], started_at: datetime) -> str:
    date = started_at.strftime("%Y-%m-%d")
    time = started_at.strftime("%H:%M")

    by_source: dict[str, list[ReportJob]] = {key: [] for key, _ in SOURCES}
    for job in jobs:
        if job.source not in by_source:
            raise ValueError(f"unknown source in report: {job.source!r}")
        by_source[job.source].append(job)

    lines = [
        "---",
        f'title: "Jobs run — {date} {time}"',
        f"date: {date}",
        f"time: {time}",
        "source: cron_run",
        "---",
        "",
        f"# Jobs — {date} {time}",
        "",
        "## Related",
        "- [[../../Profile/profile|Профиль]]",
        "- [[../../Config/settings|Настройки]]",
        "",
        "## Source",
        f"- **Run started:** {time} (local)",
        f"- **Vacancies passed:** {len(jobs)}",
        "",
        "---",
        "",
    ]

    for key, heading in SOURCES:
        lines.append(f"## {heading}")
        lines.append("")
        lines.append("### ✅ Match (70–100%)")
        lines.append("")
        items = sorted(by_source[key], key=lambda j: j.match_percent, reverse=True)
        if not items:
            lines.append(EMPTY_SOURCE_NOTE)
        else:
            for job in items:
                lines.append(f"- [{job.title}]({job.url}) — Match {job.match_percent:.0f}%")
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_run_report(
    jobs: list[ReportJob],
    started_at: datetime,
    jobs_dir: Path | None = None,
) -> Path:
    """Write the run report; returns the created file path.

    File name = run start time HH-MM.md; if a file already exists (two runs
    in the same minute), a -2, -3, ... suffix is added.
    """
    base = Path(jobs_dir) if jobs_dir else resolve_jobs_dir()
    day_dir = base / started_at.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)

    stem = started_at.strftime("%H-%M")
    path = day_dir / f"{stem}.md"
    suffix = 2
    while path.exists():
        path = day_dir / f"{stem}-{suffix}.md"
        suffix += 1

    content = render_report(jobs, started_at)
    # Atomic write (same pattern as dedup/pending)
    fd, tmp = tempfile.mkstemp(dir=str(day_dir), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path