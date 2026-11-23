"""No-reply follow-ups: the other half of "adaptive on reply / no-reply"
(docs/03-mvp-scope-and-decisions.md).

`lead_reply_sync` already reacts when a lead *replies*. Nothing reacted when
a lead stayed *silent*, so a rep had to remember who was owed a follow-up --
the exact job Clonett exists to take over. This module finds sent leads that
have gone quiet and drafts the next follow-up.

It only ever DRAFTS: `lead_drafting.generate_draft` opens the same approval
gate as every other send, so a human still approves each email.
"""

from __future__ import annotations

import logging
import os
from collections import Counter
from datetime import datetime
from datetime import timedelta
from datetime import timezone

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Lead
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo
from services import lead_drafting


log = logging.getLogger(__name__)

DEFAULT_FOLLOWUP_AFTER_DAYS = 3
DEFAULT_MAX_FOLLOWUPS = 2
# Bounds LLM spend and the size of the approval queue created in one run.
DEFAULT_MAX_DRAFTS_PER_USER_PER_RUN = 10


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def followup_after_days() -> int:
    return _int_env('FOLLOWUP_AFTER_DAYS', DEFAULT_FOLLOWUP_AFTER_DAYS)


def max_followups() -> int:
    return _int_env('MAX_FOLLOWUPS_PER_LEAD', DEFAULT_MAX_FOLLOWUPS)


def max_drafts_per_user_per_run() -> int:
    return _int_env('MAX_FOLLOWUP_DRAFTS_PER_USER_PER_RUN', DEFAULT_MAX_DRAFTS_PER_USER_PER_RUN)


def is_followup_due(lead: Lead, messages: list, *, now: datetime) -> bool:
    """True when `lead` was emailed, stayed silent long enough, and still has

    follow-ups left. Pure function so the rules are easy to test.
    """
    if lead.status != 'sent' or lead.last_contacted_at is None or not lead.gmail_thread_id:
        return False
    contacted = lead.last_contacted_at
    if contacted.tzinfo is None:
        contacted = contacted.replace(tzinfo=timezone.utc)
    if now - contacted < timedelta(days=followup_after_days()):
        return False
    if any(m.direction == 'inbound' for m in messages):
        return False  # they answered; lead_reply_sync owns this conversation
    if any(m.direction == 'outbound' and m.status == 'pending_approval' for m in messages):
        return False  # a draft is already waiting on the rep
    if any(
        m.direction == 'outbound' and m.kind == 'followup' and m.status == 'cancelled'
        and m.created_at >= contacted
        for m in messages
    ):
        return False  # the rep rejected the last follow-up; don't nag them with another
    sent_followups = sum(
        1 for m in messages
        if m.direction == 'outbound' and m.kind == 'followup' and m.status == 'sent'
    )
    return sent_followups < max_followups()


async def propose_due_followups(db: AsyncSession, *, now: datetime | None = None) -> int:
    """Draft a follow-up (pending approval) for every due lead. Returns how many.

    One lead's failure never stops the rest.
    """
    now = now or datetime.now(timezone.utc)
    per_user: Counter = Counter()
    cap = max_drafts_per_user_per_run()
    drafted = 0
    for lead in await leads_repo.list_all_by_status(db, statuses=['sent']):
        if per_user[lead.user_id] >= cap:
            continue
        try:
            messages = await lead_messages_repo.list_for_lead(
                db, lead_id=lead.id, user_id=lead.user_id
            )
            if not is_followup_due(lead, messages, now=now):
                continue
            await lead_drafting.generate_draft(
                db, lead=lead, user_id=lead.user_id, kind='followup'
            )
            per_user[lead.user_id] += 1
            drafted += 1
        except Exception:
            log.exception('lead_followups: failed to draft follow-up for lead %s', lead.id)
    return drafted
