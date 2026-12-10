"""Leads repository.

Every query is scoped by `user_id` — one user never sees or mutates
another user's backlog, matching the convention in `deals.py`.
"""

from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Lead
from database.models import LeadMessage


async def create(
    db: AsyncSession,
    *,
    user_id: UUID,
    name: str,
    email: str,
    company_name: Optional[str] = None,
    phone: Optional[str] = None,
    timezone: Optional[str] = None,
    source: str = 'csv',
    raw_data: Optional[dict[str, Any]] = None,
) -> Optional[Lead]:
    """Insert a new lead, skipping it if (user_id, email) already exists.

    Returns None on a duplicate instead of raising, since bulk CSV import
    treats "already in the backlog" as an expected, non-fatal outcome.

    `timezone` (IANA name, e.g. "Asia/Tokyo") is best-effort and usually
    None -- see services.lead_timezone for how it gets populated.
    """
    stmt = (
        pg_insert(Lead)
        .values(
            user_id=user_id,
            name=name,
            email=email,
            company_name=company_name,
            phone=phone,
            timezone=timezone,
            source=source,
            raw_data=raw_data or {},
        )
        .on_conflict_do_nothing(constraint='uq_leads_user_email')
        .returning(Lead)
    )
    result = await db.execute(stmt)
    row = result.scalar_one_or_none()
    await db.commit()
    return row


_CREATE_MANY_CHUNK = 500


async def create_many(db: AsyncSession, rows: list[dict[str, Any]]) -> list[Lead]:
    """Bulk version of `create`: one INSERT per chunk of rows, one commit.

    Each dict takes the same keys as `create`'s keyword arguments (`user_id`,
    `name`, `email`, ...). Rows that already exist for (user_id, email) are
    skipped; only the rows actually inserted are returned, so the caller can
    count duplicates as `len(rows) - len(result)`. A hosted database turns
    per-row round trips into minutes on a large backlog, hence the batching.
    """
    inserted: list[Lead] = []
    for start in range(0, len(rows), _CREATE_MANY_CHUNK):
        chunk = [
            {**row, 'raw_data': row.get('raw_data') or {}}
            for row in rows[start : start + _CREATE_MANY_CHUNK]
        ]
        stmt = (
            pg_insert(Lead)
            .values(chunk)
            .on_conflict_do_nothing(constraint='uq_leads_user_email')
            .returning(Lead)
        )
        result = await db.execute(stmt)
        inserted.extend(result.scalars().all())
    await db.commit()
    return inserted


