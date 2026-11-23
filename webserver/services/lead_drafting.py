"""Draft generation for outreach and follow-up emails.

Every draft this module produces is immediately recorded as a pending CRM
write proposal (`gmail.send_email`, with `lead_id` set) via
`services.crm_proposals` — the exact same human-approval gate the agent
already uses for every other external write. No draft is ever sent without
a human clicking "Confirm" in the UI; see docs/01-vision-and-manifest.md's
"the human is the permanent gate" principle. `services.lead_pipeline` wires
the approval outcome (sent/failed/cancelled) back onto the lead and message.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Optional
from uuid import UUID
from zoneinfo import ZoneInfo
from zoneinfo import ZoneInfoNotFoundError

from langchain_core.messages import AIMessage
from langchain_core.messages import HumanMessage
from langchain_core.messages import SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from config import get_llm
from database.models import Lead
from database.models import LeadMessage
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo
from integrations.calendar.tools import calendar_find_free_slots
from models import LeadMessageKind
from services import crm_proposals
from services import draft_lint
from services import untrusted
from services.lead_reply_intent import ReplyIntent


log = logging.getLogger(__name__)

_NO_FABRICATION_RULE = (
    'You do not know who the sender is — no name, title, or company was '
    'given to you. Never invent one (e.g. do not sign the email "Mark" or '
    '"Solutions Engineer" or similar). End the body with "Thanks," on its '
    'own line and nothing after it; the human reviewer adds their own '
    'signature before sending. Likewise, never invent facts about the lead '
    'or their company beyond what the research notes state. You ALSO know '
    'nothing about the sender\'s own product, pricing, offers, case studies, '
    'or results (e.g. no invented stats like "20% efficiency gains" or '
    'offers like a "free audit") — never invent any of that either. If a '
    'piece of value or a new angle would normally go here, ask a genuine '
    'question or reference the lead\'s own situation instead of claiming '
    'something about what the sender provides. '
    + untrusted.RULE
)

_INITIAL_SYSTEM_PROMPT = (
    'You are drafting a first-touch B2B outreach email on behalf of a sales '
    'rep. Write like a thoughtful human, not a template: short, specific, no '
    'flattery padding, no "I hope this email finds you well". Reference the '
    'research notes only if they genuinely support a specific, true claim. '
    'Details from the rep\'s own file (such as a title or a note about a past '
    'conversation) are the most reliable personalization; use the relevant ones. '
    'End with one clear, low-friction call to action. '
    f'{_NO_FABRICATION_RULE} '
    'Respond in exactly this format:\n'
    'SUBJECT: <subject line>\n'
    'BODY:\n<email body>'
)

_FOLLOWUP_SYSTEM_PROMPT = (
    'You are drafting a short follow-up to a B2B outreach email that got no '
    'reply yet. Do not repeat the first email\'s content. Be brief (3-5 '
    'sentences) and make it easy to say no — a different angle means asking '
    'about their situation differently or referencing something true from '
    f'the research notes, never adding a claim or offer you made up. '
    f'{_NO_FABRICATION_RULE} '
    'Respond in exactly this format:\n'
    'SUBJECT: <subject line>\n'
    'BODY:\n<email body>'
)

_REPLY_INTERESTED_SYSTEM_PROMPT = (
    'A lead replied positively to a B2B outreach email but has not proposed '
    'a specific time yet. Draft a short reply proposing 2-3 concrete times '
    'from the "Available slots" list below for a brief call (if no slots are '
    'given, ask them for their availability instead — never invent times). '
    'The lead\'s timezone is given in the Lead block above. If it is '
    '"unknown", do NOT propose bare times like "9:00 AM" with no stated '
    'timezone -- the lead has no way to know whose 9 AM that is. Either ask '
    'them for their timezone (or just their own preferred times) instead of '
    'proposing any, or, if the Available slots list already includes a '
    "second time per slot (the lead's local equivalent), use that -- it "
    'means their timezone is known and both times are already computed. '
    f'Be concise and make it a one-click yes. {_NO_FABRICATION_RULE} '
    'Respond in exactly this format:\n'
    'SUBJECT: <subject line>\n'
    'BODY:\n<email body>'
)

_REPLY_MEETING_CONFIRM_SYSTEM_PROMPT = (
    'A lead proposed or confirmed a specific time for a call. Draft a short '
    'reply confirming that time and letting them know a calendar invite is '
    'on the way. The "Confirmed time" below either has a timezone in '
    'parentheses (state it naturally, e.g. "Thursday at 2pm JST") or says '
    '"(timezone not confirmed...)" -- in that second case, do NOT write that '
    'literal phrase into the email; instead confirm the date/time as stated '
    'and naturally ask them to flag it if that\'s not their local time, so '
    'any mismatch surfaces before the call instead of after. '
    f'Be brief and warm. {_NO_FABRICATION_RULE} '
    'Respond in exactly this format:\n'
    'SUBJECT: <subject line>\n'
    'BODY:\n<email body>'
)

_EXTRACT_MEETING_TIME_PROMPT_TEMPLATE = (
    "Extract the single concrete meeting date/time this reply proposes or "
    "confirms. Today's date is {today} ({weekday}){timezone_note}. Respond "
    'with ONLY a JSON object, no other text: {{"start": "<ISO 8601 '
    'datetime, YYYY-MM-DDTHH:MM:SS, no timezone>", "duration_minutes": '
    '<int, 30 if not specified>}}. The extracted time is the LOCAL clock '
    "time the lead stated (e.g. they said \"2pm\", extract 14:00:00) -- do "
    'NOT convert it to any other timezone yourself, that happens '
    'separately. If you cannot confidently determine one specific date '
    'and time, respond with exactly: null'
)


def _parse_draft(raw: str) -> tuple[str, str]:
    """Split a `SUBJECT: ...` / `BODY:\\n...` response into (subject, body).

    Falls back to a generic subject and the raw text as body if the model
    didn't follow the format exactly — every draft needs human approval
    anyway, so a malformed subject is a cosmetic issue, not a correctness one.
    """
    subject = 'Quick question'
    body = raw.strip()
    lines = raw.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.upper().startswith('SUBJECT:'):
            subject = stripped.split(':', 1)[1].strip() or subject
        if stripped.upper().startswith('BODY:'):
            body = '\n'.join(lines[i + 1:]).strip() or body
            break
    return subject, body


def _lead_context(lead: Lead) -> str:
    """The lead's details for a prompt. Name and company come from an uploaded
    file and the research notes from the open web, so all are wrapped as data."""
    research_summary = None
    if isinstance(lead.research, dict):
        research_summary = lead.research.get('summary')
    parts = [f'Name: {untrusted.wrap("lead name", lead.name, 120)}', f'Email: {lead.email}']
    if lead.company_name:
        parts.append(f'Company: {untrusted.wrap("lead company", lead.company_name, 160)}')
    parts.append(f'Timezone: {lead.timezone or "unknown"}')
    # Extra columns from the rep's own file (Title, Notes, ...). The rep wrote
    # these, so they're the most reliable personalization we have.
    file_fields = [
        f'{untrusted.sanitize(key, 40)}: {untrusted.sanitize(value, 300)}'
        for key, value in list((lead.raw_data or {}).items())[:12]
        if value not in (None, '')
    ]
    if file_fields:
        parts.append(f'From the rep\'s own file: {untrusted.wrap("rep file columns", chr(10).join(file_fields), 1500)}')
    if research_summary:
        parts.append(f'Research notes: {untrusted.wrap("web research", research_summary, 1800)}')
    else:
        parts.append('Research notes: none available')
    return '\n'.join(parts)


def _thread_context(messages: list[LeadMessage]) -> str:
    """The email thread so far. Inbound messages were written by the lead."""
    if not messages:
        return 'No prior messages.'
    lines = []
    for m in messages:
        source = 'lead reply' if m.direction == 'inbound' else 'earlier email'
        subject = untrusted.sanitize(m.subject or '(no subject)', 160)
        lines.append(f'[{m.direction}/{m.kind}] {subject}: {untrusted.wrap(source, m.body, 300)}')
    return '\n'.join(lines)


async def generate_draft(
    db: AsyncSession,
    *,
    lead: Lead,
    user_id: UUID,
    kind: LeadMessageKind = 'initial',
) -> LeadMessage:
    """Draft an email, persist it, and open the approval gate for it."""
    llm = get_llm()

    if kind == 'followup':
        prior = await lead_messages_repo.list_for_lead(db, lead_id=lead.id, user_id=user_id)
        system_prompt = _FOLLOWUP_SYSTEM_PROMPT
        user_content = f'Lead:\n{_lead_context(lead)}\n\nThread so far:\n{_thread_context(prior)}'
    else:
        system_prompt = _INITIAL_SYSTEM_PROMPT
        user_content = f'Lead:\n{_lead_context(lead)}'

    response = await llm.ainvoke(
        [SystemMessage(content=system_prompt), HumanMessage(content=user_content)]
    )
    raw = response.content if hasattr(response, 'content') else str(response)
    subject, body = _parse_draft(raw if isinstance(raw, str) else str(raw))

    problems = draft_lint.find_problems(subject, body, kind=kind)
    must_fix = draft_lint.blocking(problems)
    if must_fix:
        # Unfinished text must not reach the approval queue if one retry can fix it.
        feedback = 'Fix these problems and write the email again: ' + '; '.join(p.detail for p in must_fix)
        retry = await llm.ainvoke([
            SystemMessage(content=system_prompt), HumanMessage(content=user_content),
            AIMessage(content=raw if isinstance(raw, str) else str(raw)), HumanMessage(content=feedback),
        ])
        raw = retry.content if hasattr(retry, 'content') else str(retry)
        subject, body = _parse_draft(raw if isinstance(raw, str) else str(raw))
        problems = draft_lint.find_problems(subject, body, kind=kind)
    for p in problems:
        log.warning('lead_drafting: draft for lead %s has a %s problem (%s): %s',
                    lead.id, p.severity, p.code, p.detail)

    audit_row = await crm_proposals.record_proposal(
        user_id=user_id,
        provider='gmail',
        action='send_email',
        payload={'to': lead.email, 'subject': subject, 'body': body},
        lead_id=lead.id,
    )

    message = await lead_messages_repo.create(
        db,
        user_id=user_id,
        lead_id=lead.id,
        direction='outbound',
        kind=kind,
        subject=subject,
        body=body,
        status='pending_approval',
        crm_audit_id=audit_row.id,
    )

    await leads_repo.update_status(db, lead=lead, status='pending_approval')
    return message


def _format_free_slots(
    raw_json: str, limit: int = 3, *, lead_timezone: Optional[str] = None,
) -> Optional[str]:
    """Turn `calendar_find_free_slots`'s JSON into a short readable list.

    Every slot used to be labeled only in the sender's own calendar
    timezone -- a bare "9:00 AM" has no stated frame of reference for a
    lead on the other side of the world, and nothing anywhere knew the
    lead's timezone to even notice the gap. When `lead_timezone` is
    known (see services.lead_timezone), each slot is labeled in BOTH
    timezones explicitly so there's no ambiguity about whose 9 AM it is.

    Returns None on any error/empty-result/not-connected case so the
    caller can fall back to asking the lead for their availability
    instead of inventing times.
    """
    try:
        data = json.loads(raw_json)
    except (TypeError, json.JSONDecodeError):
        return None
    slots = data.get('free_slots') if isinstance(data, dict) else None
    if not slots:
        return None
    sender_tz_name = data.get('calendar_timezone')
    lead_tz = None
    if lead_timezone:
        try:
            lead_tz = ZoneInfo(lead_timezone)
        except ZoneInfoNotFoundError:
            lead_tz = None
    lines = []
    for s in slots[:limit]:
        line = f'- {s["date"]} at {s["time"]}'
        if sender_tz_name:
            line += f' ({sender_tz_name} time)'
        if lead_tz is not None:
            try:
                local = datetime.fromisoformat(s['start']).astimezone(lead_tz)
                line += f' -- {local.strftime("%A, %B %d at %I:%M %p")} ({lead_timezone} time)'
            except (KeyError, ValueError):
                pass
        lines.append(line)
    return '\n'.join(lines)


async def _extract_meeting_time(
    llm, *, reply_body: str, lead_timezone: Optional[str] = None,
) -> Optional[dict]:
    """LLM-extract a concrete {start: datetime, duration_minutes: int} from
    a reply, or None if nothing specific enough was found. Never raises.

    A lead stating "2pm Thursday" means 2pm in THEIR local time, not the
    sender's -- found via code review (not yet observed live) while
    auditing the rest of the timezone work: this used to extract a bare
    naive datetime with no timezone attached at all, which
    `calendar_create_event` then tagged with the SENDER's own calendar
    timezone (correct behavior for *that* function, given a naive
    string -- the bug is further up the chain, in never supplying an
    aware one). A lead in Tokyo proposing "2pm" could have ended up with
    a real calendar invite booked for 2pm in the rep's own timezone --
    hours away from what the lead actually agreed to.

    When `lead_timezone` is known, "today" is computed in that timezone
    (so "tomorrow" means the lead's tomorrow, not the server's UTC one)
    and the returned `start` is timezone-aware in that zone, so
    `.isoformat()` carries the correct UTC offset through to the
    calendar event -- `calendar_create_event` already honors an explicit
    offset in the string as-is. When unknown, behavior is unchanged
    (naive datetime, calendar tags it with the sender's own timezone --
    the best available guess, same as before this fix).
    """
    tz = None
    if lead_timezone:
        try:
            tz = ZoneInfo(lead_timezone)
        except ZoneInfoNotFoundError:
            tz = None
    now = datetime.now(tz) if tz else datetime.now(timezone.utc)
    timezone_note = (
        f'. The lead is in the {lead_timezone} timezone -- "today" above is '
        'already that timezone\'s date' if tz else ''
    )
    prompt = _EXTRACT_MEETING_TIME_PROMPT_TEMPLATE.format(
        today=now.strftime('%Y-%m-%d'), weekday=now.strftime('%A'),
        timezone_note=timezone_note,
    )
    try:
        response = await llm.ainvoke(
            [SystemMessage(content=prompt), HumanMessage(content=untrusted.wrap('lead reply', reply_body, 1500))]
        )
        raw = response.content if hasattr(response, 'content') else str(response)
        raw = (raw if isinstance(raw, str) else str(raw)).strip()
        if raw.lower() == 'null':
            return None
        parsed = json.loads(raw)
        start = datetime.fromisoformat(parsed['start'])
        if tz is not None:
            start = start.replace(tzinfo=tz)
        duration = int(parsed.get('duration_minutes', 30))
        return {'start': start, 'duration_minutes': duration}
    except Exception:
        log.exception('lead_drafting: could not extract a meeting time from reply')
        return None


async def generate_reply_response(
    db: AsyncSession,
    *,
    lead: Lead,
    reply_message: LeadMessage,
    user_id: UUID,
    intent: ReplyIntent,
) -> Optional[LeadMessage]:
    """Draft the right next move after an inbound reply is classified.

    `interested` gets a reply proposing real open slots; `meeting_time_proposed`
    gets a confirmation reply *and* a separate calendar-event proposal for
    that time (two independent approvals — confirming the email and
    actually booking the slot can each be edited or cancelled on their own).
    Returns the drafted outbound message, or None when nothing was drafted
    (not every intent warrants a draft — see `lead_reply_intent`).
    """
    llm = get_llm()
    prior = await lead_messages_repo.list_for_lead(db, lead_id=lead.id, user_id=user_id)
    thread = _thread_context(prior)

    if intent == 'meeting_time_proposed':
        extracted = await _extract_meeting_time(
            llm, reply_body=reply_message.body, lead_timezone=lead.timezone,
        )
        if extracted is None:
            log.info(
                'lead_drafting: could not pin down a meeting time for lead %s; '
                'leaving for manual follow-up', lead.id,
            )
            return None
        start_dt: datetime = extracted['start']
        end_dt = start_dt + timedelta(minutes=extracted['duration_minutes'])

        # Always state the timezone explicitly in the confirmation email --
        # when known, so the lead (and the human clicking Confirm on the
        # resulting calendar proposal) see unambiguous confirmation, not a
        # bare time; when unknown, so the human reviewing the pending
        # calendar event proposal has an explicit flag that the extracted
        # time was NOT converted from anything and may be wrong.
        time_label = f'{start_dt.strftime("%A, %B %d, %Y at %I:%M %p")}'
        time_label += f' ({lead.timezone})' if lead.timezone else ' (timezone not confirmed -- verify with the lead)'
        user_content = (
            f'Lead:\n{_lead_context(lead)}\n\nThread so far:\n{thread}\n\n'
            f'Confirmed time: {time_label}'
        )
        response = await llm.ainvoke(
            [SystemMessage(content=_REPLY_MEETING_CONFIRM_SYSTEM_PROMPT),
             HumanMessage(content=user_content)]
        )
        raw = response.content if hasattr(response, 'content') else str(response)
        subject, body = _parse_draft(raw if isinstance(raw, str) else str(raw))

        email_audit = await crm_proposals.record_proposal(
            user_id=user_id,
            provider='gmail',
            action='send_email',
            payload={'to': lead.email, 'subject': subject, 'body': body},
            lead_id=lead.id,
        )
        message = await lead_messages_repo.create(
            db,
            user_id=user_id,
            lead_id=lead.id,
            direction='outbound',
            kind='followup',
            subject=subject,
            body=body,
            status='pending_approval',
            crm_audit_id=email_audit.id,
        )

        event_title = f'Call with {lead.name}'
        if lead.company_name:
            event_title += f' ({lead.company_name})'
        event_description = (
            '' if lead.timezone
            # start_dt is naive here -- calendar_create_event will tag it
            # with the SENDER's own calendar timezone, which is only a
            # guess at what the lead actually meant. Flagged directly on
            # the proposal (not just the paired confirmation email) since
            # a human might review/confirm this card without re-reading
            # the email draft next to it.
            else (
                "Time extracted from the lead's reply with no confirmed "
                'timezone -- this is assumed to be in your own calendar '
                "timezone, which may not be what the lead meant. Verify "
                'before confirming.'
            )
        )
        await crm_proposals.record_proposal(
            user_id=user_id,
            provider='calendar',
            action='create_event',
            payload={
                'title': event_title,
                'start_time': start_dt.isoformat(),
                'end_time': end_dt.isoformat(),
                'description': event_description,
                'attendees': lead.email,
            },
            lead_id=lead.id,
        )
        await leads_repo.update_status(db, lead=lead, status='pending_approval')
        return message

    if intent == 'interested':
        # user_id must be forwarded explicitly -- this is a bare function
        # call (`.func(...)`), not an agent tool invocation, so there is no
        # AgentRequestContext for the credential lookup to fall back on.
        # Without it this always resolved to the literal user 'default'
        # and returned "Calendar not connected" regardless of whether the
        # real user's calendar was connected -- confirmed live: the same
        # call with no user_id fails even when
        # google_auth_manager.is_authenticated('calendar', user_id) is
        # True. `_format_free_slots` then silently treats that error as
        # "no slots", so every "interested" reply's follow-up fell back to
        # asking the lead for their own availability instead of proposing
        # real open times from the connected calendar.
        raw_slots = calendar_find_free_slots.func(duration_minutes=30, days_ahead=7, user_id=str(user_id))
        slots_text = _format_free_slots(raw_slots, lead_timezone=lead.timezone)
        user_content = f'Lead:\n{_lead_context(lead)}\n\nThread so far:\n{thread}\n\n'
        user_content += (
            f'Available slots:\n{slots_text}' if slots_text
            else 'Available slots: none found — ask them for their availability instead.'
        )
        response = await llm.ainvoke(
            [SystemMessage(content=_REPLY_INTERESTED_SYSTEM_PROMPT),
             HumanMessage(content=user_content)]
        )
        raw = response.content if hasattr(response, 'content') else str(response)
        subject, body = _parse_draft(raw if isinstance(raw, str) else str(raw))

        audit_row = await crm_proposals.record_proposal(
            user_id=user_id,
            provider='gmail',
            action='send_email',
            payload={'to': lead.email, 'subject': subject, 'body': body},
            lead_id=lead.id,
        )
        message = await lead_messages_repo.create(
            db,
            user_id=user_id,
            lead_id=lead.id,
            direction='outbound',
            kind='followup',
            subject=subject,
            body=body,
            status='pending_approval',
            crm_audit_id=audit_row.id,
        )
        await leads_repo.update_status(db, lead=lead, status='pending_approval')
        return message

    # not_interested / out_of_office / unclear: no draft. Status changes for
    # not_interested are handled by the caller (lead_reply_sync), which also
    # owns deciding when classification runs at all.
    return None
