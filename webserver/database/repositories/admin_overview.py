"""Read-only org-wide views for admins (docs/12-multiplayer-team-model-plan.md, phase 4).

Every function takes the org id the CALLER ADMINISTERS (the router resolves it
from the caller's own admin membership, never from the request) and filters
on it, so one org's admin can never see another org's Projects. Nothing here
writes, and nothing returns raw mail, Slack text or action payloads.
"""

from __future__ import annotations

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import and_
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import text

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ChatSession
from database.models import CrmAuditLog
from database.models import Deal
from database.models import DealHandoff
from database.models import DealMember
from database.models import OrgMember
from services.deal_staleness import STALE_THRESHOLD_DAYS


def _last_activity_subquery():
    sessions = (
        select(ChatSession.deal_id, func.max(ChatSession.updated_at).label('last_chat'))
        .group_by(ChatSession.deal_id)
        .subquery()
    )
    return sessions, func.greatest(Deal.updated_at, func.coalesce(sessions.c.last_chat, Deal.updated_at))


async def _people(db: AsyncSession, user_ids: list[UUID]) -> dict[UUID, tuple[Optional[str], Optional[str]]]:
    """user_id -> (email, org function)."""
    if not user_ids:
        return {}
    emails = {
        r.id: r.email
        for r in await db.execute(
            text('SELECT id, email FROM auth.users WHERE id = ANY(:ids)'), {'ids': user_ids}
        )
    }
    functions = {
        r.user_id: r.function
        for r in await db.execute(
            select(OrgMember.user_id, OrgMember.function).where(OrgMember.user_id.in_(user_ids))
        )
    }
    return {u: (emails.get(u), functions.get(u)) for u in user_ids}


async def list_projects(
    db: AsyncSession,
    *,
    org_id: UUID,
    owner_user_id: Optional[UUID] = None,
    quiet_only: bool = False,
    sort: str = 'quiet',
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[dict[str, Any]]]:
    """Every Project in the org: owner, team size, last activity, quiet flag,
    last handoff. `sort='quiet'` puts the longest-silent first."""
    sessions, last_activity = _last_activity_subquery()
    owner = (
        select(DealMember.deal_id, DealMember.user_id.label('owner_id'))
        .where(DealMember.role == 'owner')
        .subquery()
    )
    members = (
        select(DealMember.deal_id, func.count().label('n')).group_by(DealMember.deal_id).subquery()
    )
    handoffs = (
        select(DealHandoff.deal_id, func.max(DealHandoff.created_at).label('last_handoff'))
        .group_by(DealHandoff.deal_id)
        .subquery()
    )
    conditions = [Deal.org_id == org_id]
    if owner_user_id is not None:
        conditions.append(owner.c.owner_id == owner_user_id)
    if quiet_only:
        cutoff = datetime.now(timezone.utc) - timedelta(days=STALE_THRESHOLD_DAYS)
        conditions.append(last_activity <= cutoff)

    base = (
        select(
            Deal,
            owner.c.owner_id,
            func.coalesce(members.c.n, 0).label('member_count'),
            last_activity.label('last_activity'),
            handoffs.c.last_handoff,
        )
        .outerjoin(sessions, sessions.c.deal_id == Deal.id)
        .outerjoin(owner, owner.c.deal_id == Deal.id)
        .outerjoin(members, members.c.deal_id == Deal.id)
        .outerjoin(handoffs, handoffs.c.deal_id == Deal.id)
        .where(and_(*conditions))
    )
    total = (
        await db.execute(select(func.count()).select_from(base.with_only_columns(Deal.id).subquery()))
    ).scalar_one()
    order = last_activity.asc() if sort == 'quiet' else last_activity.desc()
    rows = (await db.execute(base.order_by(order, Deal.id).limit(limit).offset(offset))).all()

    people = await _people(db, [r.owner_id for r in rows if r.owner_id])
    cutoff = datetime.now(timezone.utc) - timedelta(days=STALE_THRESHOLD_DAYS)
    items = []
    for deal, owner_id, member_count, activity, last_handoff in rows:
        email, function = people.get(owner_id, (None, None))
        items.append({
            'id': deal.id,
            'name': deal.name,
            'company_name': deal.company_name,
            'external_crm': deal.external_crm,
            'owner_user_id': owner_id,
            'owner_email': email,
            'owner_function': function,
            'member_count': int(member_count),
            'last_activity_at': activity,
            'is_quiet': activity <= cutoff,
            'last_handoff_at': last_handoff,
            'created_at': deal.created_at,
        })
    return int(total), items


