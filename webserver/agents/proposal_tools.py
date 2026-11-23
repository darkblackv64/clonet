"""Proposal tool replacements for every CRM write.

Each tool here has the SAME signature and docstring philosophy as the
original write tool in `integrations/*/tools.py`, but its body never
touches the external API. Instead it persists a pending row in
`crm_audit_log` via `services.crm_proposals.record_proposal` and returns
a `[CONFIRMATION_REQUIRED]` token so the agent can explain the pending
action to the user.

The real write happens only when `routers/crm_confirmations.py` receives
`POST /crm/confirmations/{id}/confirm` and invokes
`services.crm_executors.execute(...)`.
"""

from __future__ import annotations

import json
from typing import Any
from typing import Optional
from uuid import UUID

from langchain_core.tools import tool

from agents.context import get_agent_context
from database.connection import create_scoped_session
from database.repositories import leads as leads_repo
from services import crm_proposals
from services.run_async import run_async as _run_async


_MISSING_CONTEXT_MESSAGE = (
    'Error: no authenticated user in context. Proposals can only be '
    'created inside an active chat session.'
)


async def _find_lead_id_by_email(user_id: UUID, email: str) -> Optional[UUID]:
    """Auto-link a gmail/calendar proposal to a matching backlog lead.

    Without this, a proposal made via free-form chat ("send Maria a
    follow-up", "schedule a call with Maria Thursday") never carries
    `lead_id` -- only the dedicated backlog drafting path
    (services.lead_drafting) ever set it, since it builds the proposal
    directly rather than through these agent tools. That meant a lead
    discussed naturally in chat rather than through the backlog UI's own
    buttons never got its status updated, its reply thread tracked, or
    (the more serious case) auto-converted to a Deal when a meeting
    booked via chat actually executed -- services.lead_pipeline's hooks
    only fire for lead-linked proposals. Found via live testing while
    verifying the draft-email flow from a deal chat.

    Only auto-links for a single, unambiguous recipient -- a multi-
    recipient send isn't "the" lead follow-up. Runs on its own disposable
    DB connection (create_scoped_session, not get_session_factory) since
    this is called from a worker thread via run_async, not the main
    loop -- see create_scoped_session's docstring for why that distinction
    matters.
    """
    recipients = [e.strip().lower() for e in email.split(',') if e.strip()]
    if len(recipients) != 1:
        return None
    async with create_scoped_session() as db:
        lead = await leads_repo.get_by_email(db, user_id=user_id, email=recipients[0])
    return lead.id if lead else None


def _propose(
    provider: str,
    action: str,
    payload: dict[str, Any],
    *,
    lead_id: Optional[UUID] = None,
) -> str:
    """Common body: record a proposal row and return a token for the agent."""
    ctx = get_agent_context()
    if ctx is None:
        return _MISSING_CONTEXT_MESSAGE
    cleaned = {k: v for k, v in payload.items() if v not in (None, '', 0)}
    try:
        row = _run_async(
            crm_proposals.record_proposal(
                user_id=ctx.user_id,
                session_id=ctx.session_id,
                deal_id=ctx.deal_id,
                lead_id=lead_id,
                provider=provider,
                action=action,
                payload=cleaned,
            )
        )
    except ValueError as exc:
        return f'Error: {exc}'
    except Exception as exc:
        return f'Error recording proposal: {exc}'
    summary = crm_proposals.build_summary(provider, action, cleaned)
    superseded_id = getattr(row, 'superseded_audit_id', None)
    agent_hint = (
        'Tell the user what you are about to do in one short sentence and '
        'ask them to confirm in the panel. Do NOT pretend the action already '
        'happened — it has not yet.'
    )
    if superseded_id:
        agent_hint += (
            ' This replaces an earlier draft of the same thing you had not '
            'confirmed yet -- mention that the old one was replaced, not that '
            'a second, separate item was added.'
        )
    response: dict[str, Any] = {
        'status': 'confirmation_required',
        'audit_id': str(row.id),
        'provider': provider,
        'action': action,
        'summary': summary,
        'agent_hint': agent_hint,
    }
    if superseded_id:
        response['superseded_audit_id'] = str(superseded_id)
    return json.dumps(response)


# ---------------------------------------------------------------------------
# HubSpot
# ---------------------------------------------------------------------------


