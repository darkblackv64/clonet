"""Async SQLAlchemy engine + FastAPI session dependency.

The engine is lazily built the first time it's requested so that modules can
import this file safely even when `DATABASE_URL` is not set (e.g. local test
runs that don't touch the DB).

`get_session_factory()`'s engine must only ever be used from the single
event loop that creates its connections (uvicorn's main loop, in
production) -- see `create_scoped_session` below for why some callers
can't use it.
"""

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _get_database_url() -> str:
    """Return the async SQLAlchemy URL, normalising common mistakes.

    Accepts `postgresql://...` and transparently rewrites it to
    `postgresql+asyncpg://...` so the same value in `.env` works for psql,
    Supabase CLI, and our async engine.
    """
    url = os.getenv('DATABASE_URL')
    if not url:
        raise RuntimeError('DATABASE_URL is not configured')
    if url.startswith('postgresql://'):
        url = url.replace('postgresql://', 'postgresql+asyncpg://', 1)
    return url


def get_engine() -> AsyncEngine:
    """Return the process-wide async engine (creates it on first call)."""
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            _get_database_url(),
            echo=False,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            # Proactively retire a pooled connection after 30 minutes idle
            # rather than finding out it's already dead at checkout time.
            # Kept as a reasonable hardening even though the "attached to a
            # different loop" errors observed during live testing turned
            # out to have a different, now-fixed root cause: see
            # `create_scoped_session` below. pool_recycle guards against a
            # genuinely separate failure class (a hosted pooler silently
            # dropping a long-idle connection).
            pool_recycle=1800,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a fresh `AsyncSession` per request."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session


async def dispose_engine() -> None:
    """Dispose the engine on app shutdown to close pooled connections cleanly."""
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None


@asynccontextmanager
async def create_scoped_session() -> AsyncIterator[AsyncSession]:
    """A fresh, disposable engine + session for code that does NOT run on
    the main event loop.

    `get_session_factory()`'s engine is a process-wide singleton whose
    asyncpg connections are permanently bound to whichever event loop is
    running when each one is created. Some LangChain `@tool` bodies are
    sync functions dispatched to a worker thread and bridged back to
    async code via `services.run_async.run_async`, which runs on a brand
    new, disposable event loop for every call -- NOT the main loop. If
    such a tool calls `get_session_factory()` directly, the shared engine
    ends up handing out (or creating) connections bound to that worker
    loop instead of the main one. The next time the MAIN loop tries to
    use the pool, it can get back one of those mismatched connections.

    Confirmed live, isolated down to exactly this: a plain `SELECT 1`
    through `get_session_factory()` from a `run_async`-created loop on a
    separate thread immediately corrupted the shared pool for the main
    loop -- surfacing as an asyncpg "Future attached to a different loop"
    RuntimeError in one case, and as a silent
    `InternalClientError("got result for unknown protocol state 3")` on a
    LATER, completely unrelated query in another. The second failure mode
    is the one that actually matters most: a wrong/corrupted result on an
    unrelated query is worse than a clean crash.

    This mirrors the pattern `integrations/credentials_store.py` already
    uses for exactly this reason (a one-shot `asyncpg.connect()` instead
    of the shared pool) -- this is the SQLAlchemy-ORM equivalent, for code
    that needs the ORM layer (repository functions expecting an
    `AsyncSession`) rather than raw SQL. Slower than the shared pool (a
    fresh connection per call instead of a pooled one), but safe from any
    loop context -- the right tradeoff for the handful of on-demand,
    low-frequency reads (`list_pending_approvals` and friends in
    `agents/leads_tool.py`) that need this.
    """
    engine = create_async_engine(_get_database_url(), echo=False)
    try:
        session_factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False,
        )
        async with session_factory() as session:
            yield session
    finally:
        await engine.dispose()