async def summary(db: AsyncSession, *, org_id: UUID) -> dict[str, Any]:
    """Headline numbers for the admin page, plus a per-owner breakdown.
    Counted in SQL, so it stays cheap however many Projects the team has."""
    sessions, last_activity = _last_activity_subquery()
    owner = (
        select(DealMember.deal_id, DealMember.user_id.label('owner_id'))
        .where(DealMember.role == 'owner')
        .subquery()
    )
    cutoff = datetime.now(timezone.utc) - timedelta(days=STALE_THRESHOLD_DAYS)
    quiet = last_activity <= cutoff
    rows = (
        await db.execute(
            select(
                owner.c.owner_id,
                func.count().label('projects'),
                func.count().filter(quiet).label('quiet'),
            )
            .select_from(Deal)
            .outerjoin(sessions, sessions.c.deal_id == Deal.id)
            .outerjoin(owner, owner.c.deal_id == Deal.id)
            .where(Deal.org_id == org_id)
            .group_by(owner.c.owner_id)
        )
    ).all()
    handed_recently = (
        await db.execute(
            select(func.count(func.distinct(DealHandoff.deal_id)))
            .join(Deal, Deal.id == DealHandoff.deal_id)
            .where(Deal.org_id == org_id, DealHandoff.created_at >= datetime.now(timezone.utc) - timedelta(days=30))
        )
    ).scalar_one()
    people = await _people(db, [r.owner_id for r in rows if r.owner_id])
    by_owner = [
        {
            'user_id': r.owner_id,
            'email': people.get(r.owner_id, (None, None))[0],
            'function': people.get(r.owner_id, (None, None))[1],
            'projects': int(r.projects),
            'quiet': int(r.quiet),
        }
        for r in rows
    ]
    return {
        'projects': sum(r['projects'] for r in by_owner),
        'quiet': sum(r['quiet'] for r in by_owner),
        'handed_off_last_30_days': int(handed_recently),
        'quiet_after_days': STALE_THRESHOLD_DAYS,
        'by_owner': sorted(by_owner, key=lambda r: (-r['quiet'], -r['projects'])),
    }


async def get_project(db: AsyncSession, *, org_id: UUID, deal_id: UUID) -> Optional[Deal]:
    """The Deal if it belongs to this org, else None (same answer either way)."""
    result = await db.execute(select(Deal).where(Deal.id == deal_id, Deal.org_id == org_id))
    return result.scalar_one_or_none()


async def list_audit(
    db: AsyncSession,
    *,
    org_id: UUID,
    actor_user_id: Optional[UUID] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[dict[str, Any]]]:
    """Org-wide log of actions the assistant proposed and what happened to them.
    Who, what kind, outcome, when, which Project. Deliberately no payload or
    summary: drafts can hold customer details, and an audit trail needs the
    fact of the action, not its content."""
    members = select(OrgMember.user_id).where(OrgMember.org_id == org_id)
    conditions = [CrmAuditLog.user_id.in_(members)]
    if actor_user_id is not None:
        conditions.append(CrmAuditLog.user_id == actor_user_id)
    if status is not None:
        conditions.append(CrmAuditLog.status == status)
    total = (
        await db.execute(select(func.count()).select_from(CrmAuditLog).where(and_(*conditions)))
    ).scalar_one()
    rows = (
        await db.execute(
            select(CrmAuditLog, Deal.name)
            .outerjoin(Deal, Deal.id == CrmAuditLog.deal_id)
            .where(and_(*conditions))
            .order_by(CrmAuditLog.created_at.desc(), CrmAuditLog.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    people = await _people(db, list({r.CrmAuditLog.user_id for r in rows}))
    items = [
        {
            'id': r.CrmAuditLog.id,
            'actor_user_id': r.CrmAuditLog.user_id,
            'actor_email': people.get(r.CrmAuditLog.user_id, (None, None))[0],
            'provider': r.CrmAuditLog.provider,
            'action': r.CrmAuditLog.action,
            'status': r.CrmAuditLog.status,
            'deal_id': r.CrmAuditLog.deal_id,
            'deal_name': r.name,
            'created_at': r.CrmAuditLog.created_at,
        }
        for r in rows
    ]
    return int(total), items
