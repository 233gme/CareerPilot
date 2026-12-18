"""CareerPilot Core quarantine: карантинный цикл (FR-005, data-model QuarantineRun).

Pre-delete-проверки (a)–(e): возраст > ttl; per-run lock свободен И удерживается от
проверки до завершения удаления каталога (D1-fix: TOCTOU закрыт — fetch-фаза P3–P4 не
может вклиниться между проверкой и rmtree); сохранность кандидатов по pending/journal
(включая архивы; seen — НЕ доказательство); resolved.json читается; temp-файлы
безопасны. Hard-skip-only прогон удаляется ТОЛЬКО после подтверждённого аудиторного
события (семантика T010: полный набор URL+причин). При провале любой проверки — прогон
остаётся в карантине и перепроверяется каждый цикл report; ручное вмешательство не
предусматривается. Ошибка одного run-каталога изолируется (N1-fix: fail-closed по
каталогу, остальные каталоги обрабатываются). Выполняется под global lock (хук цикла
report); порядок блокировок global → per-run (NB) соблюдён, deadlock исключён (NB без
ожидания); lock освобождается при любом исходе контекста."""
import json
import shutil
from pathlib import Path

from store_layer import api as layer
from store_layer.locks import per_run_lock

from .rotation import _parse_age_days


def _resolved_readable() -> bool:
    try:
        layer.read_resolved().entries()
        return True
    except Exception:  # noqa: BLE001 — любой сбой чтения журнала блокирует удаления
        return False


def _preserved(url: str) -> bool:
    """Сохранность кандидата: в активной pending-очереди ИЛИ в журнале (включая архивы)."""
    if any(e.get("url") == url for e in layer.read_pending().entries()):
        return True
    return layer.read_resolved().contains(url)


def _hard_skip_reasons(entry: dict) -> list:
    """Все причины hard-skip из журнальной записи (reason мог быть склеен через ';')."""
    reason = entry.get("reason") or ""
    parts = [p.strip() for p in reason.split(";") if p.strip()]
    return parts or ["hard-skip"]


def run_quarantine_cycle(runs_root, ttl_days=7, now=None):
    """Один карантинный цикл; возвращает список удалённых имён."""
    deleted = []
    with layer.global_lock():
        root = Path(runs_root)
        if not root.exists():
            return deleted
        if not _resolved_readable():
            return deleted  # проверка (d): журнал не читается — удаления запрещены
        for rd in sorted(root.iterdir()):
            if not rd.is_dir() or rd.name.startswith("."):
                continue
            if (rd / ".recovered").exists():
                continue  # swept — объект ротации, не карантина
            age = _parse_age_days(rd.name, now)
            if age is None or age <= ttl_days:
                continue  # проверка (a): возраст
            # D1-fix: per-run lock (NB) удерживается от проверки до удаления каталога.
            # Занятый lock (BlockingIOError) или ошибка каталога (N1) — пропуск БЕЗ
            # удаления (fail-closed); цикл продолжает остальные каталоги.
            try:
                with per_run_lock(rd.name, blocking=False):
                    if any(p.suffix == ".tmp" for p in rd.iterdir()):
                        continue  # проверка (e): temp-файлы — отложить
                    cand = rd / "candidates.json"
                    if not cand.exists():
                        continue  # сохранность не подтвердить — карантин
                    try:
                        data = json.loads(cand.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue  # битые артефакты — карантин
                    if isinstance(data, dict):
                        jobs = data.get("candidates") or []
                    elif isinstance(data, list):
                        jobs = data  # legacy-формат: список записей кандидатов
                    else:
                        continue
                    # записи могут быть {"job": ..., "source": ...} или плоскими job-dict
                    jobs = [
                        (u.get("job") if isinstance(u.get("job"), dict) else u)
                        for u in jobs if isinstance(u, dict)
                    ]
                    resolved = layer.read_resolved()
                    # N2-fix: полнота hard-skip аудита для СМЕШАННЫХ прогонов — URL и все
                    # причины hard-skip-кандидатов фиксируются в аудите до удаления;
                    # дедуп (run_dir, URL) и additive merge причин сохраняются (T010).
                    hard_skip = [
                        (u.get("url"), (resolved.get(u.get("url")) or {}))
                        for u in jobs
                    ]
                    if not all(_preserved(u.get("url")) for u in jobs):
                        continue  # проверка (c): сохранность не подтверждена — карантин
                    entries = [{
                        "url": url,
                        "reasons": _hard_skip_reasons(entry),
                    } for url, entry in hard_skip if entry.get("status") == "skip"]
                    hard_skip_urls = [
                        url for url, entry in hard_skip if entry.get("status") == "skip"
                    ]
                    if entries:
                        try:
                            layer.append_audit_event(rd.name, entries)
                        except OSError:
                            continue  # аудит не записан — удаление запрещено
                        if not layer.audit_record_complete(rd.name, hard_skip_urls):
                            continue  # неполная запись — удаление запрещено
                    try:
                        layer.append_audit_event(rd.name, entries)  # аудит удаления (идемпотентен)
                    except OSError:
                        continue
                    shutil.rmtree(rd)
                    deleted.append(rd.name)
            except OSError:
                # per-run lock занят (fetch-фаза P3–P4) или ошибка одного каталога (N1):
                # пропуск без удаления; per-run lock освобождён контекстом при любом исходе.
                continue
    return deleted