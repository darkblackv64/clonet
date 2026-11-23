"""Shared project context: summaries a person chose to share from their own mail
or Slack (docs/12). Only members of a Project can read them; only the author (or
the Project's owner) can remove one.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from database import access
from database.models import CONTEXT_KINDS
from database.models import CONTEXT_SOURCES
from database.models import DealContextItem
from database.repositories.deal_team import NotFoundError

MAX_SUMMARY = 800
MAX_COUNTERPART = 200
MAX_ITEMS_PER_SHARE = 40

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_PHONE = re.compile(r'(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)')


def scrub(text_: object, limit: int) -> str:
    """Remove email addresses and phone numbers (a summary should not carry contact
    details) and cap the length."""
    s = '' if text_ is None else str(text_)
    s = _EMAIL.sub('[email removed]', s)
    s = _PHONE.sub('[number removed]', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:limit]


def clean_item(raw: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Validate and normalize one item; None if it is not usable."""
    source = str(raw.get('source') or 'gmail')
    kind = str(raw.get('kind') or 'email')
    summary = scrub(raw.get('summary'), MAX_SUMMARY)
    occurred = raw.get('occurred_at')
    if isinstance(occurred, str):
        try:
            occurred = datetime.fromisoformat(occurred.replace('Z', '+00:00'))
        except ValueError:
            occurred = None
    if source not in CONTEXT_SOURCES or kind not in CONTEXT_KINDS or not summary or not isinstance(occurred, datetime):
        return None
    if occurred.tzinfo is None:
        from datetime import timezone
        occurred = occurred.replace(tzinfo=timezone.utc)
    ref = raw.get('source_ref')
    return {
        'source': source, 'kind': kind, 'summary': summary, 'occurred_at': occurred,
        'counterpart': scrub(raw.get('counterpart'), MAX_COUNTERPART) or None,
        'source_ref': str(ref)[:64] if ref else None,
    }


async def add_items(
    db: AsyncSession, *, deal_id: UUID, author_id: UUID, items: list[dict[str, Any]]
) -> int:
    """Share items on a Project the author belongs to. Duplicates (same message
    shared twice) are skipped. Returns how many were added."""
    if await access.deal_role(db, deal_id=deal_id, user_id=author_id) is None:
        raise NotFoundError()
    cleaned = [c for c in (clean_item(i) for i in items[:MAX_ITEMS_PER_SHARE]) if c]
    added = 0
    for c in cleaned:
        stmt = (
            pg_insert(DealContextItem)
            .values(deal_id=deal_id, author_user_id=author_id, **c)
            .on_conflict_do_nothing()
            .returning(DealContextItem.id)
        )
        if (await db.execute(stmt)).first() is not None:
            added += 1
    await db.commit()
    return added


async def shared_refs(db: AsyncSession, *, deal_id: UUID, author_id: UUID, source: str) -> set[str]:
    """Message references this person already shared on this Project."""
    rows = await db.execute(
        select(DealContextItem.source_ref).where(
            DealContextItem.deal_id == deal_id,
            DealContextItem.author_user_id == author_id,
            DealContextItem.source == source,
            DealContextItem.source_ref.is_not(None),
        )
    )
    return {r[0] for r in rows}


async def list_items(
    db: AsyncSession, *, deal_id: UUID, actor_id: UUID, limit: int = 100
) -> list[tuple[DealContextItem, Optional[str]]]:
    """Newest first, each with the author's display name. Members only."""
    if await access.deal_role(db, deal_id=deal_id, user_id=actor_id) is None:
        raise NotFoundError()
    return await items_with_authors(db, deal_id=deal_id, limit=limit)


async def items_with_authors(
    db: AsyncSession, *, deal_id: UUID, limit: int = 100
) -> list[tuple[DealContextItem, Optional[str]]]:
    """Same list with NO access check (callers have already verified access)."""
    result = await db.execute(
        select(DealContextItem)
        .where(DealContextItem.deal_id == deal_id)
        .order_by(DealContextItem.occurred_at.desc())
        .limit(limit)
    )
    items = list(result.scalars().all())
    ids = [i.author_user_id for i in items if i.author_user_id]
    names: dict[UUID, str] = {}
    if ids:
        from services import team_context
        names = await team_context.names_for(db, set(ids))
    return [(i, names.get(i.author_user_id) if i.author_user_id else None) for i in items]


async def delete_item(db: AsyncSession, *, deal_id: UUID, item_id: UUID, actor_id: UUID) -> bool:
    """The author can withdraw what they shared; so can the Project's owner (it is
    their Project's record). Anyone else on the Project cannot."""
    role = await access.deal_role(db, deal_id=deal_id, user_id=actor_id)
    if role is None:
        raise NotFoundError()
    stmt = delete(DealContextItem).where(DealContextItem.id == item_id, DealContextItem.deal_id == deal_id)
    if role != 'owner':
        stmt = stmt.where(DealContextItem.author_user_id == actor_id)
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount > 0
