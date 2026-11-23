"""Organizations, members and invites (docs/12-multiplayer-team-model-plan.md, phase 2).

Invite tokens are random and shown to the admin exactly once; only their
SHA-256 hash is stored, so a database read cannot be turned into a join link.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from database import access
from database.models import CrmAuditLog
from database.models import Deal
from database.models import DealMember
from database.models import Organization
from database.repositories.org_events import log_event
from database.models import OrgInvite
from database.models import OrgMember


INVITE_TTL_DAYS = 7


class InviteInvalidError(Exception):
    """Unknown, expired, revoked or already-used invite. Deliberately one
    error for all of them so a probe can't tell which."""


class InviteEmailMismatchError(Exception):
    """The invite was issued to a different email address."""


class EmailNotVerifiedError(Exception):
    """The invite is bound to an email address but the person has not verified theirs."""


class AlreadyInTeamError(Exception):
    """The user already belongs to a team with other people in it."""


class LastAdminError(Exception):
    """Refusing to leave an org without any admin."""


class MemberNotFoundError(Exception):
    pass


class CannotRemoveSelfError(Exception):
    """An admin cannot remove themselves (promote someone else first)."""


class ReassignTargetError(Exception):
    """The person who should receive the Projects is not in this org, or is the
    person being removed."""


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


async def get_org(db: AsyncSession, org_id: UUID) -> Optional[Organization]:
    return await db.get(Organization, org_id)


async def list_members(db: AsyncSession, org_id: UUID) -> list[tuple[OrgMember, Optional[str]]]:
    """Members with their email (read from auth.users), oldest first."""
    result = await db.execute(
        select(OrgMember).where(OrgMember.org_id == org_id).order_by(OrgMember.created_at)
    )
    members = list(result.scalars().all())
    if not members:
        return []
    rows = await db.execute(
        text('SELECT id, email FROM auth.users WHERE id = ANY(:ids)'),
        {'ids': [m.user_id for m in members]},
    )
    emails = {row.id: row.email for row in rows}
    return [(m, emails.get(m.user_id)) for m in members]


async def count_members(db: AsyncSession, org_id: UUID) -> int:
    result = await db.execute(
        select(func.count()).select_from(OrgMember).where(OrgMember.org_id == org_id)
    )
    return int(result.scalar_one())


async def count_admins(db: AsyncSession, org_id: UUID) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(OrgMember)
        .where(OrgMember.org_id == org_id, OrgMember.permission == 'admin')
    )
    return int(result.scalar_one())


async def create_invite(
    db: AsyncSession,
    *,
    org_id: UUID,
    created_by: UUID,
    permission: str,
    function: str,
    invited_email: Optional[str],
) -> tuple[OrgInvite, str]:
    """Create an invite and return it together with the raw token (shown once)."""
    raw = secrets.token_urlsafe(32)
    invite = OrgInvite(
        org_id=org_id,
        token_hash=hash_token(raw),
        invited_email=invited_email.strip().lower() if invited_email else None,
        permission=permission,
        function=function,
        created_by=created_by,
        expires_at=datetime.now(timezone.utc) + timedelta(days=INVITE_TTL_DAYS),
    )
    db.add(invite)
    log_event(db, org_id=org_id, kind='invite_created', actor_id=created_by,
              detail={'function': function, 'permission': permission,
                      'for_a_specific_email': bool(invited_email)})
    await db.commit()
    await db.refresh(invite)
    return invite, raw


async def list_pending_invites(db: AsyncSession, org_id: UUID) -> list[OrgInvite]:
    result = await db.execute(
        select(OrgInvite)
        .where(
            OrgInvite.org_id == org_id,
            OrgInvite.accepted_at.is_(None),
            OrgInvite.expires_at > datetime.now(timezone.utc),
        )
        .order_by(OrgInvite.created_at.desc())
    )
    return list(result.scalars().all())


async def revoke_invite(
    db: AsyncSession, *, org_id: UUID, invite_id: UUID, actor_id: Optional[UUID] = None
) -> bool:
    """Delete a still-pending invite of this org. Returns True if one was removed."""
    result = await db.execute(
        delete(OrgInvite).where(
            OrgInvite.id == invite_id,
            OrgInvite.org_id == org_id,
            OrgInvite.accepted_at.is_(None),
        )
    )
    if result.rowcount > 0:
        log_event(db, org_id=org_id, kind='invite_revoked', actor_id=actor_id)
    await db.commit()
    return result.rowcount > 0


