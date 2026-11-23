"""Lets the agent ask the UI to open the integration-connect popup.

Call this the moment another tool call fails because its integration isn't
connected yet, or the user directly asks to connect/integrate/authorize one.
It makes no external call and writes nothing, so it needs no confirmation
gate — it only emits a signal that `routers/chat.py` picks out of the tool
call stream and forwards to the frontend as an `integration_connect_requested`
SSE event (see `IntegrationConnectPopup`).
"""

from __future__ import annotations

import json

from langchain_core.tools import tool


# Every OAuth-connectable integration's tool module returns an error
# containing "not connected" when its credentials are missing (e.g.
# `integrations/gmail/tools.py`'s "Error: Gmail not connected..."). Stripe
# is excluded: it's key-based, not OAuth, and already has its own modal.
_VALID_PROVIDERS = {
    'hubspot', 'salesforce', 'calendar', 'gmail', 'drive', 'slack', 'notion',
}


@tool
def request_integration_connect(provider: str) -> str:
    """Open the UI's connect popup for an external integration.

    Args:
        provider: one of hubspot, salesforce, calendar, gmail, drive, slack,
            notion — the same lowercase slug the failing tool's own name
            implies (e.g. a failed gmail_send_email call means "gmail").

    Returns:
        A JSON string the backend parses into a UI signal.
    """
    normalized = provider.strip().lower()
    if normalized not in _VALID_PROVIDERS:
        return json.dumps({
            'status': 'error',
            'error': f'Unknown provider {provider!r}. Must be one of: {sorted(_VALID_PROVIDERS)}',
        })
    return json.dumps({'status': 'integration_connect_requested', 'provider': normalized})
