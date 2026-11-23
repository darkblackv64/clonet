"""Overview for org admins: every Project, who owns it, what has gone quiet,
handoffs, and the audit trail (docs/12, phase 4). Read-only except for one
write: an admin can reassign any Project to another person on the team.

The org is always the CALLER'S OWN admin org, resolved server-side. There is
no org id in any URL, so there is nothing to tamper with. Non-admins get 403
from the helper; an admin asking for a Project outside their org gets 404.
"""

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Literal
from typing import Optional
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
from database.repositories import admin_overview as overview_repo
from database.repositories import org_events as events_repo
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from models import AdminProjectDetail
from models import AdminProjectList
from models import AdminSummary
from models import AuditList
from models import CrmAuditStatus
from models import DealMemberResponse
from models import HandoffCreate
from models import OrgEventList
from models import HandoffResponse
from routers.org import _require_admin
from services.deal_staleness import STALE_THRESHOLD_DAYS
from services.team_views import strip_contact_details


router = APIRouter()


@router.get('/org/admin/summary', response_model=AdminSummary)
async def admin_summary(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AdminSummary:
    admin = await _require_admin(db, user)
    return AdminSummary(**await overview_repo.summary(db, org_id=admin.org_id))


@router.get('/org/admin/projects', response_model=AdminProjectList)
async def admin_projects(
    owner_user_id: Optional[UUID] = None,
    quiet_only: bool = False,
    sort: Literal['quiet', 'recent'] = 'quiet',
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AdminProjectList:
    admin = await _require_admin(db, user)
    total, items = await overview_repo.list_projects(
        db,
        org_id=admin.org_id,
        owner_user_id=owner_user_id,
        quiet_only=quiet_only,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return AdminProjectList(total=total, items=items)


@router.get('/org/admin/projects/{deal_id}', response_model=AdminProjectDetail)
async def admin_project_detail(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AdminProjectDetail:
    """Read-only view of one Project in the admin's org. Memory is the shared
    snapshot (CRM facts; mail and Slack are count-only stubs)."""
    admin = await _require_admin(db, user)
    deal = await overview_repo.get_project(db, org_id=admin.org_id, deal_id=deal_id)
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Project not found')
    last_contacted = (await deals_repo.get_last_contacted_map(db, deals=[deal]))[deal.id]
    members = await team_repo.list_members_unchecked(db, deal_id=deal.id)
    handoffs = await team_repo.list_handoffs_unchecked(db, deal_id=deal.id)
    cutoff = datetime.now(timezone.utc) - timedelta(days=STALE_THRESHOLD_DAYS)
    return AdminProjectDetail(
        id=deal.id,
        name=deal.name,
        company_name=deal.company_name,
        external_crm=deal.external_crm,
        data_sources=list(deal.data_sources or []),
        memory=strip_contact_details(deal.memory) if deal.memory else deal.memory,
        memory_updated_at=deal.memory_updated_at,
        created_at=deal.created_at,
        last_activity_at=last_contacted,
        is_quiet=last_contacted <= cutoff,
        members=[
            DealMemberResponse(
                user_id=m.user_id,
                email=email,
                function=function,
                role=m.role,
                is_me=m.user_id == user.user_id,
            )
            for m, email, function in members
        ],
        handoffs=[HandoffResponse.model_validate(h) for h in handoffs],
    )


@router.get('/org/admin/audit', response_model=AuditList)
async def admin_audit(
    actor_user_id: Optional[UUID] = None,
    status_filter: Optional[CrmAuditStatus] = Query(default=None, alias='status'),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuditList:
    admin = await _require_admin(db, user)
    total, items = await overview_repo.list_audit(
        db,
        org_id=admin.org_id,
        actor_user_id=actor_user_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return AuditList(total=total, items=items)


@router.post(
    '/org/admin/projects/{deal_id}/reassign',
    response_model=HandoffResponse,
    status_code=status.HTTP_201_CREATED,
)
async def admin_reassign_project(
    deal_id: UUID,
    payload: HandoffCreate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HandoffResponse:
    """An admin moves any Project in their team to another person on the team
    (someone left, is overloaded, or the deal needs a different owner). This is
    the one write the admin overview allows. The previous owner stays on as a
    collaborator and the handoff history records that an admin did it."""
    await _require_admin(db, user)
    try:
        record = await team_repo.admin_reassign(
            db, deal_id=deal_id, admin_id=user.user_id,
            to_user_id=payload.to_user_id, note=payload.note,
        )
    except team_repo.NotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Project not found')
    except team_repo.NotOwnerError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Admins only.')
    except team_repo.NotInOrgError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='That person is not in your team.',
        )
    except team_repo.InvalidTargetError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail='They already own this project.'
        )
    return HandoffResponse.model_validate(record)


@router.get('/org/admin/events', response_model=OrgEventList)
async def admin_events(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgEventList:
    """The team change log: joins, removals, role changes, reassignments, renames and
    invites, newest first. Admins only."""
    admin = await _require_admin(db, user)
    total, items = await events_repo.list_events(db, org_id=admin.org_id, limit=limit, offset=offset)
    return OrgEventList(total=total, items=items)
