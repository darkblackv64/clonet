"""Registry of real CRM write executors, keyed by (provider, action).

These are the functions that actually hit the external APIs. The agent
NEVER calls them directly — they run only from the confirmation endpoint
after the user clicks "Confirm" in the UI.

We reuse the existing `@tool`-decorated write functions by calling their
underlying `.func` attribute. That way we don't duplicate auth checks,
service setup, or response formatting — we just parse the JSON string
the tool already produces.
"""

from __future__ import annotations

import json
from typing import Any
from typing import Callable

from agents.context_executor import clonett_share_context
from integrations.calendar.tools import calendar_create_event
from integrations.calendar.tools import calendar_delete_event
from integrations.calendar.tools import calendar_update_event
from integrations.gmail.tools import gmail_create_draft
from integrations.gmail.tools import gmail_send_email
from integrations.hubspot.tools import hubspot_create_contact
from integrations.hubspot.tools import hubspot_create_deal
from integrations.hubspot.tools import hubspot_update_contact
from integrations.hubspot.tools import hubspot_update_deal
from integrations.notion.tools import notion_append_content
from integrations.notion.tools import notion_create_database
from integrations.notion.tools import notion_create_database_item
from integrations.notion.tools import notion_create_page
from integrations.notion.tools import notion_update_database
from integrations.notion.tools import notion_update_database_item
from integrations.notion.tools import notion_update_page
from integrations.salesforce.tools import salesforce_create_account
from integrations.salesforce.tools import salesforce_create_contact
from integrations.salesforce.tools import salesforce_create_lead
from integrations.salesforce.tools import salesforce_create_opportunity
from integrations.salesforce.tools import salesforce_update_account
from integrations.salesforce.tools import salesforce_update_contact
from integrations.salesforce.tools import salesforce_update_lead
from integrations.salesforce.tools import salesforce_update_opportunity
from integrations.slack.tools import slack_send_message


class CrmExecutionError(Exception):
    """Raised when the underlying tool reports an error string."""


# (provider, action) -> LangChain tool whose `.func` we'll invoke.
_WRITE_TOOLS: dict[tuple[str, str], Any] = {
    ('hubspot', 'create_contact'): hubspot_create_contact,
    ('hubspot', 'update_contact'): hubspot_update_contact,
    ('hubspot', 'create_deal'): hubspot_create_deal,
    ('hubspot', 'update_deal'): hubspot_update_deal,
    ('salesforce', 'create_lead'): salesforce_create_lead,
    ('salesforce', 'update_lead'): salesforce_update_lead,
    ('salesforce', 'create_opportunity'): salesforce_create_opportunity,
    ('salesforce', 'update_opportunity'): salesforce_update_opportunity,
    ('salesforce', 'create_account'): salesforce_create_account,
    ('salesforce', 'update_account'): salesforce_update_account,
    ('salesforce', 'create_contact'): salesforce_create_contact,
    ('salesforce', 'update_contact'): salesforce_update_contact,
    ('notion', 'create_page'): notion_create_page,
    ('notion', 'update_page'): notion_update_page,
    ('notion', 'create_database'): notion_create_database,
    ('notion', 'update_database'): notion_update_database,
    ('notion', 'create_database_item'): notion_create_database_item,
    ('notion', 'update_database_item'): notion_update_database_item,
    ('notion', 'append_content'): notion_append_content,
    ('slack', 'send_message'): slack_send_message,
    ('calendar', 'create_event'): calendar_create_event,
    ('calendar', 'update_event'): calendar_update_event,
    ('calendar', 'delete_event'): calendar_delete_event,
    ('gmail', 'create_draft'): gmail_create_draft,
    ('gmail', 'send_email'): gmail_send_email,
    ('clonett', 'share_context'): clonett_share_context,
}


SUPPORTED_ACTIONS: list[tuple[str, str]] = sorted(_WRITE_TOOLS.keys())


def is_supported(provider: str, action: str) -> bool:
    """Whether (provider, action) has a registered executor."""
    return (provider, action) in _WRITE_TOOLS


def _looks_like_error(raw: str) -> bool:
    """Detect the conventional error strings our tool layer returns.

    Our write tools emit strings like 'Error: ...' or '<X> API error: ...'
    instead of raising. We convert those into proper exceptions so the
    audit log can store them with status='failed'.
    """
    head = raw.strip().split('\n', 1)[0]
    lower = head.lower()
    return (
        lower.startswith('error:')
        or 'api error' in lower
        or lower.startswith('gmail api error')
    )


def execute(provider: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Run the real CRM write for (provider, action) with the stored payload.

    Returns a dict (parsed JSON when possible, else `{'raw': <str>}`).
    Raises `CrmExecutionError` if the tool signals an error.
    """
    tool = _WRITE_TOOLS.get((provider, action))
    if tool is None:
        raise CrmExecutionError(f'Unsupported action: {provider}.{action}')

    func: Callable[..., str] = tool.func
    # Drop any reserved keys we don't want to let callers pass through
    # (e.g. 'user_id' is managed by the backend credential cache).
    safe_payload = {k: v for k, v in payload.items() if k != 'user_id'}

    try:
        raw = func(**safe_payload)
    except TypeError as exc:
        raise CrmExecutionError(f'Invalid payload for {provider}.{action}: {exc}')

    if not isinstance(raw, str):
        return {'raw': repr(raw)}
    if _looks_like_error(raw):
        raise CrmExecutionError(raw.strip())
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {'raw': raw}
