"""Daily jobs report writer — Jobs/YYYY-MM-DD.md, appended across runs.

Format (user decision 2026-12-15):
- ONE FILE per date (not a folder): Jobs/YYYY-MM-DD.md.
- Frontmatter properties: date, created time, Vacancies (total count) and
  per-platform counts (LinkedIn, Upwork, RemoteOK, We Work Remotely), plus
  one history property per run: key = run end time ("HH:MM"), value = how
  many vacancies that run added to the file (0 for a zero-pass run).
- One "## <Platform>" block per platform that has passed vacancies;
  platforms with nothing are omitted. Blocks separated by "---".
- Item line: "- HH:MM [Title](url) — Match NN%", where HH:MM is the time
  the vacancy was found (run start time).
- Runs APPEND to the existing file: created time stays, counts refresh,
  a history property is added, duplicate URLs are skipped, within one run
  the best matches go first.

Only passed (Pass) vacancies are written — skip/pending are tracked via
dead_urls.json / pending.json and never reach the report. The date file is
created on the first run of the day even with zero passed vacancies
(frontmatter only, no platform blocks).
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import resolve_jobs_dir

# Canonical source order and labels (канон формата отчёта живёт здесь)
SOURCES: list[tuple[str, str]] = [
    ("linkedin", "LinkedIn"),
    ("upwork", "Upwork"),
    ("remoteok", "RemoteOK"),
    ("weworkremotely", "We Work Remotely"),
]

_LABELS = dict(SOURCES)
_URL_RE = re.compile(r"\]\(([^)]+)\)")


@dataclass(frozen=True)
class ReportJob:
    source: str
    title: str
    url: str
    match_percent: float
    found_at: str = ""  # HH:MM — time the vacancy was found (run start)

    @classmethod
    def from_decision(
        cls, decision_dict: dict, job: dict, found_at: str = ""
    ) -> "ReportJob | None":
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
            found_at=found_at,
        )


def _parse_date_file(text: str) -> tuple[dict, list[tuple[str, int]], dict[str, list[str]]]:
    """Split an existing date file into (frontmatter, history, platform blocks)."""
    fm: dict[str, str] = {}
    history: list[tuple[str, int]] = []
    blocks: dict[str, list[str]] = {}
    if not text.startswith("---"):
        return fm, history, blocks
    end = text.find("\n---", 3)
    if end == -1:
        return fm, history, blocks
    for line in text[3:end].splitlines():
        m = re.match(r'^"?(\d{2}:\d{2})"?\s*:\s*(\d+)\s*$', line)
        if m:
            history.append((m.group(1), int(m.group(2))))
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            fm[key.strip()] = value.strip().strip('"')
    body = text[end + 4:]
    for chunk in body.split("\n---\n"):
        lines = chunk.splitlines()
        idx = 0
        while idx < len(lines) and not lines[idx].strip():
            idx += 1
        if idx >= len(lines) or not lines[idx].strip().startswith("## "):
            continue
        label = lines[idx].strip()[3:].strip()
        src = next((k for k, v in _LABELS.items() if v == label), None)
        if src is None:
            continue
        blocks[src] = [ln for ln in lines[idx + 1:] if ln.startswith("- ")]
    return fm, history, blocks


def write_run_report(
    jobs: list[ReportJob],
    started_at: datetime,
    jobs_dir: Path | None = None,
) -> Path:
    """Append passed jobs to Jobs/<date>.md; returns the path.

    The date file is created on the first run of the day even when there
    are no passed jobs (frontmatter only, Vacancies: "0", no blocks).
    """
    base = Path(jobs_dir) if jobs_dir else resolve_jobs_dir()
    date = started_at.strftime("%Y-%m-%d")
    path = base / f"{date}.md"
    now = datetime.now()

    fm: dict[str, str] = {}
    history: list[tuple[str, int]] = []
    blocks: dict[str, list[str]] = {}
    created = started_at.strftime("%H:%M")
    if path.exists():
        fm, history, blocks = _parse_date_file(path.read_text(encoding="utf-8"))
        created = fm.get("created time") or created

    known_urls: set[str] = set()
    for lines in blocks.values():
        for ln in lines:
            m = _URL_RE.search(ln)
            if m:
                known_urls.add(m.group(1))
    added = 0
    for job in sorted(jobs, key=lambda j: -j.match_percent):
        if job.source not in _LABELS:
            raise ValueError(f"unknown source in report: {job.source!r}")
        if job.url in known_urls:
            continue
        known_urls.add(job.url)
        added += 1
        found = job.found_at or started_at.strftime("%H:%M")
        line = f"- {found} [{job.title}]({job.url}) — Match {job.match_percent:.0f}%"
        blocks.setdefault(job.source, []).append(line)

    counts = {src: len(lines) for src, lines in blocks.items() if lines}
    total = sum(counts.values())

    # run history property: key = run end time, value = vacancies added by
    # this run (delta; 0 for a zero-pass run)
    entry = (now.strftime("%H:%M"), added)
    for i, (t, _) in enumerate(history):
        if t == entry[0]:
            history[i] = entry
            break
    else:
        history.append(entry)

    out = [
        "---",
        f"date: {date}",
        f"created time: {created}",
        f'Vacancies: "{total}"',
    ]
    for src, label in SOURCES:
        if counts.get(src):
            out.append(f"{label}: {counts[src]}")
    for t, n in history:
        out.append(f'"{t}": {n}')
    out.append("---")

    order = [src for src, _ in SOURCES if counts.get(src)]
    match_re = re.compile(r"— Match (\d+)%")

    def _match_value(ln: str) -> float:
        m = match_re.search(ln)
        return float(m.group(1)) if m else 0.0

    for i, src in enumerate(order):
        lines = sorted(blocks[src], key=_match_value, reverse=True)
        out.append("")
        out.append(f"## {_LABELS[src]}")
        out.append("")
        out.extend(lines)
        if i != len(order) - 1:
            out.append("")
            out.append("---")

    content = "\n".join(out) + "\n"
    base.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(base), suffix=".tmp")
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