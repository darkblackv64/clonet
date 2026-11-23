"""Glue between the CRM-write approval gate and the leads pipeline.

An outreach send is just a `gmail.send_email` CRM write proposal with
`lead_id` set (see `services/lead_drafting.py`). These hooks run after
`services.crm_proposals` resolves that proposal (executed / failed /
cancelled) and keep the matching `lead_messages` row and the lead's own
`status` in sync, so the approval UI and the backlog queue never disagree
about what happened.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import CrmAuditLog
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo
from services import lead_conversion


log = logging.getLogger(__name__)


async def _status_after_unsent_draft(db: AsyncSession, *, lead) -> str:
    """Where a lead goes when its pending email is cancelled or fails.

    A lead we have never emailed goes back to 'ready' (first-email queue). A
    lead we HAVE emailed must not -- 'ready' would offer it for a brand-new
    cold email again. It returns to 'replied' if they ever wrote back, else
    'sent' (so the follow-up job can try again later). A lead that is no longer
    'pending_approval' keeps whatever status it has now.
    """
    if lead.status != 'pending_approval':
        # Someone moved the lead on while the draft waited (opted out, replied,
        # closed...). That newer decision wins; don't overwrite it.
        return lead.status
    messages = await lead_messages_repo.list_for_lead(db, lead_id=lead.id, user_id=lead.user_id)
    if not any(m.direction == 'outbound' and m.status == 'sent' for m in messages):
        return 'ready'
    return 'replied' if any(m.direction == 'inbound' for m in messages) else 'sent'


async def on_outreach_sent(db: AsyncSession, *, audit_row: CrmAuditLog) -> None:
    """A send executed successfully: mark the message sent, the lead contacted,

    and capture the Gmail thread/message ids `gmail_send_email` returns —
    the thread id is what lets `lead_reply_sync` find replies to this later.
    """
    result = audit_row.result or {}
    message = await lead_messages_repo.get_by_crm_audit_id(db, crm_audit_id=audit_row.id)
    if message is not None:
        await lead_messages_repo.update_status(db, message=message, status='sent')
        gmail_message_id = result.get('message_id')
        if gmail_message_id:
            message = await lead_messages_repo.set_gmail_message_id(
                db, message=message, gmail_message_id=gmail_message_id
            )
    lead = await leads_repo.get_for_user(db, lead_id=audit_row.lead_id, user_id=audit_row.user_id)
    if lead is not None:
        # A project (converted lead) stays a project after we write to it.
        lead = await leads_repo.mark_contacted(
            db, lead=lead, status='converted' if lead.status == 'converted' else 'sent',
        )
        thread_id = result.get('thread_id')
        if thread_id and not lead.gmail_thread_id:
            await leads_repo.set_gmail_thread_id(db, lead=lead, thread_id=thread_id)
    else:
        log.warning('on_outreach_sent: lead %s not found for audit %s', audit_row.lead_id, audit_row.id)


async def on_outreach_failed(db: AsyncSession, *, audit_row: CrmAuditLog) -> None:
    """A send failed (e.g. Gmail not connected, API error): the draft content

    is kept on the message row (status reverts to 'draft', not deleted), and
    the lead goes back to 'ready' so it reappears in the prioritized queue
    for a fresh draft/retry instead of being stuck mid-pipeline.
    """
    message = await lead_messages_repo.get_by_crm_audit_id(db, crm_audit_id=audit_row.id)
    if message is not None:
        await lead_messages_repo.update_status(db, message=message, status='draft')
    lead = await leads_repo.get_for_user(db, lead_id=audit_row.lead_id, user_id=audit_row.user_id)
    if lead is not None:
        await leads_repo.update_status(
            db, lead=lead, status=await _status_after_unsent_draft(db, lead=lead)
        )


async def on_meeting_scheduled(db: AsyncSession, *, audit_row: CrmAuditLog) -> None:
    """A `calendar.create_event` proposal executed successfully for a lead:

    the meeting is real, so the lead graduates into a Deal — the same
    conversion path `POST /leads/{id}/convert-to-deal` already uses. This is
    the actual product goal (docs/01-vision-and-manifest.md): the lead's job
    was getting to a booked meeting, and that just happened.
    """
    lead = await leads_repo.get_for_user(db, lead_id=audit_row.lead_id, user_id=audit_row.user_id)
    if lead is None:
        log.warning('on_meeting_scheduled: lead %s not found for audit %s', audit_row.lead_id, audit_row.id)
        return
    if lead.status == 'converted':
        return
    try:
        await lead_conversion.convert_lead_to_deal(db, lead=lead, user_id=audit_row.user_id)
    except (lead_conversion.LeadAlreadyConvertedError, lead_conversion.LeadNotConvertibleError) as exc:
        log.warning('on_meeting_scheduled: could not auto-convert lead %s: %s', lead.id, exc)


async def on_outreach_cancelled(db: AsyncSession, *, audit_row: CrmAuditLog) -> None:
    """The rep rejected the draft in the approval UI: same recovery as a failure,

    except the message itself is marked 'cancelled' (not reusable) rather
    than reverted to 'draft' — a human explicitly said no to this content.
    """
    message = await lead_messages_repo.get_by_crm_audit_id(db, crm_audit_id=audit_row.id)
    if message is not None:
        await lead_messages_repo.update_status(db, message=message, status='cancelled')
    lead = await leads_repo.get_for_user(db, lead_id=audit_row.lead_id, user_id=audit_row.user_id)
    if lead is not None:
        await leads_repo.update_status(
            db, lead=lead, status=await _status_after_unsent_draft(db, lead=lead)
        )
