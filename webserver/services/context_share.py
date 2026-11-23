"""Share what's in MY mail about this customer with the Project's team.

Why this exists: each person's Gmail is connected to them alone and a Project
deliberately stores no raw email (docs/12, decision 1). So a Project would only
ever "know" the CRM, and Carlos's assistant would not know what Ana wrote to the
customer. This closes the gap WITHOUT exposing inboxes:

  1. the person asks to share (a button, or "share my emails about this deal");
  2. we search THEIR OWN mailbox for the customer (contacts' addresses, company);
  3. a model turns each message (subject + snippet only, never the full body) into
     a one- or two-sentence business summary with no addresses or numbers;
  4. the person sees the list and approves it (the same confirm card as every other
     action); nothing is shared before that;
  5. approved items join the Project's timeline, labelled with who shared them. The
     author can withdraw them any time.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime
from datetime import timezone
from email.utils import parseaddr
from email.utils import parsedate_to_datetime
from typing import Any
from typing import Awaitable
from typing import Callable
from typing import Optional
from uuid import UUID

from agents.context import AgentRequestContext
from agents.context import use_agent_context
from database.connection import create_scoped_session
from database.models import CONTEXT_KINDS
from database.repositories import deal_context
from database.repositories import deals as deals_repo
from services import crm_proposals
from services import untrusted

log = logging.getLogger(__name__)

DEFAULT_DAYS = 30
MAX_DAYS = 180
MAX_EMAILS = 25

Gatherer = Callable[[UUID, UUID, str], Awaitable[list[dict[str, Any]]]]
Summarizer = Callable[[str, list[dict[str, Any]]], Awaitable[list[dict[str, Any]]]]


class ContextShareError(Exception):
    """Something the person can act on (not connected, nothing found, bad answer)."""


def contact_emails(memory: Optional[dict[str, Any]]) -> list[str]:
    """Customer contact addresses from the Project's CRM memory (hubspot/salesforce)."""
    found: list[str] = []
    for source in ('hubspot', 'salesforce'):
        payload = (memory or {}).get(source) or {}
        for contact in payload.get('contacts') or []:
            email = (contact or {}).get('email')
            if isinstance(email, str) and '@' in email and email.lower() not in found:
                found.append(email.lower())
    return found[:8]


def build_query(company: Optional[str], emails: list[str], days: int) -> str:
    """A Gmail search for this customer in the last `days` days."""
    days = max(1, min(int(days), MAX_DAYS))
    terms = [f'from:{e} OR to:{e}' for e in emails]
    if not terms and company:
        terms = [f'"{company.replace(chr(34), "")}"']
    if not terms:
        raise ContextShareError(
            'I need something to search for. Add the company name or a contact with an '
            'email address to this project first.'
        )
    return f'({" OR ".join(terms)}) newer_than:{days}d -in:drafts'


def message_ref(user_id: UUID, message_id: str) -> str:
    """A stable, non-reversible reference to one of THIS person's messages (so the
    same message is never shared twice)."""
    return hashlib.sha256(f'{user_id}:{message_id}'.encode()).hexdigest()[:32]


async def gather_gmail(user_id: UUID, deal_id: UUID, query: str) -> list[dict[str, Any]]:
    """Search the person's own Gmail. Runs the existing Gmail tool in a thread with
    the person's identity in context, exactly as the agent does."""
    from integrations.gmail.tools import gmail_search_emails

    def run() -> str:
        with use_agent_context(AgentRequestContext(user_id=user_id, deal_id=deal_id)):
            return gmail_search_emails.func(query=query, max_results=MAX_EMAILS, user_id=str(user_id))

    raw = await asyncio.to_thread(run)
    if raw.startswith('Error: Gmail not connected'):
        raise ContextShareError('Connect your Gmail in Settings first, then try again.')
    if raw.startswith('No emails found'):
        return []
    try:
        return list(json.loads(raw).get('emails') or [])
    except (ValueError, AttributeError):
        raise ContextShareError('Gmail did not answer as expected. Try again in a minute.')


def _when(date_header: str) -> datetime:
    try:
        d = parsedate_to_datetime(date_header)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)


def _display_name(header: str) -> str:
    name, addr = parseaddr(header or '')
    return (name or addr.split('@')[-1] or '').strip()


_SYSTEM = (
    'You turn business emails into short summaries for a sales team\'s shared project '
    'timeline. For each numbered email you get the date, who it was from and to, the '
    'subject and a short snippet. Return ONLY a JSON array. For each email that matters '
    'to this deal, one object: {"i": <number>, "kind": one of '
    f'{list(CONTEXT_KINDS)[:-1]}, "counterpart": <the customer-side person or company, no '
    'email address>, "summary": <one or two plain sentences: what was asked, offered, '
    'promised or decided>}. Rules: never include email addresses, phone numbers, links or '
    'quotes; do not invent anything the snippet does not say (if it is too thin, summarize '
    'the subject only); leave out emails that are personal, internal housekeeping, '
    'newsletters or unrelated to this customer. ' + untrusted.RULE
)


