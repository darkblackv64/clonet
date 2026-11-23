"""Pulls new replies on a lead's outreach thread, ingests them, and runs

classification + drafting on the most recent one. This is the "monitor"
stage of the pipeline described in docs/02-product-architecture.md — the
one that was never built until now.

Triggered either by the manual "Check for replies" button (one lead or
all of a user's `sent` leads) or by the background scheduler in `main.py`,
both of which call `sync_lead_replies` / `sync_all_sent_leads` directly.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Lead
from database.models import LeadMessage
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo
from integrations.gmail.tools import gmail_get_thread
from services import lead_conversion
from services import lead_drafting
from services.lead_reply_intent import classify_reply


log = logging.getLogger(__name__)

# A terminal status means the lead is done moving through the pipeline on
# its own — don't let an incoming reply override a human's explicit call.
# `converted` is NOT terminal for reading the thread: a lead becomes a project
# on its first reply, and the rest of that conversation (confirming a time...)
# still has to be noticed.
_SKIP_SYNC_STATUSES = {'do_not_contact', 'closed', 'awaiting_decision'}

# Converted leads keep being polled for this long after we last wrote to them.
_CONVERTED_POLL_WINDOW = timedelta(days=30)


def _extract_email(from_header: str) -> str:
    match = re.search(r'[\w.+-]+@[\w-]+\.[\w.-]+', from_header)
    return match.group(0).lower() if match else from_header.strip().lower()


async def sync_lead_replies(
    db: AsyncSession, *, lead: Lead, user_id: UUID
) -> list[LeadMessage]:
    """Ingest any new inbound messages on this lead's thread. Returns the

    newly-created `LeadMessage` rows (empty if there's nothing new, or
    nothing to check yet).
    """
    if not lead.gmail_thread_id or lead.status in _SKIP_SYNC_STATUSES:
        return []

    # `user_id` must be forwarded explicitly: `gmail_get_thread` is a bare
    # function call here (`.func(...)`), not an agent tool invocation, so
    # there is no AgentRequestContext for its credential lookup to fall
    # back on -- it silently resolved to the literal user 'default' before
    # this fix, meaning this call always returned "Gmail not connected"
    # regardless of whether the real user had Gmail connected. That failure
    # is swallowed by the `except` below (not valid JSON), so neither the
    # 15-minute background job nor the manual "Check for replies" button
    # ever actually detected a reply for any real user -- confirmed live:
    # the same call with no user_id returns "not connected" even when
    # google_auth_manager.is_authenticated('gmail', user_id) is True.
    raw = gmail_get_thread.func(thread_id=lead.gmail_thread_id, user_id=str(user_id))
    try:
        thread_data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        log.warning('lead_reply_sync: could not read thread for lead %s: %s', lead.id, raw[:200])
        await leads_repo.touch_reply_checked(db, lead=lead)
        return []

    existing = await lead_messages_repo.list_for_lead(db, lead_id=lead.id, user_id=user_id)
    known_gmail_ids = {m.gmail_message_id for m in existing if m.gmail_message_id}
    lead_email = lead.email.lower()

    new_messages: list[LeadMessage] = []
    for gmail_message in thread_data.get('messages', []):
        gmail_id = gmail_message.get('id')
        if not gmail_id or gmail_id in known_gmail_ids:
            continue
        sender = _extract_email(gmail_message.get('from', ''))
        if sender != lead_email:
            # Not from the lead — either one of our own sent messages
            # (already tracked via the outbound lead_messages row) or
            # something else entirely on the thread. Skip either way.
            continue
        message = await lead_messages_repo.create(
            db,
            user_id=user_id,
            lead_id=lead.id,
            direction='inbound',
            kind='reply',
            subject=gmail_message.get('subject'),
            body=gmail_message.get('body', ''),
            status='received',
            gmail_message_id=gmail_id,
        )
        new_messages.append(message)

    if new_messages:
        previous_status = lead.status
        if previous_status not in ('converted',):
            lead = await leads_repo.update_status(db, lead=lead, status='replied')
        await _classify_and_respond(
            db, lead=lead, reply=new_messages[-1], user_id=user_id,
            previous_status=previous_status,
        )

    elif lead.status == 'replied':
        await retry_unclassified_reply(db, lead=lead, user_id=user_id)

    await leads_repo.touch_reply_checked(db, lead=lead)
    return new_messages


async def retry_unclassified_reply(
    db: AsyncSession, *, lead: Lead, user_id: UUID
) -> bool:
    """Classify a reply that was saved but never acted on.

    A failed model call (outage, daily rate limit) leaves the lead at 'replied'
    with its reply already stored, so nothing new arrives to trigger another
    attempt. Retry only while no outbound message follows the reply: a draft
    after it means the reply was already handled. Returns True if it tried.
    """
    if lead.status != 'replied' or not lead.gmail_thread_id:
        return False
    thread = await lead_messages_repo.list_for_lead(db, lead_id=lead.id, user_id=user_id)
    inbound = [m for m in thread if m.direction == 'inbound']
    if not inbound:
        return False
    last = inbound[-1]
    if any(m.direction == 'outbound' and m.created_at >= last.created_at for m in thread):
        return False
    await _classify_and_respond(
        db, lead=lead, reply=last, user_id=user_id, previous_status='sent',
    )
    return True


async def _auto_convert(db: AsyncSession, *, lead: Lead, user_id: UUID) -> None:
    """A lead that answered (and isn't a clear no) becomes a project.

    Never lets a conversion problem break reply syncing: the reply and its
    draft are already saved, and the rep can still convert by hand.
    """
    if lead.status == 'converted' or lead.deal_id is not None:
        return
    try:
        await lead_conversion.convert_lead_to_deal(db, lead=lead, user_id=user_id)
    except (lead_conversion.LeadAlreadyConvertedError, lead_conversion.LeadNotConvertibleError) as exc:
        log.warning('lead_reply_sync: not auto-converting lead %s: %s', lead.id, exc)
    except Exception:
        log.exception('lead_reply_sync: auto-convert failed for lead %s', lead.id)


async def _classify_and_respond(
    db: AsyncSession, *, lead: Lead, reply: LeadMessage, user_id: UUID,
    previous_status: str = 'replied',
) -> None:
    """Classify the latest reply and act on it.

    Any real answer except a no turns the lead into a project: a lukewarm
    or confusing reply is still someone to follow up with. An explicit opt-out
    blocks the lead; a plain "no" pauses it for the rep to decide. Not real answers:
    an auto-reply (back to the follow-up queue) and a failed classification
    (left for a human, never converted on a guess).
    """
    prior = await lead_messages_repo.list_for_lead(db, lead_id=lead.id, user_id=user_id)
    thread_context = '\n'.join(
        f'[{m.direction}/{m.kind}] {m.subject or "(no subject)"}: {m.body[:300]}'
        for m in prior
        if m.id != reply.id
    ) or 'No prior messages.'

    intent = await classify_reply(reply_body=reply.body, thread_context=thread_context)

    if intent == 'opt_out':
        await leads_repo.update_status(db, lead=lead, status='do_not_contact')
        return
    if intent == 'declined':
        # A "no" blocks the lead for good, and the model has misread lukewarm
        # replies as one before: pause (no sends, no follow-ups) and let the
        # rep decide. Doing nothing never sends anything.
        await leads_repo.update_status(db, lead=lead, status='awaiting_decision')
        return
    if intent == 'out_of_office':
        # An auto-reply is not an answer: without this the lead sat at
        # 'replied' and follow-ups stopped for good.
        if previous_status != 'replied':
            await leads_repo.update_status(db, lead=lead, status=previous_status)
        return
    if intent == 'classifier_error':
        # Model call failed: leave it at 'replied' for a human to read.
        return

    was_converted = lead.status == 'converted'
    if intent in ('interested', 'meeting_time_proposed'):
        await lead_drafting.generate_reply_response(
            db, lead=lead, reply_message=reply, user_id=user_id, intent=intent
        )
    if was_converted:
        # The reply draft flips the lead to 'pending_approval'; it is still a
        # project, so put that back (a later opt-out is untouched).
        if lead.status == 'pending_approval':
            await leads_repo.update_status(db, lead=lead, status='converted')
        return
    await _auto_convert(db, lead=lead, user_id=user_id)


async def sync_all_sent_leads(db: AsyncSession) -> int:
    """Run `sync_lead_replies` across every `sent`-status lead for every

    user. Used by the background scheduler and the bulk "Check replies"
    endpoint. Returns the number of leads that had at least one new reply.
    Never lets one lead's failure stop the rest.
    """
    # 'replied' leads are included so a reply whose classification failed is
    # retried (see retry_unclassified_reply).
    # 'pending_approval' leads with a thread are included: a lead can answer while
    # our follow-up draft waits in the approval queue, and that must be noticed
    # before anyone approves "just following up".
    cutoff = datetime.now(timezone.utc) - _CONVERTED_POLL_WINDOW

    def _worth_polling(lead: Lead) -> bool:
        if lead.status == 'sent':
            return True
        if not lead.gmail_thread_id:
            return False
        if lead.status == 'converted':
            return lead.last_contacted_at is not None and lead.last_contacted_at >= cutoff
        return True

    leads = [
        lead for lead in await leads_repo.list_all_by_status(
            db, statuses=['sent', 'pending_approval', 'converted', 'replied'],
        )
        if _worth_polling(lead)
    ]
    updated = 0
    for lead in leads:
        try:
            new_messages = await sync_lead_replies(db, lead=lead, user_id=lead.user_id)
            if new_messages:
                updated += 1
        except Exception:
            log.exception('lead_reply_sync: failed to sync lead %s', lead.id)
    return updated
