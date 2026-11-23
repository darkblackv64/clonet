"""Tools for the shared project timeline.

`share_my_email_context` is what the assistant calls when someone asks to share
their emails about a deal; it only PROPOSES, and nothing is shared until approved.
(The executor that runs on approval lives in agents/context_executor.py.)
"""

from __future__ import annotations

import json

from langchain_core.tools import tool

from agents.context import get_agent_context
from services import context_share
from services.run_async import run_async as _run_async


async def _propose_impl(days: int) -> dict:
    ctx = get_agent_context()
    if ctx is None or ctx.deal_id is None:
        return {'error': 'Open a project first, then ask me to share your emails about it.'}
    try:
        out = await context_share.propose_email_share(
            user_id=ctx.user_id, deal_id=ctx.deal_id, days=days, session_id=ctx.session_id
        )
    except context_share.ContextShareError as exc:
        return {'error': str(exc)}
    if out.get('empty'):
        return {'status': 'nothing_to_share', 'message': out['message']}
    return {
        'status': 'confirmation_required', 'audit_id': out['audit_id'], 'provider': 'clonett',
        'action': 'share_context', 'summary': out['summary'], 'preview': out['items'][:10],
        'agent_hint': (
            'Tell the user how many summaries are ready and that they can review and approve '
            'them in the card. Nothing is shared until they approve. Do not repeat the emails.'
        ),
    }


@tool
def share_my_email_context(days: int = 30) -> str:
    """Share the user's OWN emails about this project's customer with the project team,
    as short summaries (never the emails themselves).

    Use when the user says things like "share my emails about this deal with the team",
    "put what I wrote to the customer on the project", or "bring my email context in".
    It searches the user's own Gmail for this customer, drafts summaries, and creates an
    approval card showing exactly what would be shared. Only available inside a project.

    Args:
        days: how far back to look (default 30, at most 180).
    """
    return json.dumps(_run_async(_propose_impl(days)), default=str)


CONTEXT_TOOLS = [share_my_email_context]
