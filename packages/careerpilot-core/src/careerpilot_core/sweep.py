"""CareerPilot Core recovery sweep: восстановление прогонов с необработанными
кандидатами НЕЗАВИСИМО от возраста и окна сканирования (FR-003); полный обход каталога
runs/ (вне окна newest-N); идемпотентный re-queue с guard'ами «не в pending ∪ не в
журнале (включая архивы)»; маркер `.recovered` пишется под global lock после потребления
кандидатов (data-model Markers)."""
import json
from pathlib import Path

from store_layer import api as layer

from .artifacts import _fingerprint


def _preserved(url: str) -> bool:
    if any(e.get("url") == url for e in layer.read_pending().entries()):
        return True
    return layer.read_resolved().contains(url)


def run_recovery_sweep(runs_root):
    """Re-queue новых кандидатов из прогонов без `.recovered`; возвращает число re-queue."""
    requeued = 0
    with layer.global_lock():
        root = Path(runs_root)
        if not root.exists():
            return 0
        for rd in sorted(root.iterdir()):
            if not rd.is_dir() or rd.name.startswith("."):
                continue
            if (rd / ".recovered").exists():
                continue  # уже потреблён — повторный sweep идемпотентен
            cand = rd / "candidates.json"
            if not cand.exists():
                continue  # отсутствующие артефакты — зона карантина, не sweep
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                print(f"[sweep] skip broken candidates.json in {rd.name}")
                continue
            if isinstance(data, dict):
                jobs = data.get("candidates") or []
            else:
                jobs = data or []  # legacy-формат: список кандидатов
            for item in jobs:
                if not isinstance(item, dict):
                    continue
                job = item.get("job") if isinstance(item.get("job"), dict) else item
                source = item.get("source") or job.get("source") or "unknown"
                job = dict(job)
                job.setdefault("source", source)
                url = job.get("url")
                if not url or _preserved(url):
                    continue  # guard: в pending или журнале (включая архивы) — не дублируем
                layer.write_pending_add(
                    job, source, "match",
                    ["recovered: awaiting agent score"],
                )
                requeued += 1
            layer.atomic_write_json(
                rd / ".recovered",
                {"type": "recovered", "fingerprint": _fingerprint(cand)},
            )
    return requeued