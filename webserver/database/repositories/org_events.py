"""The team change log: who joined, left, changed role, reassigned a project, renamed
the team or handled an invite. Written in the SAME transaction as the change itself,
so a change and its log entry can never get out of step. Admins read it.
"""

from __future__ import annotations

from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import OrgEvent

KINDS = (
    'member_joined', 'member_removed', 'member_updated', 'team_renamed',
    'invite_created', 'invite_revoked', 'project_reassigned',
)


def log_event(
    db: AsyncSession, *, org_id: UUID, kind: str, actor_id: Optional[UUID] = None,
    subject_id: Optional[UUID] = None, detail: Optional[dict[str, Any]] = None,
) -> None:
    """Add a log entry to the caller's open transaction (the caller commits)."""
    assert kind in KINDS, kind
    db.add(OrgEvent(org_id=org_id, kind=kind, actor_user_id=actor_id,
                    subject_user_id=subject_id, detail=detail or {}))


async def list_events(
    db: AsyncSession, *, org_id: UUID, limit: int = 50, offset: int = 0
) -> tuple[int, list[dict[str, Any]]]:
    total = (
        await db.execute(select(func.count()).select_from(OrgEvent).where(OrgEvent.org_id == org_id))
    ).scalar_one()
    rows = (
        await db.execute(
            select(OrgEvent).where(OrgEvent.org_id == org_id)
            .order_by(OrgEvent.created_at.desc(), OrgEvent.id).limit(limit).offset(offset)
        )
    ).scalars().all()
    ids = list({u for r in rows for u in (r.actor_user_id, r.subject_user_id) if u})
    emails: dict[UUID, str] = {}
    if ids:
        emails = {
            r.id: r.email
            for r in await db.execute(text('SELECT id, email FROM auth.users WHERE id = ANY(:ids)'), {'ids': ids})
        }
    return int(total), [
        {
            'id': r.id, 'kind': r.kind, 'created_at': r.created_at, 'detail': r.detail or {},
            'actor_user_id': r.actor_user_id, 'actor_email': emails.get(r.actor_user_id),
            'subject_user_id': r.subject_user_id, 'subject_email': emails.get(r.subject_user_id),
        }
        for r in rows
    ]
