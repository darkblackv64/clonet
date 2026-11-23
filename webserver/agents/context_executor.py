"""The executor that runs when a person APPROVES sharing summaries on a project.

Registered in services.crm_executors; never handed to the model. It writes as the
person who approved (taken from the request context, not from the payload), so a
payload cannot attribute items to someone else.
"""

from __future__ import annotations

import json

from langchain_core.tools import tool

from agents.context import get_agent_context
from database.connection import create_scoped_session
from database.repositories import deal_context
from services.run_async import run_async as _run_async


async def _share_impl(items: list) -> dict:
    ctx = get_agent_context()
    if ctx is None or ctx.deal_id is None:
        return {'error': 'Nothing to share into: this only works inside a project.'}
    async with create_scoped_session() as db:
        added = await deal_context.add_items(
            db, deal_id=ctx.deal_id, author_id=ctx.user_id,
            items=[i for i in items if isinstance(i, dict)],
        )
    return {'shared': added}


@tool
def clonett_share_context(items: list, company: str = '') -> str:
    """EXECUTOR ONLY, runs after the person approves. Stores the approved summaries on
    the project timeline, attributed to the person who approved them."""
    return json.dumps(_run_async(_share_impl(items)))
