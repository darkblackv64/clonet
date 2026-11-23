from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from database import access
from database.models import ChatSession
from database.models import Deal
from database.models import DealMember


async def create(
    db: AsyncSession,
    *,
    user_id: UUID,
    name: str,
    company_name: Optional[str] = None,
    external_crm: Optional[str] = None,
    external_id: Optional[str] = None,
    data_sources: Optional[list[str]] = None,
) -> Deal:
    """Insert a new deal owned by `user_id` and return the persisted row.

    The deal is attached to the creator's org (a personal one is created
    on first use) and the creator becomes its `owner` member, in one
    transaction -- a deal with no owner row would be unreachable."""
    org_id = await access.ensure_personal_org(db, user_id)
    deal = Deal(
        user_id=user_id,
        org_id=org_id,
        name=name,
        company_name=company_name,
        external_crm=external_crm,
        external_id=external_id,
        data_sources=data_sources or [],
    )
    db.add(deal)
    await db.flush()
    db.add(DealMember(deal_id=deal.id, user_id=user_id, role='owner', added_by=user_id))
    await db.commit()
    await db.refresh(deal)
    return deal


async def get_for_user(db: AsyncSession, *, deal_id: UUID, user_id: UUID) -> Optional[Deal]:
    """Return the deal if it exists AND `user_id` is a member of it (owner or
    collaborator), else None. Admin read access is separate: see
    `database.access.admin_can_read_deal`."""
    stmt = select(Deal).where(Deal.id == deal_id, Deal.id.in_(access.member_deal_ids(user_id)))
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def list_for_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> list[Deal]:
    """Return deals `user_id` is a member of, newest first."""
    stmt = (
        select(Deal)
        .where(Deal.id.in_(access.member_deal_ids(user_id)))
        .order_by(Deal.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def update(
    db: AsyncSession,
    *,
    deal: Deal,
    name: Optional[str] = None,
    company_name: Optional[str] = None,
    external_crm: Optional[str] = None,
    external_id: Optional[str] = None,
    data_sources: Optional[list[str]] = None,
) -> Deal:
    """Apply the provided partial updates to an already-loaded deal row."""
    if name is not None:
        deal.name = name
    if company_name is not None:
        deal.company_name = company_name
    if external_crm is not None:
        deal.external_crm = external_crm
    if external_id is not None:
        deal.external_id = external_id
    if data_sources is not None:
        deal.data_sources = data_sources
    await db.commit()
    await db.refresh(deal)
    return deal


async def set_memory(
    db: AsyncSession,
    *,
    deal: Deal,
    memory: dict[str, Any],
) -> Deal:
    """Overwrite a deal's `memory` snapshot and bump `memory_updated_at`."""
    deal.memory = memory
    deal.memory_updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(deal)
    return deal


async def get_last_contacted_map(
    db: AsyncSession, *, deals: list[Deal],
) -> dict[UUID, datetime]:
    """For each deal, the most recent real sign of engagement: either the
    deal row itself changing (metadata edit, memory refresh -- Deal.updated_at)
    or the most recent chat session about it being touched (a message
    sent/received -- ChatSession.updated_at).

    `Deal.updated_at` alone understates engagement: a deal discussed in
    chat every day but not re-synced in a week would otherwise look just
    as stale as one nobody has opened at all. One grouped query for every
    deal passed in, rather than a per-deal round trip (this backs both
    the single-deal and list endpoints).
    """
    if not deals:
        return {}
    deal_ids = [d.id for d in deals]
    stmt = (
        select(ChatSession.deal_id, func.max(ChatSession.updated_at))
        .where(ChatSession.deal_id.in_(deal_ids))
        .group_by(ChatSession.deal_id)
    )
    result = await db.execute(stmt)
    latest_session_activity = dict(result.all())
    last_contacted: dict[UUID, datetime] = {}
    for deal in deals:
        candidates = [deal.updated_at]
        session_activity = latest_session_activity.get(deal.id)
        if session_activity is not None:
            candidates.append(session_activity)
        last_contacted[deal.id] = max(candidates)
    return last_contacted


def _like_pattern(text_: str) -> str:
    escaped = text_.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


async def list_page(
    db: AsyncSession,
    *,
    user_id: UUID,
    query: str = '',
    view: str = 'all',
    sort: str = 'recent',
    limit: int = 30,
    offset: int = 0,
    stale_after_days: int = 7,
) -> dict[str, Any]:
    """One page of the Projects a person works, filtered and sorted in the database.

    `view`: all | mine (I own it) | following (I collaborate) | quiet (no activity for
    `stale_after_days`). `counts` always describes ALL the person's Projects (ignoring the
    search text), so the filter chips keep their numbers while typing. Each item is
    (deal, last_activity, my_role, owner_id, member_count).
    """
    from datetime import timedelta

    sessions = (
        select(ChatSession.deal_id, func.max(ChatSession.updated_at).label('last_chat'))
        .group_by(ChatSession.deal_id).subquery()
    )
    last_activity = func.greatest(Deal.updated_at, func.coalesce(sessions.c.last_chat, Deal.updated_at))
    mine = select(DealMember.deal_id, DealMember.role.label('my_role')).where(DealMember.user_id == user_id).subquery()
    owner = select(DealMember.deal_id, DealMember.user_id.label('owner_id')).where(DealMember.role == 'owner').subquery()
    members = select(DealMember.deal_id, func.count().label('n')).group_by(DealMember.deal_id).subquery()
    cutoff = datetime.now(timezone.utc) - timedelta(days=stale_after_days)
    quiet = last_activity <= cutoff

    base = (
        select(Deal, last_activity.label('last_activity'), mine.c.my_role, owner.c.owner_id,
               func.coalesce(members.c.n, 1).label('member_count'))
        .join(mine, mine.c.deal_id == Deal.id)
        .outerjoin(sessions, sessions.c.deal_id == Deal.id)
        .outerjoin(owner, owner.c.deal_id == Deal.id)
        .outerjoin(members, members.c.deal_id == Deal.id)
    )
    counts_row = (
        await db.execute(
            select(
                func.count().label('all'),
                func.count().filter(mine.c.my_role == 'owner').label('mine'),
                func.count().filter(mine.c.my_role == 'collaborator').label('following'),
                func.count().filter(quiet).label('quiet'),
            )
            .select_from(Deal).join(mine, mine.c.deal_id == Deal.id)
            .outerjoin(sessions, sessions.c.deal_id == Deal.id)
        )
    ).one()

    conditions = []
    if view == 'mine':
        conditions.append(mine.c.my_role == 'owner')
    elif view == 'following':
        conditions.append(mine.c.my_role == 'collaborator')
    elif view == 'quiet':
        conditions.append(quiet)
    needle = query.strip()
    if needle:
        pattern = _like_pattern(needle)
        conditions.append(or_(Deal.name.ilike(pattern, escape='\\'), Deal.company_name.ilike(pattern, escape='\\')))
    filtered = base.where(*conditions) if conditions else base
    total = (await db.execute(select(func.count()).select_from(filtered.with_only_columns(Deal.id).subquery()))).scalar_one()
    order = last_activity.asc() if sort == 'quiet' else Deal.updated_at.desc()
    rows = (await db.execute(filtered.order_by(order, Deal.id).limit(limit).offset(offset))).all()
    return {
        'total': int(total),
        'counts': {'all': int(counts_row.all), 'mine': int(counts_row.mine),
                   'following': int(counts_row.following), 'quiet': int(counts_row.quiet)},
        'items': [(r[0], r[1], r[2], r[3], int(r[4])) for r in rows],
    }


async def get_team_info(
    db: AsyncSession, *, deals: list[Deal], user_id: UUID,
) -> dict[UUID, tuple[Optional[str], Optional[UUID], int]]:
    """For each deal: (the caller's role, the current owner's id, member count).
    One grouped round trip for every deal passed in."""
    if not deals:
        return {}
    ids = [d.id for d in deals]
    rows = (
        await db.execute(
            select(DealMember.deal_id, DealMember.user_id, DealMember.role).where(
                DealMember.deal_id.in_(ids)
            )
        )
    ).all()
    info: dict[UUID, list] = {i: [None, None, 0] for i in ids}
    for deal_id, member_id, role in rows:
        entry = info[deal_id]
        entry[2] += 1
        if role == 'owner':
            entry[1] = member_id
        if member_id == user_id:
            entry[0] = role
    return {i: (v[0], v[1], v[2]) for i, v in info.items()}


async def list_all(db: AsyncSession) -> list[Deal]:
    """Every deal across every user -- for the background staleness scan
    only (services.deal_staleness). Every other query in this module is
    scoped by user_id; this one deliberately isn't, since the scan
    groups results by user itself right after calling it."""
    stmt = select(Deal)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def mark_stale_notified(db: AsyncSession, *, deal: Deal, notified_at: datetime) -> None:
    """Record that the user was just proactively notified this deal went
    quiet, so the same quiet period doesn't trigger a reminder every scan
    cycle. See services.deal_staleness."""
    deal.stale_notified_at = notified_at
    await db.commit()


async def mark_closed_notified(db: AsyncSession, *, deal: Deal, record_ids: list[str]) -> None:
    """Append external record ids (HubSpot deal id / Salesforce opportunity
    id) to the set already announced as closed for this deal, so the same
    closed record doesn't trigger a Slack DM on every scan cycle. See
    services.deal_closed_alert. Stored as a growing list rather than a
    single timestamp since a company can have several deals/opportunities
    closing at different times, each needing its own one-time announcement.
    """
    existing = set(deal.closed_notified_ids or [])
    deal.closed_notified_ids = sorted(existing | set(record_ids))
    await db.commit()


async def delete_for_user(db: AsyncSession, *, deal_id: UUID, user_id: UUID) -> bool:
    """Delete a deal by id if `user_id` is its owner. Returns True if deleted.
    Collaborators can work a deal but not delete it."""
    stmt = delete(Deal).where(Deal.id == deal_id, Deal.id.in_(access.owned_deal_ids(user_id)))
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount > 0
