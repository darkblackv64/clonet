"""Lead messages repository: the per-lead outreach thread.

Every query is scoped by `user_id`, matching `leads.py` and `deals.py`.
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import and_
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import LeadMessage


async def create(
    db: AsyncSession,
    *,
    user_id: UUID,
    lead_id: UUID,
    direction: str,
    kind: str,
    body: str,
    subject: Optional[str] = None,
    status: str = 'draft',
    crm_audit_id: Optional[UUID] = None,
    gmail_message_id: Optional[str] = None,
) -> LeadMessage:
    """Insert a new message in a lead's thread and return it."""
    message = LeadMessage(
        user_id=user_id,
        lead_id=lead_id,
        direction=direction,
        kind=kind,
        subject=subject,
        body=body,
        status=status,
        crm_audit_id=crm_audit_id,
        gmail_message_id=gmail_message_id,
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message


async def set_gmail_message_id(
    db: AsyncSession, *, message: LeadMessage, gmail_message_id: str
) -> LeadMessage:
    """Stamp a sent message with the real Gmail id it landed as, once known."""
    message.gmail_message_id = gmail_message_id
    await db.commit()
    await db.refresh(message)
    return message


async def list_for_lead(
    db: AsyncSession, *, lead_id: UUID, user_id: UUID
) -> list[LeadMessage]:
    """Return a lead's full thread, oldest first."""
    stmt = (
        select(LeadMessage)
        .where(LeadMessage.lead_id == lead_id, LeadMessage.user_id == user_id)
        .order_by(LeadMessage.created_at.asc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_by_crm_audit_id(
    db: AsyncSession, *, crm_audit_id: UUID
) -> Optional[LeadMessage]:
    """Look up the message a given approval record gates (no user scoping —

    called from the proposal-execution path, which already resolved the
    audit row for the right user before reaching here).
    """
    stmt = select(LeadMessage).where(LeadMessage.crm_audit_id == crm_audit_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def update_status(
    db: AsyncSession, *, message: LeadMessage, status: str
) -> LeadMessage:
    """Flip a message's status (e.g. draft -> pending_approval -> sent)."""
    message.status = status
    await db.commit()
    await db.refresh(message)
    return message


async def update_content(
    db: AsyncSession,
    *,
    message: LeadMessage,
    subject: Optional[str] = None,
    body: Optional[str] = None,
) -> LeadMessage:
    """Revise a still-pending draft's subject/body before it's sent.

    Kept in sync with the linked crm_audit_log.payload by
    services.crm_proposals.edit_proposal -- this is the thread-view half
    of that edit, so the UI never shows stale content next to the
    (already-updated) approval card.
    """
    if subject is not None:
        message.subject = subject
    if body is not None:
        message.body = body
    await db.commit()
    await db.refresh(message)
    return message


async def get_for_user(
    db: AsyncSession, *, message_id: UUID, user_id: UUID
) -> Optional[LeadMessage]:
    """Return the message if it exists AND belongs to `user_id`, else None."""
    stmt = select(LeadMessage).where(
        and_(LeadMessage.id == message_id, LeadMessage.user_id == user_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()
