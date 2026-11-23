"""Per-request context for agent tools.

Some tools (currently only `refresh_deal_memory`) need to know which deal
and user the current turn belongs to. We avoid threading that through
dozens of unrelated tool signatures by storing it in a `ContextVar` set
by the chat router right before invoking the agent, and read by any
tool that needs it. `ContextVar` is asyncio-aware, so parallel requests
don't leak state across each other.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator
from typing import Optional
from uuid import UUID


@dataclass(frozen=True)
class AgentRequestContext:
    """Immutable context attached to one agent invocation."""

    user_id: UUID
    deal_id: Optional[UUID] = None
    session_id: Optional[UUID] = None


_current_context: ContextVar[Optional[AgentRequestContext]] = ContextVar(
    'agent_request_context', default=None,
)


@contextmanager
def use_agent_context(ctx: AgentRequestContext) -> Iterator[None]:
    """Scope `ctx` for the duration of a `with` block."""
    token = _current_context.set(ctx)
    try:
        yield
    finally:
        _current_context.reset(token)


def get_agent_context() -> Optional[AgentRequestContext]:
    """Return the current context, or None when called outside an invocation."""
    return _current_context.get()
