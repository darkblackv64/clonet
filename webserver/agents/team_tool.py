"""Assistant tools for "my projects" and (admins only) "my team's projects".

Both read the same data the Projects and Team overview screens show. The caller
is always the person typing (`AgentRequestContext.user_id`); an admin check is
done by the service, never trusted from the model's arguments.
"""

from __future__ import annotations

import json

from langchain_core.tools import tool

from agents.context import get_agent_context
from database.connection import create_scoped_session
from services import team_views
from services.run_async import run_async as _run_async

MAX_CHARS = 6000


def fit(result: dict, key: str = 'projects', limit: int = MAX_CHARS) -> str:
    """Serialize `result`, dropping rows from the end of `result[key]` until the JSON
    fits the budget. Cutting the string instead would hand the model broken JSON."""
    rows = list(result.get(key) or [])
    out = dict(result)
    text = json.dumps(out, default=str)
    while len(text) > limit and rows:
        rows.pop()
        out = {**result, key: rows, 'showing': len(rows), 'note': 'List shortened to fit; ask to narrow it down.'}
        text = json.dumps(out, default=str)
    return text[:limit]


_NO_CTX = {'error': 'This is only available inside a chat session.'}
_NOT_ADMIN = {
    'error': 'Only an admin of the team can ask about everyone\'s projects.',
    'hint': 'Use list_my_projects to see the projects you work yourself.',
}


async def _my_projects_impl(query: str, quiet_only: bool) -> dict:
    ctx = get_agent_context()
    if ctx is None:
        return _NO_CTX
    async with create_scoped_session() as db:
        return await team_views.my_projects(db, user_id=ctx.user_id, query=query, quiet_only=quiet_only)


@tool
def list_my_projects(query: str = '', quiet_only: bool = False) -> str:
    """List the Clonett projects the user works (owns or collaborates on).

    Use this for "which of my projects need attention", "what should I work on
    today", "what has gone quiet", "what did I just take over", or "what's the
    status of my deals" when no single project is open. Projects that have gone
    quiet come first.

    Args:
        query: optional text to match against project or company name.
        quiet_only: true to list only projects with no activity for 7+ days.

    Returns:
        JSON: counts, and for each project the owner, the user's role, last
        activity, whether it is quiet, CRM stage/amount when known, and the
        latest handoff note.
    """
    return fit(_run_async(_my_projects_impl(query, quiet_only)))


async def _team_projects_impl(owner: str, query: str, quiet_only: bool) -> dict:
    ctx = get_agent_context()
    if ctx is None:
        return _NO_CTX
    async with create_scoped_session() as db:
        try:
            return await team_views.team_projects(
                db, user_id=ctx.user_id, owner_query=owner, query=query, quiet_only=quiet_only
            )
        except team_views.NotAdminError:
            return _NOT_ADMIN


@tool
def team_projects(owner: str = '', query: str = '', quiet_only: bool = False) -> str:
    """ADMINS ONLY: list every project in the user's team, read-only.

    Use this when a head of sales or manager asks about their reps or team:
    "which of my reps have quiet deals", "who owns what", "how is Ana doing",
    "which deals need me this week". Quiet projects come first and the result
    includes a per-owner breakdown. Non-admins get a polite refusal.

    Args:
        owner: optional text to match against the owner's email/name.
        query: optional text to match against project or company name.
        quiet_only: true to list only projects with no activity for 7+ days.
    """
    return fit(_run_async(_team_projects_impl(owner, query, quiet_only)))


async def _team_project_detail_impl(name: str) -> dict:
    ctx = get_agent_context()
    if ctx is None:
        return _NO_CTX
    async with create_scoped_session() as db:
        try:
            return await team_views.team_project_detail(db, user_id=ctx.user_id, name_query=name)
        except team_views.NotAdminError:
            return _NOT_ADMIN


@tool
def team_project_detail(name: str) -> str:
    """ADMINS ONLY: read-only detail of ONE team project found by name.

    Returns who is on it, the handoff notes, and the CRM facts. Email and Slack
    content is never available here. Use after team_projects when the admin
    asks about a specific deal.

    Args:
        name: project or company name (partial match).
    """
    return fit(_run_async(_team_project_detail_impl(name)), key='handoffs')


TEAM_TOOLS = [list_my_projects, team_projects, team_project_detail]
