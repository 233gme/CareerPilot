"""LinkedIn Adapter (T028): платформенная логика LinkedIn guest API БЕЗ HTTP-поверхности
и БЕЗ `_apply_dedup` (FR-010): дедуп-запись в dead_urls удалена; dedup=True — read-only
фильтр по seen. Поле `filtered` исключено (решение аудита паритета 2026-12-16).
Общая бизнес-логика сюда не выносится; legacy-пакет `linkedin-mcp` удалён в T042.
"""
from filtering import filter_job
from adapter_linkedin.tools.jobs import (
    JobDetailsParams,
    JobSearchParams,
    get_job_details,
    search_jobs,
    search_jobs_paginated,
)


def _params_from(req: dict) -> JobSearchParams:
    return JobSearchParams(
        keywords=req.get("keywords", ""),
        location=req.get("location", ""),
        distance=req.get("distance", 25),
        time_posted=req.get("time_posted", "any"),
        job_type=req.get("job_type", ""),
        experience_level=req.get("experience_level", ""),
        work_type=req.get("work_type", ""),
        easy_apply=req.get("easy_apply", False),
        limit=req.get("limit", 20),
    )


def _dedup_readonly(jobs: list[dict], enabled: bool) -> list[dict]:
    if not enabled:
        return jobs
    # FR-010/T031: чтение seen только через read-API Shared Store Layer
    # (без прямой инстанциации DedupStore и без mark_seen/save).
    from store_layer import api as layer

    return layer.read_seen().filter_new(jobs)


async def search_jobs_adapter(req: dict) -> dict:
    """Пагинированный поиск; ответ без поля `filtered`; ошибка → success=False."""
    try:
        jobs = await search_jobs_paginated(_params_from(req))
        return {"success": True, "data": _dedup_readonly(jobs, req.get("dedup", True))}
    except Exception as exc:  # noqa: BLE001 — паритет «HTTP 200 + success=false»
        return {"success": False, "data": [], "error": str(exc)}


async def search_jobs_direct_adapter(req: dict) -> dict:
    """Одностраничный поиск; ответ без поля `filtered`; ошибка → success=False."""
    try:
        jobs = await search_jobs(_params_from(req))
        return {"success": True, "data": _dedup_readonly(jobs, req.get("dedup", True))}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "data": [], "error": str(exc)}


async def get_job_details_adapter(params) -> dict:
    """Детали вакансии; ошибка → success=False."""
    try:
        job = await get_job_details(params)
        return {"success": True, "data": job}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}


def filter_job_adapter(job: dict) -> dict:
    """Hard-фильтр одной вакансии; ошибка → success=False."""
    try:
        decision = filter_job(job, source="linkedin")
        return {"success": True, "data": decision.to_dict()}
    except Exception as exc:  # noqa: BLE001
        return {"success": False, "error": str(exc)}