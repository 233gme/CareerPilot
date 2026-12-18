"""CLI: `python -m filtering.cli score|retry|list`.

score — record the Hermes Agent's Match judgement for a job URL
(match 0..100, optional blockers separated by ';', optional reason).
Written to Config/scores.json; the pipeline consumes it by URL.

retry — re-runs the hard pipeline for every Pending entry (rules may be
fixed, job data may now be complete) and resolves entries whose agent
score is already recorded. Resolved entries (Pass/Skip) leave the queue;
still-Pending entries keep their attempt counter.

Hermes Agent workflow: score every candidate against MATCH_FILTER.md with
`score`; entries pending on missing job data are refetched via MCP tools and
re-added; `retry` then resolves whatever became decidable.
"""

from __future__ import annotations

import argparse
import json
import sys

from .engine import filter_job
from .resolved import ResolvedError
from .scores import ScoreError


def _layer():
    # ЛЕДНИЙ импорт: filtering.cli → store_layer (store-layer зависит от filtering;
    # module-level импорт создал бы циклическую зависимость пакетов).
    from store_layer import api as layer

    return layer


def cmd_score(url: str, match: float, blockers: str | None, reason: str) -> int:
    blocker_list = [b.strip() for b in blockers.split(";") if b.strip()] if blockers else []
    try:
        entry = _layer().write_scores_add(url, match, blocker_list, reason)
    except ScoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"url": url, **entry}, ensure_ascii=False, indent=2))
    return 0


def cmd_retry() -> int:
    layer = _layer()
    scores = layer.read_scores().by_url()
    entries = layer.read_pending().entries()
    resolved, still_pending = [], []
    for entry in entries:
        url = entry["url"]
        decision = filter_job(entry["job"], entry["source"], scores=scores)
        status = decision.status.value
        if status in ("pass", "skip"):
            # Journal first: a resolution that cannot be persisted must not
            # leave the queue, otherwise the decision is lost and the sweep
            # would resurrect the vacancy later.
            try:
                layer.write_resolved_add(
                    url, status, run_dir="",
                    source=entry["source"], stage=decision.stage,
                    match_percent=decision.match.match_percent if decision.match else None,
                    reason="; ".join(decision.reasons),
                )
            except (OSError, ResolvedError) as exc:
                print(
                    f"warning: resolved journal write failed for {url}: {exc} "
                    "— entry kept in pending",
                    file=sys.stderr,
                )
                still_pending.append({
                    "url": url, "source": entry["source"],
                    "reasons": [f"resolved journal write failed: {exc}"],
                    "attempts": entry.get("attempts", 1),
                })
                continue
            layer.write_pending_remove(url)
            layer.write_seen_mark([url])
            resolved.append(decision.to_dict())
        else:
            layer.write_pending_bump(url)
            still_pending.append(
                {"url": url, "source": entry["source"],
                 "reasons": decision.reasons, "attempts": entry.get("attempts", 1) + 1}
            )
    print(json.dumps({"resolved": resolved, "still_pending": still_pending},
                     ensure_ascii=False, indent=2))
    return 0


def cmd_list() -> int:
    print(json.dumps(_layer().read_pending().entries(), ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="filtering")
    sub = parser.add_subparsers(dest="command", required=True)
    score_p = sub.add_parser("score", help="record agent Match score for a URL")
    score_p.add_argument("--url", required=True)
    score_p.add_argument("--match", type=float, required=True, help="Match%% 0..100")
    score_p.add_argument("--blockers", default=None, help="critical blockers, ';' separated")
    score_p.add_argument("--reason", default="", help="short justification")
    sub.add_parser("retry", help="re-process pending jobs")
    sub.add_parser("list", help="show pending queue")
    args = parser.parse_args(argv)
    if args.command == "score":
        return cmd_score(args.url, args.match, args.blockers, args.reason)
    if args.command == "retry":
        return cmd_retry()
    return cmd_list()


if __name__ == "__main__":
    sys.exit(main())