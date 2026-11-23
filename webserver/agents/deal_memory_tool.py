"""LangChain tool that lets the agent refresh a deal's memory on demand.

Takes no arguments: reads the active deal/user from `AgentRequestContext`
which the chat router sets right before invoking the agent. Running the
tool outside a deal chat returns an informative message so the agent can
recover gracefully instead of raising.

We follow the existing project pattern of exposing a sync `@tool` that
drives an async coroutine via `services.run_async.run_async` (a fresh,
disposable event loop per call -- LangChain's agent runtime dispatches
sync tools to a worker thread, so this never conflicts with a running
loop; see that module's docstring for why it doesn't reuse/leak a loop
the way this file's own code used to).

Runs on a worker thread's own disposable loop, never the main FastAPI
loop -- must use `database.connection.create_scoped_session`, NOT
`get_session_factory`, whose shared engine is only safe from the one
loop that owns it (see that function's docstring for the live-confirmed
corruption this caused when `agents/leads_tool.py` made the same
mistake).
"""

from __future__ import annotations

import json

from langchain_core.tools import tool

from agents.context import get_agent_context
from database.connection import create_scoped_session
from database.repositories import deals as deals_repo
from services import deal_memory as deal_memory_service
from services.run_async import run_async as _run_async


async def _refresh_impl() -> dict:
    ctx = get_agent_context()
    if ctx is None or ctx.deal_id is None:
        return {
            'ok': False,
            'message': (
                'refresh_deal_memory is only available inside a deal chat.'
            ),
        }
    async with create_scoped_session() as db:
        deal = await deals_repo.get_for_user(
            db,
            deal_id=ctx.deal_id,
            user_id=ctx.user_id,
        )
        if deal is None:
            return {
                'ok': False,
                'message': f'Deal {ctx.deal_id} not found for the current user.',
            }
        if not deal.company_name:
            return {
                'ok': False,
                'message': (
                    f'Deal "{deal.name}" has no company_name set; '
                    'memory cannot be refreshed.'
                ),
            }
        fresh = await deal_memory_service.build_memory(
            user_id=str(ctx.user_id),
            data_sources=list(deal.data_sources or []),
            company_name=deal.company_name,
        )
        # Never overwrite shared data with this person's connection errors.
        snapshot, kept = deal_memory_service.merge_refresh(deal.memory, fresh)
        await deals_repo.set_memory(db, deal=deal, memory=snapshot)
    return {
        'ok': True,
        'deal_id': str(ctx.deal_id),
        'sources_not_refreshed_kept_previous_data': kept,
        'sources_fetched': list(snapshot.keys()),
        'snapshot_preview': {
            source: _preview(payload)
            for source, payload in snapshot.items()
        },
    }


def _preview(payload: dict) -> dict:
    """Return a tiny summary of a source's payload for the agent's log."""
    if 'error' in payload:
        return {'error': payload['error']}
    preview: dict[str, object] = {}
    for key, value in payload.items():
        if isinstance(value, list):
            preview[key] = f'{len(value)} items'
        elif isinstance(value, (str, int, float, bool)) or value is None:
            preview[key] = value
        else:
            preview[key] = type(value).__name__
    return preview


@tool
def refresh_deal_memory() -> str:
    """Re-fetch the current deal's live context (CRM, emails, Slack mentions).

    Use this when the user explicitly asks for fresh data ("look again",
    "check now", "update memory") or when the stored snapshot is clearly
    too old or missing info they asked about. Returns a short JSON summary
    of what was refreshed. Only works inside a deal chat.
    """
    result = _run_async(_refresh_impl())
    return json.dumps(result, default=str)[:4000]
