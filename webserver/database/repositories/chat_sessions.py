from typing import Optional
from uuid import UUID

from sqlalchemy import and_
from sqlalchemy import or_
from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import access
from database.models import ChatSession


async def create(
    db: AsyncSession,
    *,
    user_id: UUID,
    type: str,
    deal_id: Optional[UUID] = None,
    title: Optional[str] = None,
) -> ChatSession:
    """Insert a new chat session. Enforces the deal/general invariant."""
    if type == 'deal' and deal_id is None:
        raise ValueError('deal_id is required when type=deal')
    if type == 'general' and deal_id is not None:
        raise ValueError('deal_id must be null when type=general')
    session_row = ChatSession(
        user_id=user_id,
        deal_id=deal_id,
        type=type,
        title=title,
    )
    db.add(session_row)
    await db.commit()
    await db.refresh(session_row)
    return session_row


def _visible_to(user_id: UUID):
    """A general chat is private to its creator. A deal chat is shared with
    every current member of that deal (so someone removed from the deal
    loses the chat too, even if they started it)."""
    return or_(
        and_(ChatSession.type == 'general', ChatSession.user_id == user_id),
        and_(ChatSession.type == 'deal', ChatSession.deal_id.in_(access.member_deal_ids(user_id))),
    )


async def get_for_user(
    db: AsyncSession,
    *,
    session_id: UUID,
    user_id: UUID,
) -> Optional[ChatSession]:
    """Return the session if it exists AND is visible to `user_id` (their own
    general chat, or a chat of a deal they are a member of), else None."""
    stmt = select(ChatSession).where(ChatSession.id == session_id, _visible_to(user_id))
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def list_for_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    deal_id: Optional[UUID] = None,
    type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[ChatSession]:
    """Return sessions visible to `user_id`, newest first.

    Optional filters: `deal_id` (only sessions of that deal) and `type`.
    """
    conditions = [_visible_to(user_id)]
    if deal_id is not None:
        conditions.append(ChatSession.deal_id == deal_id)
    if type is not None:
        conditions.append(ChatSession.type == type)
    stmt = (
        select(ChatSession)
        .where(and_(*conditions))
        .order_by(ChatSession.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def touch(db: AsyncSession, *, session_row: ChatSession) -> None:
    """Bump `updated_at` to now by flushing a no-op update."""
    session_row.title = session_row.title
    await db.commit()


async def update_title(db: AsyncSession, *, session_row: ChatSession, title: str) -> ChatSession:
    session_row.title = title
    await db.commit()
    await db.refresh(session_row)
    return session_row


async def set_summary(
    db: AsyncSession,
    *,
    session_row: ChatSession,
    summary: str,
    summary_through_count: int,
) -> ChatSession:
    """Persist a (re)generated rolling summary and its high-water mark."""
    session_row.summary = summary
    session_row.summary_through_count = summary_through_count
    await db.commit()
    await db.refresh(session_row)
    return session_row


async def delete_for_user(
    db: AsyncSession,
    *,
    session_id: UUID,
    user_id: UUID,
) -> bool:
    """Delete a session. A general chat: only its creator. A deal chat: its
    creator or the deal's owner. Returns True if deleted."""
    stmt = delete(ChatSession).where(
        ChatSession.id == session_id,
        or_(
            and_(ChatSession.type == 'general', ChatSession.user_id == user_id),
            and_(
                ChatSession.type == 'deal',
                or_(
                    ChatSession.user_id == user_id,
                    ChatSession.deal_id.in_(access.owned_deal_ids(user_id)),
                ),
                ChatSession.deal_id.in_(access.member_deal_ids(user_id)),
            ),
        ),
    )
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount > 0
