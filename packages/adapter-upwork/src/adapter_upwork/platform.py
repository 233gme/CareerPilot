"""Upwork Adapter (T027): платформенная логика Upwork БЕЗ MCP-поверхности и БЕЗ записей
в общие хранилища (FR-010). Платформенная реализация — во внутренних модулях
`adapter_upwork.tools.*`/`adapter_upwork.browser.*` (перенос T030; старые пакеты
удаляются только в T042); записи удалены:
dedup — read-only фильтр по seen (без mark_seen/save); pending не добавляется (добавляет
core при fetch); remote-boards фильтрация — без PendingStore. Общая бизнес-логика сюда
не выносится. Legacy-пакет `upwork-mcp` удалён в T042.
"""
from filtering import filter_job
from adapter_upwork.tools.jobs import (
    JobDetailsParams,
    JobSearchParams,
    get_job_details,
    list_job_links,
    search_jobs,
)
from adapter_upwork.tools.messages import MessagesParams, get_messages
from adapter_upwork.tools.profile import (
    get_connects_balance,
    get_my_profile,
    get_profile_stats,
)
from adapter_upwork.tools.proposals import (
    ProposalsParams,
    SubmitProposalParams,
    get_proposal_details,
    get_proposals,
    submit_proposal,
    withdraw_proposal,
)
from adapter_upwork.tools.remote_boards import (
    fetch_all_remote_boards,
    fetch_remoteok,
    fetch_weworkremotely,
)


async def search_jobs_adapter(
    query: str,
    category: str | None = None,
    budget_min: int | None = None,
    budget_max: int | None = None,
    experience_level: str | None = None,
    job_type: str | None = None,
    limit: int = 20,
    dedup: bool = True,
) -> list[dict]:
    """Поиск Upwork; dedup=True — read-only фильтр по seen (без записи dead_urls)."""
    params = JobSearchParams(
        query=query,
        category=category,
        budget_min=budget_min,
        budget_max=budget_max,
        experience_level=experience_level,
        job_type=job_type,
        limit=limit,
    )
    jobs = await search_jobs(params)
    if dedup:
        # FR-010/T031: чтение seen только через read-API Shared Store Layer.
        from store_layer import api as layer

        return layer.read_seen().filter_new(jobs)
    return jobs


def filter_job_decision(job: dict) -> dict:
    """Hard-фильтры + Match; решение возвращается без записи в pending (core добавит)."""
    return filter_job(job, source="upwork").to_dict()


async def get_job_details_adapter(job_url: str) -> dict:
    return await get_job_details(JobDetailsParams(job_url=job_url))


async def list_job_links_adapter(
    query: str, job_type: str | None = None, limit: int = 50
) -> list[dict]:
    return await list_job_links(JobSearchParams(query=query, job_type=job_type, limit=limit))


def _decisions(jobs: list[dict], source: str) -> list[dict]:
    """Решения фильтрации БЕЗ записи pending (в отличие от filter_fetched_jobs)."""
    decisions = []
    for job in jobs:
        if not isinstance(job, dict) or job.get("error"):
            continue
        decisions.append(filter_job(job, source=source).to_dict())
    return decisions


async def remote_ok_fetch_adapter(
    limit: int = 50, tags: list[str] | None = None, filter_jobs: bool = False
) -> list[dict]:
    jobs = await fetch_remoteok(limit, tags)
    if filter_jobs:
        return _decisions(jobs, "remoteok")
    return jobs


async def weworkremotely_fetch_adapter(
    limit: int = 50, category: str | None = None, filter_jobs: bool = False
) -> list[dict]:
    jobs = await fetch_weworkremotely(limit, category)
    if filter_jobs:
        return _decisions(jobs, "weworkremotely")
    return jobs


async def all_remote_boards_fetch_adapter(
    limit: int = 30, tags: list[str] | None = None
) -> dict[str, list[dict]]:
    return await fetch_all_remote_boards(limit, tags)


async def get_my_profile_adapter() -> dict:
    return await get_my_profile()


async def get_connects_balance_adapter() -> dict:
    return await get_connects_balance()


async def get_profile_stats_adapter() -> dict:
    return await get_profile_stats()


async def get_proposals_adapter(status: str = "active", limit: int = 20) -> list[dict]:
    return await get_proposals(ProposalsParams(status=status, limit=limit))


async def get_proposal_details_adapter(proposal_url: str) -> dict:
    return await get_proposal_details(proposal_url)


async def submit_proposal_adapter(
    job_url: str,
    cover_letter: str,
    rate: float | None = None,
    bid: float | None = None,
    answers: list[str] | None = None,
) -> dict:
    return await submit_proposal(
        SubmitProposalParams(job_url=job_url, cover_letter=cover_letter,
                             rate=rate, bid=bid, answers=answers)
    )


async def withdraw_proposal_adapter(proposal_url: str) -> dict:
    return await withdraw_proposal(proposal_url)


async def get_messages_adapter(
    room_id: str | None = None, unread_only: bool = False, limit: int = 20
) -> list[dict]:
    return await get_messages(MessagesParams(room_id=room_id, unread_only=unread_only, limit=limit))