async def accept_invite(
    db: AsyncSession, *, raw_token: str, user_id: UUID, user_email: Optional[str],
    email_verified: bool = False,
) -> OrgMember:
    """Join the org an invite points at.

    A user who is alone in their personal org moves to the new org and takes
    their deals and audit rows with them (their personal org is deleted). A
    user who already shares an org with other people must be removed from it
    first -- that flow is not built yet, so it is refused rather than guessed.
    """
    result = await db.execute(
        select(OrgInvite).where(OrgInvite.token_hash == hash_token(raw_token)).with_for_update()
    )
    invite = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if invite is None or invite.accepted_at is not None or invite.expires_at <= now:
        await db.rollback()
        raise InviteInvalidError()
    if invite.invited_email and (user_email or '').strip().lower() != invite.invited_email:
        await db.rollback()
        raise InviteEmailMismatchError()
    if invite.invited_email and not email_verified:
        # An invite meant for one address must not be claimable by someone who merely
        # signed up TYPING that address; the address has to be confirmed first.
        await db.rollback()
        raise EmailNotVerifiedError()

    brought = 0
    current = await access.get_membership(db, user_id)
    if current is not None:
        if current.org_id == invite.org_id:
            await db.rollback()
            raise AlreadyInTeamError()
        if await count_members(db, current.org_id) > 1:
            await db.rollback()
            raise AlreadyInTeamError()
        old_org_id = current.org_id
        moved = await db.execute(update(Deal).where(Deal.org_id == old_org_id).values(org_id=invite.org_id))
        brought = int(moved.rowcount or 0)
        await db.execute(
            update(CrmAuditLog).where(CrmAuditLog.org_id == old_org_id).values(org_id=invite.org_id)
        )
        await db.execute(delete(OrgMember).where(OrgMember.id == current.id))
        await db.flush()
        await db.execute(delete(Organization).where(Organization.id == old_org_id))
        await db.flush()

    member = OrgMember(
        org_id=invite.org_id,
        user_id=user_id,
        permission=invite.permission,
        function=invite.function,
    )
    db.add(member)
    log_event(db, org_id=invite.org_id, kind='member_joined', actor_id=user_id, subject_id=user_id,
              detail={'function': invite.function, 'permission': invite.permission,
                      'projects_brought': brought})
    invite.accepted_at = now
    await db.commit()
    await db.refresh(member)
    return member


async def update_member(
    db: AsyncSession,
    *,
    org_id: UUID,
    user_id: UUID,
    permission: Optional[str] = None,
    function: Optional[str] = None,
    actor_id: Optional[UUID] = None,
) -> OrgMember:
    """Change a member's permission and/or function. Never leaves zero admins."""
    result = await db.execute(
        select(OrgMember)
        .where(OrgMember.org_id == org_id, OrgMember.user_id == user_id)
        .with_for_update()
    )
    member = result.scalar_one_or_none()
    if member is None:
        await db.rollback()
        raise MemberNotFoundError()
    if permission == 'member' and member.permission == 'admin':
        if await count_admins(db, org_id) <= 1:
            await db.rollback()
            raise LastAdminError()
    changes: dict[str, Any] = {}
    if permission is not None and permission != member.permission:
        changes['permission'] = {'from': member.permission, 'to': permission}
        member.permission = permission
    if function is not None and function != member.function:
        changes['function'] = {'from': member.function, 'to': function}
        member.function = function
    if changes:
        log_event(db, org_id=org_id, kind='member_updated', actor_id=actor_id, subject_id=user_id, detail=changes)
    await db.commit()
    await db.refresh(member)
    return member


async def remove_member(
    db: AsyncSession, *, org_id: UUID, admin_id: UUID, user_id: UUID, reassign_to: Optional[UUID] = None
) -> dict:
    """An admin removes someone from the team.

    Everything happens in one transaction. Projects the person OWNS go to
    `reassign_to` (default: the admin doing this) with a handoff record; their
    collaborator seats on other Projects are removed; their shared chats stay
    with the Projects. Their own mail/Slack/CRM connections, general chats and
    backlog are theirs and are untouched. On their next visit they get a fresh
    personal workspace. Refuses to remove yourself or the last admin.
    """
    from database.repositories import deal_team

    if user_id == admin_id:
        raise CannotRemoveSelfError()
    target = reassign_to or admin_id
    if target == user_id:
        raise ReassignTargetError()
    result = await db.execute(
        select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id).with_for_update()
    )
    member = result.scalar_one_or_none()
    if member is None:
        await db.rollback()
        raise MemberNotFoundError()
    if member.permission == 'admin' and await count_admins(db, org_id) <= 1:
        await db.rollback()
        raise LastAdminError()
    receiver = await db.execute(
        select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == target)
    )
    if receiver.scalar_one_or_none() is None:
        await db.rollback()
        raise ReassignTargetError()

    owned = (
        await db.execute(
            select(Deal)
            .join(DealMember, DealMember.deal_id == Deal.id)
            .where(Deal.org_id == org_id, DealMember.user_id == user_id, DealMember.role == 'owner')
            .with_for_update(of=Deal)
        )
    ).scalars().all()
    for deal in owned:
        await deal_team._make_owner(
            db, deal=deal, new_owner_id=target, previous_owner_id=user_id,
            acted_by=admin_id, note='Reassigned because the previous owner left the team.',
            keep_previous=False,
        )
    left = await db.execute(
        DealMember.__table__.delete().where(
            DealMember.user_id == user_id,
            DealMember.deal_id.in_(select(Deal.id).where(Deal.org_id == org_id)),
        )
    )
    await db.execute(delete(OrgMember).where(OrgMember.id == member.id))
    log_event(db, org_id=org_id, kind='member_removed', actor_id=admin_id, subject_id=user_id,
              detail={'reassigned_projects': len(owned), 'reassigned_to': str(target),
                      'left_projects': max(int(left.rowcount or 0), 0)})
    await db.commit()
    return {
        'removed_user_id': user_id,
        'reassigned_projects': len(owned),
        'reassigned_to': target,
        'left_projects': max(int(left.rowcount or 0), 0),
    }


async def rename_org(
    db: AsyncSession, *, org_id: UUID, name: str, actor_id: Optional[UUID] = None
) -> Organization:
    org = await db.get(Organization, org_id)
    old = org.name
    org.name = name.strip()
    if old != org.name:
        log_event(db, org_id=org_id, kind='team_renamed', actor_id=actor_id, detail={'from': old, 'to': org.name})
    await db.commit()
    await db.refresh(org)
    return org