async def get_for_user(db: AsyncSession, *, lead_id: UUID, user_id: UUID) -> Optional[Lead]:
    """Return the lead if it exists AND belongs to `user_id`, else None."""
    stmt = select(Lead).where(Lead.id == lead_id, Lead.user_id == user_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_by_email(db: AsyncSession, *, user_id: UUID, email: str) -> Optional[Lead]:
    """Return the lead with this exact email for `user_id`, else None.

    (user_id, email) is unique (uq_leads_user_email), so this can never
    be ambiguous. Used to auto-link a chat-initiated gmail/calendar
    proposal to the matching backlog lead -- see
    agents.proposal_tools._find_lead_id_by_email for why that matters.
    """
    stmt = select(Lead).where(Lead.user_id == user_id, Lead.email == email.strip().lower())
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def list_for_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Lead]:
    """List leads for the user, prioritized queue first.

    Ordering: highest `priority_score` first (NULLs — not yet scored —
    last), then oldest `created_at` first as the tie-break, matching the
    "oldest untouched lead + basic ICP fit" placeholder heuristic from
    docs/03-mvp-scope-and-decisions.md.
    """
    stmt = select(Lead).where(Lead.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Lead.status == status)
    stmt = (
        stmt.order_by(Lead.priority_score.desc().nulls_last(), Lead.created_at.asc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def list_by_status_for_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    statuses: list[str],
) -> list[Lead]:
    """Return every lead in one of `statuses`, oldest first. No pagination —

    used by batch steps (verify, prioritize) that need to process a full
    cohort, not a page of it.
    """
    stmt = (
        select(Lead)
        .where(Lead.user_id == user_id, Lead.status.in_(statuses))
        .order_by(Lead.created_at.asc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def update_status(
    db: AsyncSession,
    *,
    lead: Lead,
    status: str,
) -> Lead:
    """Flip a lead's status."""
    lead.status = status
    await db.commit()
    await db.refresh(lead)
    return lead


async def set_review_decision(
    db: AsyncSession,
    *,
    lead: Lead,
    decision: str,
    status: str,
) -> Lead:
    """Record the rep's call on a paused lead and set the resulting status."""
    lead.review_decision = decision
    lead.status = status
    await db.commit()
    await db.refresh(lead)
    return lead


async def set_verification(
    db: AsyncSession,
    *,
    lead: Lead,
    verification: dict[str, Any],
    status: str,
) -> Lead:
    """Persist a verification result and the status it resolves to."""
    lead.verification = verification
    lead.status = status
    await db.commit()
    await db.refresh(lead)
    return lead


async def set_research(
    db: AsyncSession,
    *,
    lead: Lead,
    research: dict[str, Any],
) -> Lead:
    """Persist an enrichment snapshot and bump `research_updated_at`."""
    lead.research = research
    lead.research_updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(lead)
    return lead


async def set_priority_score(db: AsyncSession, *, lead: Lead, score: float) -> Lead:
    """Persist the prioritization heuristic's output for one lead."""
    lead.priority_score = score
    await db.commit()
    await db.refresh(lead)
    return lead


async def convert_to_deal(db: AsyncSession, *, lead: Lead, deal_id: UUID) -> Lead:
    """Link a lead to the deal it became and move it to status='converted'."""
    lead.deal_id = deal_id
    lead.status = 'converted'
    await db.commit()
    await db.refresh(lead)
    return lead


async def mark_contacted(db: AsyncSession, *, lead: Lead, status: str = 'sent') -> Lead:
    """Stamp `last_contacted_at` and move the lead to `status` (default 'sent')."""
    lead.last_contacted_at = datetime.now(timezone.utc)
    lead.status = status
    await db.commit()
    await db.refresh(lead)
    return lead


async def set_gmail_thread_id(db: AsyncSession, *, lead: Lead, thread_id: str) -> Lead:
    """Record the Gmail thread an outreach conversation lives in.

    Only ever set once (the first successful send) — callers should check
    `lead.gmail_thread_id is None` before calling this, so a follow-up sent
    later in the same thread doesn't overwrite it.
    """
    lead.gmail_thread_id = thread_id
    await db.commit()
    await db.refresh(lead)
    return lead


async def touch_reply_checked(db: AsyncSession, *, lead: Lead) -> Lead:
    """Stamp `last_reply_checked_at` after a reply-sync pass, whether or not

    it found anything new.
    """
    lead.last_reply_checked_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(lead)
    return lead


async def list_all_by_status(db: AsyncSession, *, statuses: list[str]) -> list[Lead]:
    """Return every lead in one of `statuses`, across all users.

    Unlike `list_by_status_for_user`, not scoped to one user — only for the
    background scheduler, which has no single user in context.
    """
    stmt = select(Lead).where(Lead.status.in_(statuses)).order_by(Lead.created_at.asc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def delete_for_user(db: AsyncSession, *, lead_id: UUID, user_id: UUID) -> bool:
    """Delete a lead by id if it belongs to `user_id`. Returns True if deleted."""
    stmt = delete(Lead).where(Lead.id == lead_id, Lead.user_id == user_id)
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount > 0


# Lead statuses that mean "the reply was a no" once the reply rules have run:
# opt-out -> do_not_contact, a polite no -> awaiting_decision (then closed or
# do_not_contact after the user decides).
_NEGATIVE_STATUSES = ('do_not_contact', 'awaiting_decision', 'closed')


async def outreach_stats(db: AsyncSession, *, user_id: UUID, since: Optional[datetime] = None) -> dict[str, int]:
    """Results of the user's outreach, counted per lead.

    contacted = leads with a SENT first email (drafts and cancelled sends
    don't count). Every other number is a subset of contacted, so the rates
    are honest: a lead converted by hand without ever replying is not a
    positive reply. `since` limits to leads first contacted on/after it.
    """
    first_sent = (
        select(LeadMessage.lead_id, func.min(LeadMessage.updated_at).label('sent_at'))
        .where(
            LeadMessage.user_id == user_id,
            LeadMessage.direction == 'outbound',
            LeadMessage.kind == 'initial',
            LeadMessage.status == 'sent',
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )
    replied = (
        select(LeadMessage.lead_id)
        .where(LeadMessage.user_id == user_id, LeadMessage.direction == 'inbound')
        .distinct()
        .subquery()
    )
    followups = (
        select(LeadMessage.lead_id, func.count().label('n'))
        .where(
            LeadMessage.user_id == user_id,
            LeadMessage.direction == 'outbound',
            LeadMessage.kind == 'followup',
            LeadMessage.status == 'sent',
        )
        .group_by(LeadMessage.lead_id)
        .subquery()
    )
    has_reply = replied.c.lead_id.is_not(None)
    stmt = (
        select(
            func.count().label('contacted'),
            func.count().filter(has_reply).label('replied'),
            func.count().filter(has_reply, Lead.status == 'converted').label('positive'),
            func.count().filter(has_reply, Lead.status.in_(_NEGATIVE_STATUSES)).label('negative'),
            func.count().filter(Lead.status == 'do_not_contact').label('opted_out'),
            func.count().filter(Lead.status == 'bounced').label('bounced'),
            func.coalesce(func.sum(followups.c.n), 0).label('followups_sent'),
        )
        .select_from(first_sent)
        .join(Lead, Lead.id == first_sent.c.lead_id)
        .outerjoin(replied, replied.c.lead_id == Lead.id)
        .outerjoin(followups, followups.c.lead_id == Lead.id)
        .where(Lead.user_id == user_id)
    )
    if since is not None:
        stmt = stmt.where(first_sent.c.sent_at >= since)
    row = (await db.execute(stmt)).one()
    return {k: int(v or 0) for k, v in row._mapping.items()}
