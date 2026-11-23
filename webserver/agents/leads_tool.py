"""Gives the agent visibility into Clonett's own leads/backlog pipeline.

Live testing this session found a real gap: asking the chat "what's
pending my approval" or "what happened with <lead>" had no tool to
answer from at all, so the agent guessed at an unrelated external CRM
(Salesforce) and popped an irrelevant connect dialog instead. These three
tools close that gap. All read-only -- the actual writes (draft, send,
convert to deal) already go through the existing propose/approve pipeline
and its own tools/UI; this is purely so the agent can see and talk about
that pipeline's state.

These three tools run via `run_async` on a worker thread's own disposable
event loop, never the main FastAPI loop -- they must use
`database.connection.create_scoped_session`, NOT `get_session_factory`,
whose shared engine is only safe from the one loop that owns it. See
`create_scoped_session`'s docstring: using the shared engine from here
was found live to corrupt the main loop's connection pool, surfacing as
an unrelated query crashing minutes later -- or, worse, silently
returning a wrong result.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool

from agents.context import get_agent_context
from database.connection import create_scoped_session
from database.models import Lead
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo
from services import crm_proposals
from services.run_async import run_async as _run_async


def _lead_summary(lead: Lead) -> dict[str, Any]:
    return {
        'id': str(lead.id),
        'name': lead.name,
        'company': lead.company_name,
        'email': lead.email,
        'status': lead.status,
        'priority_score': lead.priority_score,
        'deal_id': str(lead.deal_id) if lead.deal_id else None,
        'last_contacted_at': lead.last_contacted_at.isoformat() if lead.last_contacted_at else None,
    }


async def _search_leads_impl(query: str, status: str) -> dict[str, Any]:
    ctx = get_agent_context()
    if ctx is None:
        return {'error': 'search_leads is only available inside a chat session.'}
    async with create_scoped_session() as db:
        leads = await leads_repo.list_for_user(
            db, user_id=ctx.user_id, status=status or None, limit=200,
        )
    needle = query.strip().lower()
    if needle:
        leads = [
            lead for lead in leads
            if needle in lead.name.lower()
            or needle in lead.email.lower()
            or (lead.company_name and needle in lead.company_name.lower())
        ]
    return {
        'total_matching': len(leads),
        'leads': [_lead_summary(lead) for lead in leads[:25]],
    }


@tool
def search_leads(query: str = '', status: str = '') -> str:
    """Search Clonett's own lead/backlog pipeline -- NOT HubSpot or Salesforce.

    Use this whenever the user asks about "my leads", "the backlog", "who's
    waiting on a reply", or names someone you don't recognize from an
    external CRM -- check here before assuming HubSpot/Salesforce or
    offering to connect one.

    Args:
        query: substring match against lead name, email, or company
            (case-insensitive). Leave empty to skip text filtering.
        status: optional exact status filter -- one of new, invalid_email,
            ready, drafted, pending_approval, sent, replied, bounced,
            do_not_contact, closed, converted. Leave empty for all.

    Returns:
        JSON with matching leads: id, name, company, email, status,
        priority_score, deal_id (if converted), last_contacted_at.
    """
    result = _run_async(_search_leads_impl(query, status))
    return json.dumps(result, default=str)[:4000]


async def _get_lead_detail_impl(name_or_email: str) -> dict[str, Any]:
    ctx = get_agent_context()
    if ctx is None:
        return {'error': 'get_lead_detail is only available inside a chat session.'}
    needle = name_or_email.strip().lower()
    async with create_scoped_session() as db:
        leads = await leads_repo.list_for_user(db, user_id=ctx.user_id, limit=500)
        matches = [
            lead for lead in leads
            if needle == lead.email.lower() or needle in lead.name.lower()
        ]
        if not matches:
            return {'error': f'No lead found matching "{name_or_email}".'}
        if len(matches) > 1:
            return {
                'ambiguous': True,
                'candidates': [_lead_summary(lead) for lead in matches[:10]],
            }
        lead = matches[0]
        messages = await lead_messages_repo.list_for_lead(
            db, lead_id=lead.id, user_id=ctx.user_id,
        )
    return {
        **_lead_summary(lead),
        'research_summary': (lead.research or {}).get('summary') if lead.research else None,
        'thread': [
            {
                'direction': m.direction,
                'kind': m.kind,
                'status': m.status,
                'subject': m.subject,
                'body_preview': m.body[:300],
                'created_at': m.created_at.isoformat(),
            }
            for m in messages
        ],
    }


@tool
def get_lead_detail(name_or_email: str) -> str:
    """Get full detail on one Clonett lead -- NOT HubSpot or Salesforce.

    Use this to answer "what's the status with <name>", "did <name> ever
    reply", "what happened with <lead>" -- check here before assuming an
    external CRM. Returns the lead's status, priority, linked deal (if
    converted), and its entire message thread (drafts sent, replies
    received). If the name matches more than one lead, returns a short
    list to disambiguate instead of guessing which one was meant.

    Args:
        name_or_email: the lead's name (partial match ok) or exact email.
    """
    result = _run_async(_get_lead_detail_impl(name_or_email))
    return json.dumps(result, default=str)[:4000]


async def _list_pending_approvals_impl() -> dict[str, Any]:
    ctx = get_agent_context()
    if ctx is None:
        return {'error': 'list_pending_approvals is only available inside a chat session.'}
    async with create_scoped_session() as db:
        rows = await crm_audit_repo.list_for_user(
            db, user_id=ctx.user_id, status='pending', limit=50,
        )
    return {
        'total_pending': len(rows),
        'items': [
            {
                'id': str(row.id),
                'provider': row.provider,
                'action': row.action,
                'summary': crm_proposals.build_summary(row.provider, row.action, row.payload or {}),
                'lead_id': str(row.lead_id) if row.lead_id else None,
                'created_at': row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@tool
def list_pending_approvals() -> str:
    """List everything awaiting the user's approval in the Inbox right now.

    Covers every provider at once (Gmail sends, calendar events, CRM
    updates) -- use this for "what's waiting on me", "what's pending
    approval", "anything in my inbox", rather than asking which specific
    system they mean.
    """
    result = _run_async(_list_pending_approvals_impl())
    return json.dumps(result, default=str)[:4000]


LEADS_TOOLS = [search_leads, get_lead_detail, list_pending_approvals]
