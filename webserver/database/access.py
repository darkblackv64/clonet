"""Who may touch what: the single place access to shared deals is decided.

The backend connects to Postgres as `postgres`, which bypasses row-level
security, so these functions -- not the RLS policies -- are the real
access boundary. Every repository that reads or writes a deal goes
through them; none writes its own ownership filter.

Rules (docs/12-multiplayer-team-model-plan.md, section 4):
  * A deal MEMBER (owner or collaborator) can read and work the deal.
  * Only the OWNER can delete it, hand it off, or manage its members.
  * An org ADMIN can read every deal in their org, read-only. That is
    exposed through `admin_can_read_deal` / `org_deal_ids_for_admin` and is
    deliberately NOT part of `member_deal_ids`, so no existing endpoint
    gains admin visibility by accident.
  * Everyone else gets "not found" -- existence is never leaked.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from database.models import Deal
from database.models import DealMember
from database.models import Organization
from database.models import OrgMember


PERSONAL_ORG_NAME = 'Personal workspace'


async def get_membership(db: AsyncSession, user_id: UUID) -> Optional[OrgMember]:
    """The user's org membership (one per user in v1), or None."""
    result = await db.execute(select(OrgMember).where(OrgMember.user_id == user_id))
    return result.scalar_one_or_none()


async def ensure_personal_org(db: AsyncSession, user_id: UUID) -> UUID:
    """Return the user's org id, creating a personal org (they are admin) if
    they have none. Flushes but does not commit: the caller's transaction
    decides. Safe under a race: the unique(user_id) constraint makes the
    loser re-read the winner's row."""
    existing = await get_membership(db, user_id)
    if existing is not None:
        return existing.org_id
    try:
        async with db.begin_nested():
            org = Organization(name=PERSONAL_ORG_NAME, created_by=user_id)
            db.add(org)
            await db.flush()
            db.add(OrgMember(org_id=org.id, user_id=user_id, permission='admin'))
            await db.flush()
            return org.id
    except IntegrityError:
        winner = await get_membership(db, user_id)
        if winner is None:  # pragma: no cover - would mean a different integrity error
            raise
        return winner.org_id


async def deal_role(db: AsyncSession, *, deal_id: UUID, user_id: UUID) -> Optional[str]:
    """'owner', 'collaborator', or None if the user is not a member."""
    result = await db.execute(
        select(DealMember.role).where(
            DealMember.deal_id == deal_id, DealMember.user_id == user_id
        )
    )
    return result.scalar_one_or_none()


def member_deal_ids(user_id: UUID) -> Select:
    """Subquery of the deal ids `user_id` is a member of (owner or collaborator)."""
    return select(DealMember.deal_id).where(DealMember.user_id == user_id)


def owned_deal_ids(user_id: UUID) -> Select:
    """Subquery of the deal ids `user_id` owns."""
    return select(DealMember.deal_id).where(
        DealMember.user_id == user_id, DealMember.role == 'owner'
    )


async def is_org_admin(db: AsyncSession, *, org_id: UUID, user_id: UUID) -> bool:
    result = await db.execute(
        select(OrgMember.id).where(
            OrgMember.org_id == org_id,
            OrgMember.user_id == user_id,
            OrgMember.permission == 'admin',
        )
    )
    return result.scalar_one_or_none() is not None


async def admin_can_read_deal(db: AsyncSession, *, deal: Deal, user_id: UUID) -> bool:
    """True if `user_id` is an admin of the org the deal belongs to."""
    if deal.org_id is None:
        return False
    return await is_org_admin(db, org_id=deal.org_id, user_id=user_id)


def org_deal_ids_for_admin(user_id: UUID) -> Select:
    """Subquery of every deal id in orgs where `user_id` is an admin."""
    admin_orgs = select(OrgMember.org_id).where(
        OrgMember.user_id == user_id, OrgMember.permission == 'admin'
    )
    return select(Deal.id).where(Deal.org_id.in_(admin_orgs))
