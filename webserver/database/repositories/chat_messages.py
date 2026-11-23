"""Chat message repository: append and list messages for a session."""

from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ChatMessage


async def add(
    db: AsyncSession,
    *,
    session_id: UUID,
    role: str,
    content: str,
    tool_calls: Optional[list[dict[str, Any]]] = None,
    author_user_id: Optional[UUID] = None,
) -> ChatMessage:
    """Append a single message to a session. `author_user_id` is the human who
    wrote it in a shared chat (None for the assistant)."""
    message = ChatMessage(
        session_id=session_id,
        role=role,
        content=content,
        tool_calls=tool_calls,
        author_user_id=author_user_id,
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message


async def list_for_session(
    db: AsyncSession,
    *,
    session_id: UUID,
    limit: int = 500,
) -> list[ChatMessage]:
    """Return messages for a session in chronological order (oldest first)."""
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())
