"""Who works a deal, and handing a deal from one person to another
(docs/12-multiplayer-team-model-plan.md, phase 3).

Every function re-checks the actor's role itself instead of trusting the
router, because this module is the access boundary for deal membership.
"""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from database import access
from database.models import Deal
from database.models import DealHandoff
from database.models import DealMember
from database.models import OrgMember
from services import deal_memory as deal_memory_service


class NotFoundError(Exception):
    """No such deal for this actor (also used when the actor is not a member)."""


class NotOwnerError(Exception):
    """The actor works the deal but is not its owner."""


class NotInOrgError(Exception):
    """The target person is not in the deal's organization."""


class InvalidTargetError(Exception):
    """Handing off to yourself, adding the owner as a collaborator, etc."""


async def _load_member_deal(db: AsyncSession, *, deal_id: UUID, actor_id: UUID) -> tuple[Deal, str]:
    """Lock the deal row and return it with the actor's role, or NotFoundError."""
    result = await db.execute(
        select(Deal)
        .where(Deal.id == deal_id, Deal.id.in_(access.member_deal_ids(actor_id)))
        .with_for_update()
    )
    deal = result.scalar_one_or_none()
    if deal is None:
        await db.rollback()
        raise NotFoundError()
    role = await access.deal_role(db, deal_id=deal_id, user_id=actor_id)
    assert role is not None
    return deal, role


async def _require_owner_deal(db: AsyncSession, *, deal_id: UUID, actor_id: UUID) -> Deal:
    deal, role = await _load_member_deal(db, deal_id=deal_id, actor_id=actor_id)
    if role != 'owner':
        await db.rollback()
        raise NotOwnerError()
    return deal


async def _target_in_deal_org(db: AsyncSession, *, deal: Deal, user_id: UUID) -> OrgMember:
    if deal.org_id is None:
        await db.rollback()
        raise NotInOrgError()
    result = await db.execute(
        select(OrgMember).where(OrgMember.org_id == deal.org_id, OrgMember.user_id == user_id)
    )
    member = result.scalar_one_or_none()
    if member is None:
        await db.rollback()
        raise NotInOrgError()
    return member


def _scrub_memory(deal: Deal) -> None:
    """Once a second person can read the deal, strip raw mail/Slack content
    from memory built while it was private to one person."""
    scrubbed = deal_memory_service.scrub_private_sources(deal.memory)
    if scrubbed != deal.memory:
        deal.memory = scrubbed


def _rearm_alerts(deal: Deal) -> None:
    """Background alerts (gone quiet, already closed in the CRM) are de-duplicated per
    deal. A new owner must hear about a state the previous owner was already told
    about, so ownership changes re-arm both."""
    deal.stale_notified_at = None
    deal.closed_notified_ids = []


async def list_members(
    db: AsyncSession, *, deal_id: UUID, actor_id: UUID
) -> list[tuple[DealMember, Optional[str], Optional[str]]]:
    """Members with email and org function. Only a member of the deal may ask."""
    if await access.deal_role(db, deal_id=deal_id, user_id=actor_id) is None:
        raise NotFoundError()
    return await list_members_unchecked(db, deal_id=deal_id)


async def list_members_unchecked(
    db: AsyncSession, *, deal_id: UUID
) -> list[tuple[DealMember, Optional[str], Optional[str]]]:
    """Same listing with NO access check. Only for callers that already proved
    the right to see this deal another way (the admin overview checks the
    deal belongs to the caller's admin org first)."""
    result = await db.execute(
        select(DealMember).where(DealMember.deal_id == deal_id).order_by(DealMember.created_at)
    )
    members = list(result.scalars().all())
    ids = [m.user_id for m in members]
    emails = {
        r.id: r.email
        for r in await db.execute(
            text('SELECT id, email FROM auth.users WHERE id = ANY(:ids)'), {'ids': ids}
        )
    }
    functions = {
        r.user_id: r.function
        for r in (
            await db.execute(select(OrgMember.user_id, OrgMember.function).where(OrgMember.user_id.in_(ids)))
        )
    }
    return [(m, emails.get(m.user_id), functions.get(m.user_id)) for m in members]


