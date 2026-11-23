from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from auth import get_current_user
from database import get_db
from database.repositories import deals as deals_repo
from models import ALLOWED_DATA_SOURCES
from models import DealCreate
from models import DealMemoryResponse
from models import DealPage
from models import DealPageCounts
from models import DealResponse
from models import DealUpdate
from services import deal_memory as deal_memory_service
from services.deal_staleness import STALE_THRESHOLD_DAYS


router = APIRouter()


async def _to_response(db: AsyncSession, deal, user_id: UUID) -> DealResponse:
    """Build a DealResponse with `last_contacted_at` and the team fields
    (caller's role, current owner, member count) attached.

    Single-deal convenience wrapper around `get_last_contacted_map` --
    see that function's docstring for why this isn't just `deal.updated_at`.
    """
    last_contacted = await deals_repo.get_last_contacted_map(db, deals=[deal])
    team = await deals_repo.get_team_info(db, deals=[deal], user_id=user_id)
    my_role, owner_id, member_count = team.get(deal.id, (None, None, 1))
    return DealResponse.model_validate(deal).model_copy(
        update={
            'last_contacted_at': last_contacted.get(deal.id),
            'my_role': my_role,
            'owner_user_id': owner_id,
            'member_count': member_count,
        }
    )


def _validate_data_sources(requested: list[str]) -> list[str]:
    """Sanitize and return the allowed sources, 400 on unknown values."""
    if not requested:
        return []
    deduped: list[str] = []
    for raw in requested:
        value = raw.strip().lower()
        if value not in ALLOWED_DATA_SOURCES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f'Unsupported data source: {raw!r}',
            )
        if value not in deduped:
            deduped.append(value)
    return deduped


@router.post('/deals', response_model=DealResponse, status_code=status.HTTP_201_CREATED)
async def create_deal(
    payload: DealCreate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealResponse:
    """Create a new deal owned by the authenticated user.

    `data_sources` (optional) lets a caller explicitly pin the integrations
    to pull memory from. Left empty (the normal case -- the "New Project"
    form no longer asks), it defaults to every integration this user
    currently has connected: requiring an upfront source pick was real
    friction for no benefit, since every source is queried in parallel
    regardless (bounded by the slowest one, not their count) and an
    irrelevant source's empty result is now just hidden rather than shown
    as a dead "no data" section (see `deal_memory.build_memory`). Values
    outside ALLOWED_DATA_SOURCES return 400.
    """
    sources = _validate_data_sources([s for s in payload.data_sources])
    if sources:
        connected = set(deal_memory_service.available_sources(str(user.user_id)))
        missing = [s for s in sources if s not in connected]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    'The following data sources are not connected yet: '
                    f'{", ".join(missing)}. Connect them in Integrations first.'
                ),
            )
    else:
        sources = deal_memory_service.available_sources(str(user.user_id))
    deal = await deals_repo.create(
        db,
        user_id=user.user_id,
        name=payload.name,
        company_name=payload.company_name,
        external_crm=payload.external_crm,
        external_id=payload.external_id,
        data_sources=sources,
    )
    if sources and deal.company_name:
        memory = await deal_memory_service.build_memory(
            user_id=str(user.user_id),
            data_sources=sources,
            company_name=deal.company_name,
        )
        deal = await deals_repo.set_memory(db, deal=deal, memory=memory)
    return await _to_response(db, deal, user.user_id)


