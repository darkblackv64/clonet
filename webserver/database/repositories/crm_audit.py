"""CRM audit log repository.

Every CRM write the agent proposes is first persisted here with
status='pending'. When the user confirms via the API, the executor
runs the real CRM call and moves the row to 'executed' or 'failed'.
Cancellation moves it to 'cancelled'.

All queries are scoped by `user_id`: one user cannot confirm another
user's pending proposal even if they somehow obtain the audit_id.
"""

from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import and_
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import CrmAuditLog


CrmAuditStatus = str  # 'pending' | 'confirmed' | 'executed' | 'failed' | 'cancelled'


async def create_pending(
    db: AsyncSession,
    *,
    user_id: UUID,
    provider: str,
    action: str,
    payload: dict[str, Any],
    session_id: Optional[UUID] = None,
    deal_id: Optional[UUID] = None,
    lead_id: Optional[UUID] = None,
) -> CrmAuditLog:
    """Persist a new proposal row in status='pending' and return it."""
    row = CrmAuditLog(
        user_id=user_id,
        session_id=session_id,
        deal_id=deal_id,
        lead_id=lead_id,
        provider=provider,
        action=action,
        payload=payload,
        result=None,
        status='pending',
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def get_for_user(
    db: AsyncSession,
    *,
    audit_id: UUID,
    user_id: UUID,
) -> Optional[CrmAuditLog]:
    """Return the audit row iff it exists AND belongs to `user_id`."""
    stmt = select(CrmAuditLog).where(
        and_(CrmAuditLog.id == audit_id, CrmAuditLog.user_id == user_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def _atomic_transition_from_pending(
    db: AsyncSession,
    *,
    audit_id: UUID,
    user_id: UUID,
    new_status: str,
) -> Optional[CrmAuditLog]:
    """Flip a row to `new_status` iff it is currently 'pending', in one
    atomic UPDATE, returning the updated row or None if it wasn't pending.

    A plain `SELECT` + a Python-side `if row.status == 'pending'` check
    (the pattern both `execute_proposal` and `cancel_proposal` used to
    use) has a race: two near-simultaneous requests for the same
    audit_id -- a double-click on "Confirm", a flaky network causing a
    client retry, two open tabs, or a "Confirm" and "Cancel" click
    landing together -- can both read status='pending' before either
    write lands, so both proceed. For `execute_proposal` that means the
    real external write (sending an email, creating a contact) runs
    twice. A single `UPDATE ... WHERE status = 'pending'` can only ever
    match for one caller; every other caller gets 0 rows back and must
    not proceed.
    """
    stmt = (
        update(CrmAuditLog)
        .where(
            and_(
                CrmAuditLog.id == audit_id,
                CrmAuditLog.user_id == user_id,
                CrmAuditLog.status == 'pending',
            )
        )
        .values(status=new_status, updated_at=datetime.now(timezone.utc))
        .returning(CrmAuditLog)
    )
    result = await db.execute(stmt)
    row = result.scalars().one_or_none()
    if row is not None:
        await db.commit()
    return row


async def claim_pending(
    db: AsyncSession,
    *,
    audit_id: UUID,
    user_id: UUID,
) -> Optional[CrmAuditLog]:
    """Atomically move a pending proposal to 'confirmed' before executing it.

    Returns None if the row doesn't exist, isn't owned by `user_id`, or
    isn't currently 'pending' (already claimed/executed/failed/cancelled
    by a concurrent request) -- the caller must not execute in that case.
    """
    return await _atomic_transition_from_pending(
        db, audit_id=audit_id, user_id=user_id, new_status='confirmed',
    )


async def cancel_if_pending(
    db: AsyncSession,
    *,
    audit_id: UUID,
    user_id: UUID,
) -> Optional[CrmAuditLog]:
    """Atomically move a pending proposal to 'cancelled'.

    Returns None if it wasn't pending -- including the case where a
    concurrent request already claimed it via `claim_pending`, so a
    "Cancel" click can never land after a "Confirm" has already started
    executing the real write.
    """
    return await _atomic_transition_from_pending(
        db, audit_id=audit_id, user_id=user_id, new_status='cancelled',
    )


async def cancel_pending_for_lead(db: AsyncSession, *, lead_id: UUID, user_id: UUID) -> int:
    """Cancel every still-pending proposal tied to a lead; return how many.

    Used before deleting a lead: the FK is ON DELETE SET NULL, so without
    this its pending approval cards (e.g. an unsent email draft) would stay
    confirmable after the lead is gone. Same `status = 'pending'` guard as
    `_atomic_transition_from_pending`, so a send already claimed by a
    concurrent "Confirm" is left alone. Does not commit: the caller commits
    together with the delete.
    """
    stmt = (
        update(CrmAuditLog)
        .where(
            and_(
                CrmAuditLog.lead_id == lead_id,
                CrmAuditLog.user_id == user_id,
                CrmAuditLog.status == 'pending',
            )
        )
        .values(status='cancelled', updated_at=datetime.now(timezone.utc))
    )
    result = await db.execute(stmt)
    return result.rowcount or 0


async def update_payload_if_pending(
    db: AsyncSession,
    *,
    audit_id: UUID,
    user_id: UUID,
    field_updates: dict[str, Any],
) -> Optional[CrmAuditLog]:
    """Merge `field_updates` into a pending proposal's payload.

    Returns the updated row, or None if it doesn't exist, isn't owned by
    `user_id`, or is no longer 'pending' -- editing an already-resolved
    proposal (confirmed/executed/cancelled) would silently change a row
    nobody will ever act on again, misleading the editor into thinking
    they changed something real.

    Reads the current payload first so other fields (e.g. an email's
    `to` address) are preserved rather than clobbered, then writes with
    the same `WHERE status = 'pending'` guard
    `claim_pending`/`cancel_if_pending` use, so a confirm/cancel racing
    with an edit can never let the edit land after the row was already
    resolved.
    """
    current = await get_for_user(db, audit_id=audit_id, user_id=user_id)
    if current is None or current.status != 'pending':
        return None
    merged_payload = {**(current.payload or {}), **field_updates}
    stmt = (
        update(CrmAuditLog)
        .where(
            and_(
                CrmAuditLog.id == audit_id,
                CrmAuditLog.user_id == user_id,
                CrmAuditLog.status == 'pending',
            )
        )
        .values(payload=merged_payload, updated_at=datetime.now(timezone.utc))
        .returning(CrmAuditLog)
    )
    result = await db.execute(stmt)
    row = result.scalars().one_or_none()
    if row is not None:
        await db.commit()
    return row


async def list_for_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    status: Optional[str] = None,
    session_id: Optional[UUID] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CrmAuditLog]:
    """List audit rows owned by the user, newest first; optional filters."""
    stmt = select(CrmAuditLog).where(CrmAuditLog.user_id == user_id)
    if status is not None:
        stmt = stmt.where(CrmAuditLog.status == status)
    if session_id is not None:
        stmt = stmt.where(CrmAuditLog.session_id == session_id)
    stmt = stmt.order_by(CrmAuditLog.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def mark_executed(
    db: AsyncSession,
    *,
    row: CrmAuditLog,
    result: dict[str, Any],
) -> CrmAuditLog:
    """Flip a pending row to status='executed' and store the CRM response."""
    row.status = 'executed'
    row.result = result
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(row)
    return row


async def mark_failed(
    db: AsyncSession,
    *,
    row: CrmAuditLog,
    error: str,
    details: Optional[dict[str, Any]] = None,
) -> CrmAuditLog:
    """Flip a pending row to status='failed' with the error message.

    Keeping both a short `error` string and optional `details` gives the
    agent enough context on the next turn to suggest a correction.
    """
    row.status = 'failed'
    row.result = {'error': error, 'details': details or {}}
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(row)
    return row


async def count_executed_outreach_since(
    db: AsyncSession, *, user_id: UUID, since: datetime
) -> int:
    """How many lead-outreach emails this user has actually sent since `since`.

    Counts only executed `gmail.send_email` rows tied to a lead, so ordinary
    chat-driven emails don't eat into the outreach budget.
    """
    stmt = (
        select(func.count())
        .select_from(CrmAuditLog)
        .where(
            CrmAuditLog.user_id == user_id,
            CrmAuditLog.provider == 'gmail',
            CrmAuditLog.action == 'send_email',
            CrmAuditLog.status == 'executed',
            CrmAuditLog.lead_id.is_not(None),
            CrmAuditLog.updated_at >= since,
        )
    )
    return int((await db.execute(stmt)).scalar_one())