async def add_collaborator(
    db: AsyncSession, *, deal_id: UUID, actor_id: UUID, user_id: UUID
) -> DealMember:
    deal = await _require_owner_deal(db, deal_id=deal_id, actor_id=actor_id)
    await _target_in_deal_org(db, deal=deal, user_id=user_id)
    existing = await access.deal_role(db, deal_id=deal_id, user_id=user_id)
    if existing is not None:
        await db.rollback()
        raise InvalidTargetError()  # already on the deal (owner or collaborator)
    member = DealMember(deal_id=deal_id, user_id=user_id, role='collaborator', added_by=actor_id)
    db.add(member)
    _scrub_memory(deal)
    await db.commit()
    await db.refresh(member)
    return member


async def remove_member(
    db: AsyncSession, *, deal_id: UUID, actor_id: UUID, user_id: UUID
) -> bool:
    """The owner can remove any collaborator; a collaborator can remove only
    themselves. The owner cannot be removed (hand the deal off first)."""
    deal, role = await _load_member_deal(db, deal_id=deal_id, actor_id=actor_id)
    if role != 'owner' and user_id != actor_id:
        await db.rollback()
        raise NotOwnerError()
    target_role = await access.deal_role(db, deal_id=deal_id, user_id=user_id)
    if target_role is None:
        await db.rollback()
        return False
    if target_role == 'owner':
        await db.rollback()
        raise InvalidTargetError()
    result = await db.execute(
        select(DealMember).where(DealMember.deal_id == deal_id, DealMember.user_id == user_id)
    )
    row = result.scalar_one()
    await db.delete(row)
    await db.commit()
    return True


def _build_packet(
    *, deal: Deal, from_function: Optional[str], to_function: Optional[str], note: Optional[str]
) -> dict[str, Any]:
    """A structured handoff record. It carries facts about the deal and who
    passes it to whom, never raw mail or Slack content."""
    memory = deal.memory or {}
    return {
        'deal': {
            'name': deal.name,
            'company_name': deal.company_name,
            'external_crm': deal.external_crm,
        },
        'from_function': from_function,
        'to_function': to_function,
        'note': note,
        'memory_sources': sorted(memory.keys()),
        'memory_updated_at': deal.memory_updated_at.isoformat() if deal.memory_updated_at else None,
        'handed_off_at': datetime.now(timezone.utc).isoformat(),
    }


