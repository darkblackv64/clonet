"""Bridge for calling async code from the sync bodies of LangChain `@tool`
functions.

LangChain dispatches sync tools from an agent invocation via a shared
worker-thread pool (asyncio's default `ThreadPoolExecutor`, reused across
many different tool calls over the life of the process -- not a fresh
thread per call). Seven different files independently copy-pasted the
same "grab-or-create a loop, run_until_complete" pattern:

    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)

Every copy shares the same flaw: when a new loop is created, it's
registered process-wide for that thread via `asyncio.set_event_loop(loop)`
and never cleaned up. Since the executor reuses threads, that loop
silently persists and gets reused by whatever OTHER tool call -- from any
integration -- happens to land on the same physical thread later.

Confirmed live during real multi-step conversations spanning several
integrations: an asyncpg-level "Future attached to a different loop"
error (and, worse, an indefinite hang -- the ping's internal await never
resolves) surfaced on the completely unrelated main-thread SQLAlchemy
connection pool, well after an unrelated tool call had already finished
running on some worker thread. Not traced to one single exact line by
design -- the whole point of a leaked global per-thread loop registration
is that the failure can surface anywhere that thread is later reused for,
which is why this is fixed once, centrally, rather than chased per
call site.

Fixed by never reusing or registering a loop at all: every call gets its
own fresh, disposable loop, run to completion and closed immediately,
with the thread's loop registration explicitly cleared afterward so
nothing lingers for a later, unrelated call on the same reused thread to
stumble into.
"""

from __future__ import annotations

import asyncio
from typing import Any
from typing import Coroutine
from typing import TypeVar

T = TypeVar('T')


def run_async(coro: Coroutine[Any, Any, T]) -> T:
    """Run `coro` to completion from sync code on a fresh, disposable
    event loop. Never call this from a thread that already has a running
    event loop (nothing here does today -- this is for sync `@tool`
    bodies dispatched to a worker thread, which never have one)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()
        asyncio.set_event_loop(None)