@tool
def hubspot_create_contact(
    email: str,
    first_name: str,
    last_name: str,
    company: str = '',
    phone: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a new contact in HubSpot (requires user confirmation).

    The action is NOT executed immediately: it is queued and the user must
    click "Confirm" in the chat UI. You will get a different tool result
    later (on the next turn) if it succeeds.

    Args:
        email: Contact email address (required)
        first_name: Contact first name (required)
        last_name: Contact last name (required)
        company: Company name (optional)
        phone: Phone number (optional)
    """
    return _propose('hubspot', 'create_contact', {
        'email': email,
        'first_name': first_name,
        'last_name': last_name,
        'company': company,
        'phone': phone,
    })


@tool
def hubspot_update_contact(
    contact_id: str,
    email: str = '',
    first_name: str = '',
    last_name: str = '',
    company: str = '',
    phone: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating an existing HubSpot contact (requires confirmation).

    Args:
        contact_id: HubSpot contact ID to update
        email: New email address (optional)
        first_name: New first name (optional)
        last_name: New last name (optional)
        company: New company name (optional)
        phone: New phone number (optional)
    """
    return _propose('hubspot', 'update_contact', {
        'contact_id': contact_id,
        'email': email,
        'first_name': first_name,
        'last_name': last_name,
        'company': company,
        'phone': phone,
    })


@tool
def hubspot_create_deal(
    name: str,
    amount: float,
    stage: str,
    pipeline: str = 'default',
    close_date: str = '',
    contact_id: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a new HubSpot deal (requires user confirmation).

    Args:
        name: Deal name (required)
        amount: Deal amount in dollars (required)
        stage: Deal stage ID (required, e.g. 'qualifiedtobuy')
        pipeline: Pipeline ID (default 'default')
        close_date: Expected close date (YYYY-MM-DD, optional)
        contact_id: Associated contact ID (optional)
    """
    return _propose('hubspot', 'create_deal', {
        'name': name,
        'amount': amount,
        'stage': stage,
        'pipeline': pipeline,
        'close_date': close_date,
        'contact_id': contact_id,
    })


@tool
def hubspot_update_deal(
    deal_id: str,
    name: str = '',
    amount: float = 0,
    stage: str = '',
    close_date: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating an existing HubSpot deal (requires confirmation).

    Args:
        deal_id: HubSpot deal ID to update
        name: New deal name (optional)
        amount: New amount (optional, 0 means no change)
        stage: New deal stage ID (optional)
        close_date: New close date YYYY-MM-DD (optional)
    """
    return _propose('hubspot', 'update_deal', {
        'deal_id': deal_id,
        'name': name,
        'amount': amount,
        'stage': stage,
        'close_date': close_date,
    })


# ---------------------------------------------------------------------------
# Salesforce
# ---------------------------------------------------------------------------


@tool
def salesforce_create_lead(
    first_name: str,
    last_name: str,
    company: str,
    email: str = '',
    phone: str = '',
    status: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a Salesforce lead (requires user confirmation).

    Args:
        first_name: Lead first name (required)
        last_name: Lead last name (required)
        company: Company name (required)
        email: Email address (optional)
        phone: Phone number (optional)
        status: Exact Status picklist value (optional). When omitted,
            Salesforce applies this org's own configured default -- never
            guess a literal default yourself, picklist values vary by org.
    """
    return _propose('salesforce', 'create_lead', {
        'first_name': first_name,
        'last_name': last_name,
        'company': company,
        'email': email,
        'phone': phone,
        'status': status,
    })


@tool
def salesforce_update_lead(
    lead_id: str,
    first_name: str = '',
    last_name: str = '',
    email: str = '',
    company: str = '',
    phone: str = '',
    status: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating a Salesforce lead (requires confirmation).

    Args:
        lead_id: Salesforce lead ID to update
        first_name: New first name (optional)
        last_name: New last name (optional)
        email: New email (optional)
        company: New company (optional)
        phone: New phone (optional)
        status: New lead status (optional)
    """
    return _propose('salesforce', 'update_lead', {
        'lead_id': lead_id,
        'first_name': first_name,
        'last_name': last_name,
        'email': email,
        'company': company,
        'phone': phone,
        'status': status,
    })


@tool
def salesforce_create_opportunity(
    name: str,
    amount: float,
    stage_name: str,
    close_date: str,
    account_id: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a Salesforce opportunity (requires confirmation).

    Args:
        name: Opportunity name (required)
        amount: Deal amount in dollars (required)
        stage_name: Stage name (required, e.g. 'Prospecting')
        close_date: Close date YYYY-MM-DD (required)
        account_id: Associated account ID (optional)
    """
    return _propose('salesforce', 'create_opportunity', {
        'name': name,
        'amount': amount,
        'stage_name': stage_name,
        'close_date': close_date,
        'account_id': account_id,
    })


@tool
def salesforce_update_opportunity(
    opportunity_id: str,
    name: str = '',
    amount: float = 0,
    stage_name: str = '',
    close_date: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating a Salesforce opportunity (requires confirmation).

    Args:
        opportunity_id: Salesforce opportunity ID to update
        name: New name (optional)
        amount: New amount (optional, 0 means no change)
        stage_name: New stage name (optional)
        close_date: New close date YYYY-MM-DD (optional)
    """
    return _propose('salesforce', 'update_opportunity', {
        'opportunity_id': opportunity_id,
        'name': name,
        'amount': amount,
        'stage_name': stage_name,
        'close_date': close_date,
    })


@tool
def salesforce_create_account(
    name: str,
    industry: str = '',
    website: str = '',
    phone: str = '',
    billing_city: str = '',
    billing_country: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a Salesforce account (requires confirmation).

    Args:
        name: Account/company name (required)
        industry: Exact Industry picklist value (optional)
        website: Website URL (optional)
        phone: Phone number (optional)
        billing_city: Billing city (optional)
        billing_country: Full country name, e.g. "United States" -- not an
            abbreviation like "USA" (optional)
    """
    return _propose('salesforce', 'create_account', {
        'name': name,
        'industry': industry,
        'website': website,
        'phone': phone,
        'billing_city': billing_city,
        'billing_country': billing_country,
    })


@tool
def salesforce_update_account(
    account_id: str,
    name: str = '',
    industry: str = '',
    website: str = '',
    phone: str = '',
    billing_city: str = '',
    billing_country: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating a Salesforce account (requires confirmation).

    Args:
        account_id: Salesforce account ID to update
        name: New name (optional)
        industry: New exact Industry picklist value (optional)
        website: New website URL (optional)
        phone: New phone number (optional)
        billing_city: New billing city (optional)
        billing_country: New full country name (optional)
    """
    return _propose('salesforce', 'update_account', {
        'account_id': account_id,
        'name': name,
        'industry': industry,
        'website': website,
        'phone': phone,
        'billing_city': billing_city,
        'billing_country': billing_country,
    })


@tool
def salesforce_create_contact(
    last_name: str,
    first_name: str = '',
    email: str = '',
    phone: str = '',
    title: str = '',
    account_id: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a Salesforce contact (requires confirmation).

    A Contact is a person already tied to an Account -- distinct from a
    Lead, which is an unqualified prospect. Use salesforce_create_lead
    instead unless the person is explicitly described as an existing
    customer/account contact.

    Args:
        last_name: Last name (required)
        first_name: First name (optional)
        email: Email address (optional)
        phone: Phone number (optional)
        title: Job title (optional)
        account_id: Associated account ID (optional, but normally expected --
            search accounts first to find it)
    """
    return _propose('salesforce', 'create_contact', {
        'last_name': last_name,
        'first_name': first_name,
        'email': email,
        'phone': phone,
        'title': title,
        'account_id': account_id,
    })


@tool
def salesforce_update_contact(
    contact_id: str,
    first_name: str = '',
    last_name: str = '',
    email: str = '',
    phone: str = '',
    title: str = '',
    account_id: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating a Salesforce contact (requires confirmation).

    Args:
        contact_id: Salesforce contact ID to update
        first_name: New first name (optional)
        last_name: New last name (optional)
        email: New email (optional)
        phone: New phone (optional)
        title: New job title (optional)
        account_id: New associated account ID (optional)
    """
    return _propose('salesforce', 'update_contact', {
        'contact_id': contact_id,
        'first_name': first_name,
        'last_name': last_name,
        'email': email,
        'phone': phone,
        'title': title,
        'account_id': account_id,
    })


# ---------------------------------------------------------------------------
# Notion
# ---------------------------------------------------------------------------


@tool
def notion_create_page(
    parent_id: str,
    parent_type: str,
    title: str,
    content: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a new Notion page (requires user confirmation).

    Args:
        parent_id: Parent page or database ID
        parent_type: Either 'page_id' or 'database_id'
        title: Page title (required)
        content: Page content as plain text (optional)
    """
    return _propose('notion', 'create_page', {
        'parent_id': parent_id,
        'parent_type': parent_type,
        'title': title,
        'content': content,
    })


@tool
def notion_update_page(
    page_id: str,
    title: str = '',
    archived: bool = False,
    user_id: str = 'default',
) -> str:
    """Propose updating a Notion page (requires confirmation).

    Args:
        page_id: Notion page ID to update
        title: New page title (optional)
        archived: Set True to archive the page (optional)
    """
    return _propose('notion', 'update_page', {
        'page_id': page_id,
        'title': title,
        'archived': archived,
    })


@tool
def notion_create_database_item(
    database_id: str,
    properties: str,
    user_id: str = 'default',
) -> str:
    """Propose creating an item in a Notion database (requires confirmation).

    Args:
        database_id: Notion database ID
        properties: JSON string with property values matching the DB schema
    """
    return _propose('notion', 'create_database_item', {
        'database_id': database_id,
        'properties': properties,
    })


@tool
def notion_update_database_item(
    item_id: str,
    properties: str,
    user_id: str = 'default',
) -> str:
    """Propose updating an item in a Notion database (requires confirmation).

    Args:
        item_id: Notion page/item ID to update
        properties: JSON string with property values to update
    """
    return _propose('notion', 'update_database_item', {
        'item_id': item_id,
        'properties': properties,
    })


@tool
def notion_create_database(
    parent_page_id: str,
    title: str,
    properties: str,
    user_id: str = 'default',
) -> str:
    """Propose creating a new Notion database under a page (requires confirmation).

    Args:
        parent_page_id: The page this database lives under (a database
            cannot be created at the workspace root)
        title: Database title
        properties: JSON string of Notion property-schema definitions.
            Must include exactly one "title"-type property, e.g.
            {"Name": {"title": {}}, "Stage": {"select": {"options": [...]}}}
    """
    return _propose('notion', 'create_database', {
        'parent_page_id': parent_page_id,
        'title': title,
        'properties': properties,
    })


@tool
def notion_update_database(
    database_id: str,
    title: str = '',
    properties: str = '',
    user_id: str = 'default',
) -> str:
    """Propose renaming a Notion database and/or changing its schema (requires confirmation).

    Args:
        database_id: Notion database ID (a data source ID from search
            results also works)
        title: New title (optional)
        properties: JSON string of property-schema changes to add or
            modify, e.g. {"Priority": {"number": {}}} (optional)
    """
    return _propose('notion', 'update_database', {
        'database_id': database_id,
        'title': title,
        'properties': properties,
    })


@tool
def notion_append_content(
    page_id: str,
    content: str,
    block_type: str = 'paragraph',
    user_id: str = 'default',
) -> str:
    """Propose appending content to a Notion page (requires confirmation).

    Args:
        page_id: Notion page ID to append to
        content: Text content to append
        block_type: 'paragraph' | 'heading_1' | 'heading_2' | 'heading_3' | 'bulleted_list_item'
    """
    return _propose('notion', 'append_content', {
        'page_id': page_id,
        'content': content,
        'block_type': block_type,
    })


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------


@tool
def slack_send_message(
    channel: str,
    text: str,
    user_id: str = 'default',
) -> str:
    """Propose sending a Slack message (requires confirmation).

    Args:
        channel: Channel name (with or without '#') or a raw channel ID
        text: Message text
    """
    return _propose('slack', 'send_message', {
        'channel': channel,
        'text': text,
    })


# ---------------------------------------------------------------------------
# Google Calendar
# ---------------------------------------------------------------------------


@tool
def calendar_create_event(
    title: str,
    start_time: str,
    end_time: str,
    description: str = '',
    location: str = '',
    attendees: str = '',
    user_id: str = 'default',
) -> str:
    """Propose creating a Google Calendar event (requires confirmation).

    Args:
        title: Event title
        start_time: Start time ISO (e.g. '2024-01-15T10:00:00')
        end_time: End time ISO
        description: Event description (optional)
        location: Event location (optional)
        attendees: Comma-separated emails (optional)
    """
    ctx = get_agent_context()
    lead_id = _run_async(_find_lead_id_by_email(ctx.user_id, attendees)) if ctx and attendees else None
    return _propose('calendar', 'create_event', {
        'title': title,
        'start_time': start_time,
        'end_time': end_time,
        'description': description,
        'location': location,
        'attendees': attendees,
    }, lead_id=lead_id)


@tool
def calendar_update_event(
    event_id: str,
    title: str = '',
    start_time: str = '',
    end_time: str = '',
    description: str = '',
    location: str = '',
    user_id: str = 'default',
) -> str:
    """Propose updating a Google Calendar event (requires confirmation).

    Args:
        event_id: Calendar event ID
        title: New title (optional)
        start_time: New start ISO (optional)
        end_time: New end ISO (optional)
        description: New description (optional)
        location: New location (optional)
    """
    return _propose('calendar', 'update_event', {
        'event_id': event_id,
        'title': title,
        'start_time': start_time,
        'end_time': end_time,
        'description': description,
        'location': location,
    })


@tool
def calendar_delete_event(
    event_id: str,
    user_id: str = 'default',
) -> str:
    """Propose deleting a Google Calendar event (requires confirmation).

    Args:
        event_id: Calendar event ID to delete
    """
    return _propose('calendar', 'delete_event', {
        'event_id': event_id,
    })


# ---------------------------------------------------------------------------
# Gmail
# ---------------------------------------------------------------------------


@tool
def gmail_create_draft(
    to: str,
    subject: str,
    body: str,
    user_id: str = 'default',
) -> str:
    """Propose creating a Gmail draft (requires user confirmation).

    Args:
        to: Recipient email address
        subject: Email subject
        body: Email body (plain text)
    """
    ctx = get_agent_context()
    lead_id = _run_async(_find_lead_id_by_email(ctx.user_id, to)) if ctx else None
    return _propose('gmail', 'create_draft', {
        'to': to,
        'subject': subject,
        'body': body,
    }, lead_id=lead_id)


@tool
def gmail_send_email(
    to: str,
    subject: str,
    body: str,
    user_id: str = 'default',
) -> str:
    """Propose sending an email via Gmail (requires user confirmation).

    Args:
        to: Recipient email address (comma-separated for multiple)
        subject: Email subject
        body: Email body (plain text)
    """
    ctx = get_agent_context()
    lead_id = _run_async(_find_lead_id_by_email(ctx.user_id, to)) if ctx else None
    return _propose('gmail', 'send_email', {
        'to': to,
        'subject': subject,
        'body': body,
    }, lead_id=lead_id)


# Subset handed to the crm-agent subagent (agents/orchestrator.py) --
# HubSpot + Salesforce are the two providers it owns. Kept as its own list
# (rather than filtering PROPOSAL_TOOLS by name at the call site) so the
# grouping is explicit and doesn't drift if a provider's write tools change.
CRM_PROPOSAL_TOOLS = [
    hubspot_create_contact,
    hubspot_update_contact,
    hubspot_create_deal,
    hubspot_update_deal,
    salesforce_create_lead,
    salesforce_update_lead,
    salesforce_create_opportunity,
    salesforce_update_opportunity,
    salesforce_create_account,
    salesforce_update_account,
    salesforce_create_contact,
    salesforce_update_contact,
]


# Subset handed to the email-calendar-agent subagent -- Gmail + Calendar.
# Same rationale as CRM_PROPOSAL_TOOLS above.
EMAIL_CALENDAR_PROPOSAL_TOOLS = [
    gmail_create_draft,
    gmail_send_email,
    calendar_create_event,
    calendar_update_event,
    calendar_delete_event,
]


# Subset handed to the workspace-agent subagent -- Slack + Notion + Drive
# (Drive has no write tools of its own). Same rationale as
# CRM_PROPOSAL_TOOLS above.
WORKSPACE_PROPOSAL_TOOLS = [
    notion_create_page,
    notion_update_page,
    notion_create_database,
    notion_update_database,
    notion_create_database_item,
    notion_update_database_item,
    notion_append_content,
    slack_send_message,
]


# Single canonical list of every write tool across every provider --
# `_read_only()` in agents/orchestrator.py filters any raw write tool whose
# name appears here, regardless of which agent/subagent's tool list it's
# building, so this must stay the full set even as providers get split out
# into their own subagents.
PROPOSAL_TOOLS = CRM_PROPOSAL_TOOLS + EMAIL_CALENDAR_PROPOSAL_TOOLS + WORKSPACE_PROPOSAL_TOOLS


PROPOSAL_TOOL_NAMES: frozenset[str] = frozenset(t.name for t in PROPOSAL_TOOLS)
