"""CareerPilot Core report: нейтральная оркестрация отчёта (T026).

Ответственность: чтение run-артефактов, разрешение кандидатов и очереди pending по
скорам через filtering engine, запись журнала/очереди/seen ТОЛЬКО через store-layer,
формирование отчёта через reporting writer (инъекция `write_report`), хуки
sweep/rotation/quarantine под global lock. Платформенная специфика отсутствует;
формат результатов и обработка ошибок сохранены (перенос из scripts/run_e2e cmd_report).
"""
import json
from datetime import datetime
from pathlib import Path

from dedup.store import normalize_url
from filtering import ResolvedError, filter_job
from filtering.config import resolve_config_dir
from reporting import ReportJob
from store_layer import api as layer
from store_layer.locks import global_lock

from . import artifacts, quarantine, rotation, sweep


def _runs_root() -> Path:
    return resolve_config_dir() / "runs"


def run_report_cycle(run_dir, write_report=None, notify=False) -> int:
    """Один report-цикл; возвращает 0 (формат вывода сохранён)."""
    if write_report is None:
        from reporting import write_run_report as write_report

    run_dir = Path(run_dir)
    cand_path = run_dir / "candidates.json"
    if cand_path.exists():
        data = json.loads(cand_path.read_text(encoding="utf-8"))
        candidates = data.get("candidates") if isinstance(data, dict) else data
    else:
        # Прогон мог быть ротирован/взят в карантин предыдущим циклом:
        # очередь pending всё ещё обрабатывается, артефактов нет.
        print(f"  run dir {run_dir.name}: candidates.json missing "
              "(rotated/quarantined) — pending queue only")
        candidates = []
    summary_path = run_dir / "summary.json"
    if summary_path.exists():
        meta = json.loads(summary_path.read_text(encoding="utf-8"))
    else:
        meta = {"started_at": datetime.now().isoformat(), "query": None,
                "summary": {}}
    started_at = datetime.fromisoformat(meta["started_at"])

    scores = layer.read_scores().by_url()
    pending = layer.read_pending()
    resolved = layer.read_resolved()
    overflow = pending.overflow_count()
    if overflow:
        print(f"  pending overflow: {overflow} entries above warning threshold "
              f"(nothing evicted)")

    runs_root = _runs_root()
    resolved_path = resolve_config_dir() / "resolved.json"
    try:
        if resolved_path.is_dir():
            raise OSError("resolved journal unreadable (directory)")
        layer.read_resolved().entries()
    except (OSError, ValueError):
        print("sweep disabled: resolved journal unreadable")
        recovered = 0
    else:
        recovered = sweep.run_recovery_sweep(runs_root)
    if recovered:
        print(f"  sweep: recovered {recovered} candidate(s) into pending")

    report_items: list[ReportJob] = []
    summary: dict[str, dict[str, int]] = {
        src: dict(counts) for src, counts in meta["summary"].items()
    }
    queued = {
        normalize_url(str(e.get("url") or "")) for e in layer.read_pending().entries()
    }

    for item in candidates:
        job, source = item["job"], item["source"]
        url = str(job.get("url", ""))
        if resolved.contains(url):
            print(f"[{source}] RESOLVED {str(job.get('title'))[:60]} "
                  "(already in resolved journal — not re-queued)")
            continue
        decision = filter_job(job, source=source, scores=scores)
        status = decision.status.value
        if status == "pending":
            key = normalize_url(url)
            if key not in queued:
                layer.write_pending_add(job, source, decision.stage, decision.reasons)
                queued.add(key)
        else:
            # Journal first: the resolution must be persisted before the
            # candidate is reported/seen, otherwise a crash here loses it.
            try:
                layer.write_resolved_add(
                    url, status, run_dir=run_dir.name, source=source,
                    stage=decision.stage,
                    match_percent=decision.match.match_percent if decision.match else None,
                    reason="; ".join(decision.reasons),
                )
            except (OSError, ResolvedError) as exc:
                print(f"[{source}] WARNING resolved journal write failed for "
                      f"{url}: {exc} — candidate re-queued for safety")
                key = normalize_url(url)
                if key not in queued:
                    layer.write_pending_add(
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

    # Resolve the pending queue: entries with an agent score are decided here.
    for entry in layer.read_pending().entries():
        job, source = entry.get("job") or {}, entry.get("source", "")
        url = entry.get("url", "")
        decision = filter_job(job, source=source, scores=scores)
        status = decision.status.value
        if status not in ("pass", "skip"):
            continue
        # Journal before removal: never drop a Pending entry whose resolution
        # could not be persisted.
        try:
            layer.write_resolved_add(
                url, status, run_dir=run_dir.name, source=source,
                stage=decision.stage,
                match_percent=decision.match.match_percent if decision.match else None,
                reason="; ".join(decision.reasons),
            )
        except (OSError, ResolvedError) as exc:
            print(f"[{source}] WARNING resolved journal write failed for "
                  f"{url}: {exc} — entry kept in pending")
            continue
        layer.write_pending_remove(url)
        layer.write_seen_mark([url])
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

    report_path = write_report(report_items, started_at)

    print("\n=== REPORT SUMMARY ===")
    for source, counts in summary.items():
        print(f"  {source}: {counts}")
    print(f"  report: {report_path or 'none (0 passed)'}")
    print(f"  passed into report: {len(report_items)}")

    # Хуки lifecycle под global lock (T022): ротация + карантин каждый цикл report.
    with global_lock():
        rotation.run_rotation(runs_root)
        quarantine.run_quarantine_cycle(runs_root)

    if notify:
        from notify import send_telegram
        from reporting import build_run_summary

        text = build_run_summary(
            summary, report_items,
            str(report_path) if report_path else "no report (0 passed)",
            started_at, query=meta.get("query"), overflow=overflow,
        )
        ok = send_telegram(text)
        print(f"  notify: {'sent' if ok else 'FAILED'}")
    return 0