async def summarize_with_llm(company: str, emails: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from langchain_core.messages import HumanMessage
    from langchain_core.messages import SystemMessage

    from config import get_llm

    lines = []
    for n, e in enumerate(emails):
        lines.append(
            f'{n}. date: {e.get("date", "")}\n   from: {untrusted.sanitize(e.get("from"), 120)}\n'
            f'   to: {untrusted.sanitize(e.get("to"), 160)}\n'
            f'   {untrusted.wrap("email subject", e.get("subject"), 200)}\n'
            f'   {untrusted.wrap("email snippet", e.get("snippet"), 400)}'
        )
    prompt = f'Customer: {untrusted.sanitize(company, 120)}\n\nEmails:\n' + '\n'.join(lines)
    response = await get_llm().ainvoke([SystemMessage(content=_SYSTEM), HumanMessage(content=prompt)])
    text = response.content if isinstance(response.content, str) else str(response.content)
    match = re.search(r'\[.*\]', text, re.DOTALL)
    if not match:
        raise ContextShareError('I could not summarize those emails. Try again.')
    try:
        parsed = json.loads(match.group(0))
    except ValueError:
        raise ContextShareError('I could not summarize those emails. Try again.')
    return [p for p in parsed if isinstance(p, dict)]


def assemble_items(
    user_id: UUID, emails: list[dict[str, Any]], summaries: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Join the model's summaries back to the real messages by index, so dates and
    references always come from Gmail, never from the model."""
    items: list[dict[str, Any]] = []
    seen: set[int] = set()
    for s in summaries:
        try:
            idx = int(s.get('i'))
        except (TypeError, ValueError):
            continue
        if idx in seen or not 0 <= idx < len(emails) or not str(s.get('summary') or '').strip():
            continue
        seen.add(idx)
        e = emails[idx]
        kind = s.get('kind') if s.get('kind') in CONTEXT_KINDS else 'email'
        items.append({
            'source': 'gmail', 'kind': kind,
            'occurred_at': _when(e.get('date', '')).isoformat(),
            'counterpart': s.get('counterpart') or _display_name(e.get('from', '')),
            'summary': s.get('summary'),
            'source_ref': message_ref(user_id, str(e.get('id', ''))),
        })
    cleaned = [c for c in (deal_context.clean_item(i) for i in items) if c]
    cleaned.sort(key=lambda c: c['occurred_at'], reverse=True)
    return [{**c, 'occurred_at': c['occurred_at'].isoformat()} for c in cleaned]


async def propose_email_share(
    *,
    user_id: UUID,
    deal_id: UUID,
    days: int = DEFAULT_DAYS,
    session_id: Optional[UUID] = None,
    gather: Gatherer = gather_gmail,
    summarize: Summarizer = summarize_with_llm,
) -> dict[str, Any]:
    """Build the preview and record it as a pending approval. Returns
    {'audit_id', 'items', 'summary'} or {'empty': True, 'message': ...}."""
    async with create_scoped_session() as db:
        deal = await deals_repo.get_for_user(db, deal_id=deal_id, user_id=user_id)
        if deal is None:
            from database.repositories.deal_team import NotFoundError
            raise NotFoundError()
        company, memory = deal.company_name, deal.memory
        already = await deal_context.shared_refs(db, deal_id=deal_id, author_id=user_id, source='gmail')
    query = build_query(company, contact_emails(memory), days)
    emails = await gather(user_id, deal_id, query)
    fresh = [e for e in emails if message_ref(user_id, str(e.get('id', ''))) not in already]
    if not fresh:
        return {'empty': True, 'message': (
            'No new emails about this customer in that period.' if not emails
            else 'Everything I found in that period is already shared on this project.')}
    summaries = await summarize(company or 'this customer', fresh)
    items = assemble_items(user_id, fresh, summaries)
    if not items:
        return {'empty': True, 'message': 'I found emails, but none looked relevant to this deal.'}
    row = await crm_proposals.record_proposal(
        user_id=user_id, session_id=session_id, deal_id=deal_id,
        provider='clonett', action='share_context',
        payload={'items': items, 'company': company or ''},
    )
    return {
        'audit_id': str(row.id), 'items': items,
        'summary': crm_proposals.build_summary('clonett', 'share_context', {'items': items, 'company': company or ''}),
    }