@router.get('/deals/page', response_model=DealPage)
async def list_deals_page(
    q: str = Query(default='', max_length=200),
    view: Literal['all', 'mine', 'following', 'quiet'] = 'all',
    sort: Literal['recent', 'quiet'] = 'recent',
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealPage:
    """One page of the Projects you work, searched, filtered and sorted in the database
    (the Projects screen uses this, so it works with any number of Projects)."""
    page = await deals_repo.list_page(
        db, user_id=user.user_id, query=q, view=view, sort=sort, limit=limit, offset=offset,
        stale_after_days=STALE_THRESHOLD_DAYS,
    )
    items = [
        DealResponse.model_validate(deal).model_copy(update={
            'last_contacted_at': activity, 'my_role': role,
            'owner_user_id': owner_id, 'member_count': count,
        })
        for deal, activity, role, owner_id, count in page['items']
    ]
    return DealPage(total=page['total'], counts=DealPageCounts(**page['counts']), items=items)


@router.get('/deals', response_model=list[DealResponse])
async def list_deals(
    limit: int = 50,
    offset: int = 0,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DealResponse]:
    """List the deals the authenticated user works (owns or collaborates on), newest first."""
    rows = await deals_repo.list_for_user(db, user_id=user.user_id, limit=limit, offset=offset)
    last_contacted = await deals_repo.get_last_contacted_map(db, deals=rows)
    team = await deals_repo.get_team_info(db, deals=rows, user_id=user.user_id)
    out = []
    for d in rows:
        my_role, owner_id, member_count = team.get(d.id, (None, None, 1))
        out.append(
            DealResponse.model_validate(d).model_copy(
                update={
                    'last_contacted_at': last_contacted.get(d.id),
                    'my_role': my_role,
                    'owner_user_id': owner_id,
                    'member_count': member_count,
                }
            )
        )
    return out


@router.get('/deals/available-sources', response_model=list[str])
async def list_available_sources(
    user: CurrentUser = Depends(get_current_user),
) -> list[str]:
    """Return the data sources the user can pick for a new deal.

    These are the integrations this user currently has credentials for.
    UI uses this to render checkboxes in the "New deal" modal.
    """
    return deal_memory_service.available_sources(str(user.user_id))


@router.get('/deals/{deal_id}', response_model=DealResponse)
async def get_deal(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealResponse:
    deal = await deals_repo.get_for_user(db, deal_id=deal_id, user_id=user.user_id)
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')
    return await _to_response(db, deal, user.user_id)


@router.patch('/deals/{deal_id}', response_model=DealResponse)
async def update_deal(
    deal_id: UUID,
    payload: DealUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealResponse:
    deal = await deals_repo.get_for_user(db, deal_id=deal_id, user_id=user.user_id)
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')
    validated_sources = (
        _validate_data_sources([s for s in payload.data_sources])
        if payload.data_sources is not None
        else None
    )
    updated = await deals_repo.update(
        db,
        deal=deal,
        name=payload.name,
        company_name=payload.company_name,
        external_crm=payload.external_crm,
        external_id=payload.external_id,
        data_sources=validated_sources,
    )
    return await _to_response(db, updated, user.user_id)


@router.delete('/deals/{deal_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_deal(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = await deals_repo.delete_for_user(db, deal_id=deal_id, user_id=user.user_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')


@router.get('/deals/{deal_id}/memory', response_model=DealMemoryResponse)
async def get_deal_memory(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealMemoryResponse:
    """Read-only snapshot of a deal's memory for the sidebar 'Memory' panel."""
    deal = await deals_repo.get_for_user(db, deal_id=deal_id, user_id=user.user_id)
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')
    return DealMemoryResponse(
        deal_id=deal.id,
        memory=deal.memory,
        memory_updated_at=deal.memory_updated_at,
        data_sources=list(deal.data_sources or []),
    )


@router.post('/deals/{deal_id}/memory/refresh', response_model=DealMemoryResponse)
async def refresh_deal_memory(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealMemoryResponse:
    """Rebuild a deal's memory by re-fetching every declared source in parallel.

    Returns the fresh snapshot. Pre-condition: deal must have a non-empty
    `company_name` (we need something to scope the searches against).
    """
    deal = await deals_repo.get_for_user(db, deal_id=deal_id, user_id=user.user_id)
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')
    if not deal.company_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Deal has no company_name; memory cannot be built',
        )
    fresh = await deal_memory_service.build_memory(
        user_id=str(user.user_id),
        data_sources=list(deal.data_sources or []),
        company_name=deal.company_name,
    )
    memory, kept = deal_memory_service.merge_refresh(deal.memory, fresh)
    updated = await deals_repo.set_memory(db, deal=deal, memory=memory)
    return DealMemoryResponse(
        deal_id=updated.id,
        memory=updated.memory,
        memory_updated_at=updated.memory_updated_at,
        data_sources=list(updated.data_sources or []),
        warnings=[
            f'{source}: not refreshed with your account, showing the previous data. '
            'Connect it in Settings to refresh.'
            for source in kept
        ],
    )