async def handoff(
    db: AsyncSession,
    *,
    deal_id: UUID,
    actor_id: UUID,
    to_user_id: UUID,
    note: Optional[str] = None,
) -> DealHandoff:
    """Owner hands the deal to someone else in the org. The new person becomes
    owner; the previous owner stays on as a collaborator; the handoff is recorded."""
    deal = await _require_owner_deal(db, deal_id=deal_id, actor_id=actor_id)
    if to_user_id == actor_id:
        await db.rollback()
        raise InvalidTargetError()
    target = await _target_in_deal_org(db, deal=deal, user_id=to_user_id)
    actor_org = await access.get_membership(db, actor_id)

    # Demote first so the one-owner-per-deal unique index is never violated.
    await db.execute(
        update(DealMember)
        .where(DealMember.deal_id == deal_id, DealMember.user_id == actor_id)
        .values(role='collaborator')
    )
    await db.flush()
    existing = await access.deal_role(db, deal_id=deal_id, user_id=to_user_id)
    if existing is None:
        db.add(DealMember(deal_id=deal_id, user_id=to_user_id, role='owner', added_by=actor_id))
    else:
        await db.execute(
            update(DealMember)
            .where(DealMember.deal_id == deal_id, DealMember.user_id == to_user_id)
            .values(role='owner')
        )
    _scrub_memory(deal)
    _rearm_alerts(deal)
    record = DealHandoff(
        deal_id=deal_id,
        from_user_id=actor_id,
        to_user_id=to_user_id,
        note=note.strip() if note and note.strip() else None,
        packet=_build_packet(
            deal=deal,
            from_function=actor_org.function if actor_org else None,
            to_function=target.function,
            note=note.strip() if note and note.strip() else None,
        ),
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


async def list_handoffs(db: AsyncSession, *, deal_id: UUID, actor_id: UUID) -> list[DealHandoff]:
    if await access.deal_role(db, deal_id=deal_id, user_id=actor_id) is None:
        raise NotFoundError()
    return await list_handoffs_unchecked(db, deal_id=deal_id)


async def list_handoffs_unchecked(db: AsyncSession, *, deal_id: UUID) -> list[DealHandoff]:
    """Handoff history with NO access check (see `list_members_unchecked`)."""
    result = await db.execute(
        select(DealHandoff).where(DealHandoff.deal_id == deal_id).order_by(DealHandoff.created_at.desc())
    )
    return list(result.scalars().all())


async def owner_map(db: AsyncSession, deal_ids: list[UUID]) -> dict[UUID, UUID]:
    """Current owner of each deal, for background jobs that notify the owner."""
    if not deal_ids:
        return {}
    result = await db.execute(
        select(DealMember.deal_id, DealMember.user_id).where(
            DealMember.deal_id.in_(deal_ids), DealMember.role == 'owner'
        )
    )
    return {deal_id: user_id for deal_id, user_id in result.all()}


async def _make_owner(
    db: AsyncSession, *, deal: Deal, new_owner_id: UUID, previous_owner_id: Optional[UUID],
    acted_by: UUID, note: Optional[str], keep_previous: bool = True,
) -> DealHandoff:
    """Move ownership of a deal inside the caller's open transaction (no commit).
    The previous owner stays on as a collaborator unless `keep_previous` is False.
    A handoff record is written either way, tagged with who actually did it."""
    if previous_owner_id is not None:
        await db.execute(
            update(DealMember)
            .where(DealMember.deal_id == deal.id, DealMember.user_id == previous_owner_id)
            .values(role='collaborator')
        )
        await db.flush()
    existing = await access.deal_role(db, deal_id=deal.id, user_id=new_owner_id)
    if existing is None:
        db.add(DealMember(deal_id=deal.id, user_id=new_owner_id, role='owner', added_by=acted_by))
    else:
        await db.execute(
            update(DealMember)
            .where(DealMember.deal_id == deal.id, DealMember.user_id == new_owner_id)
            .values(role='owner')
        )
    await db.flush()
    if previous_owner_id is not None and not keep_previous:
        await db.execute(
            DealMember.__table__.delete().where(
                DealMember.deal_id == deal.id, DealMember.user_id == previous_owner_id
            )
        )
    _scrub_memory(deal)
    _rearm_alerts(deal)
    clean_note = note.strip() if note and note.strip() else None
    wanted = [u for u in (new_owner_id, previous_owner_id) if u is not None]
    functions = {
        r.user_id: r.function
        for r in await db.execute(
            select(OrgMember.user_id, OrgMember.function).where(OrgMember.user_id.in_(wanted))
        )
    }
    record = DealHandoff(
        deal_id=deal.id,
        from_user_id=previous_owner_id or acted_by,
        to_user_id=new_owner_id,
        note=clean_note,
        packet={
            **_build_packet(
                deal=deal,
                from_function=functions.get(previous_owner_id) if previous_owner_id else None,
                to_function=functions.get(new_owner_id),
                note=clean_note,
            ),
            'performed_by': str(acted_by),
            'by_admin': acted_by != previous_owner_id,
        },
    )
    db.add(record)
    return record


async def admin_reassign(
    db: AsyncSession, *, deal_id: UUID, admin_id: UUID, to_user_id: UUID, note: Optional[str] = None
) -> DealHandoff:
    """An org admin moves ANY Project in their org to someone else in the org
    (a rep left, is overloaded, or a deal needs a different owner). The previous
    owner stays on as a collaborator; the handoff history records the admin."""
    membership = await access.get_membership(db, admin_id)
    if membership is None or membership.permission != 'admin':
        raise NotOwnerError()
    result = await db.execute(
        select(Deal).where(Deal.id == deal_id, Deal.org_id == membership.org_id).with_for_update()
    )
    deal = result.scalar_one_or_none()
    if deal is None:
        await db.rollback()
        raise NotFoundError()
    await _target_in_deal_org(db, deal=deal, user_id=to_user_id)
    owner_map_ = await owner_map(db, [deal.id])
    current_owner = owner_map_.get(deal.id)
    if current_owner == to_user_id:
        await db.rollback()
        raise InvalidTargetError()
    record = await _make_owner(
        db, deal=deal, new_owner_id=to_user_id, previous_owner_id=current_owner,
        acted_by=admin_id, note=note,
    )
    from database.repositories.org_events import log_event

    log_event(db, org_id=membership.org_id, kind='project_reassigned', actor_id=admin_id,
              subject_id=to_user_id,
              detail={'project': deal.name, 'deal_id': str(deal.id),
                      'from': str(current_owner) if current_owner else None})
    await db.commit()
    await db.refresh(record)
    return record
