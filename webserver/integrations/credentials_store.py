"""Persistence layer for OAuth / API-key credentials.

One row per (user, provider) in `integration_credentials`. Every auth
manager serialises its provider-specific credential object into the
common column set (`access_token`, `refresh_token`, `user_token`,
`expires_at`, `scope`, `extra`) before calling `save`, and rebuilds the
typed credential object from the row when `load` returns one.

We deliberately use direct `asyncpg.connect` calls rather than the
shared SQLAlchemy engine: the auth managers are reached from sync tool
bodies via `_run_async`, which spins up a fresh event loop in a worker
thread. Pool-bound connections belong to the main FastAPI loop and
blow up with "Future attached to a different loop" when reused from
there. A one-shot connection is slower but safe everywhere.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import datetime
from typing import Any
from typing import Optional
from uuid import UUID

import asyncpg

from integrations import token_crypto
from services.run_async import run_async


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


class CredentialRow:
    """In-memory representation of one `integration_credentials` row."""

    __slots__ = (
        'user_id', 'provider', 'access_token', 'refresh_token',
        'user_token', 'expires_at', 'scope', 'extra',
    )

    def __init__(
        self,
        *,
        user_id: UUID,
        provider: str,
        access_token: Optional[str] = None,
        refresh_token: Optional[str] = None,
        user_token: Optional[str] = None,
        expires_at: Optional[datetime] = None,
        scope: Optional[str] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> None:
        self.user_id = user_id
        self.provider = provider
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.user_token = user_token
        self.expires_at = expires_at
        self.scope = scope
        self.extra = extra or {}


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------


def _raw_database_url() -> str:
    """Return a plain asyncpg-compatible URL (strip the `+asyncpg` marker)."""
    url = os.getenv('DATABASE_URL')
    if not url:
        raise RuntimeError('DATABASE_URL is not configured')
    return url.replace('postgresql+asyncpg://', 'postgresql://', 1)


def _parse_uuid(value: Any) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


def _row_to_credential(row: asyncpg.Record) -> CredentialRow:
    extra_raw = row['extra']
    if isinstance(extra_raw, str):
        extra_raw = json.loads(extra_raw)
    extra = token_crypto.decrypt_extra(extra_raw)
    return CredentialRow(
        user_id=row['user_id'],
        provider=row['provider'],
        access_token=token_crypto.decrypt(row['access_token']),
        refresh_token=token_crypto.decrypt(row['refresh_token']),
        user_token=token_crypto.decrypt(row['user_token']),
        expires_at=row['expires_at'],
        scope=row['scope'],
        extra=extra,
    )


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


async def save(
    *,
    user_id: UUID,
    provider: str,
    access_token: Optional[str] = None,
    refresh_token: Optional[str] = None,
    user_token: Optional[str] = None,
    expires_at: Optional[datetime] = None,
    scope: Optional[str] = None,
    extra: Optional[dict[str, Any]] = None,
) -> None:
    """Upsert a credential row for `(user_id, provider)`."""
    # Encrypt before anything touches the database; see integrations/token_crypto.py.
    access_token = token_crypto.encrypt(access_token)
    refresh_token = token_crypto.encrypt(refresh_token)
    user_token = token_crypto.encrypt(user_token)
    stored_extra = token_crypto.encrypt_extra(extra)
    extra_json = json.dumps(stored_extra) if stored_extra else None
    now = datetime.utcnow()
    row_id = uuid.uuid4()

    conn = await asyncpg.connect(_raw_database_url())
    try:
        await conn.execute(
            """
            INSERT INTO integration_credentials (
                id, user_id, provider,
                access_token, refresh_token, user_token,
                expires_at, scope, extra,
                created_at, updated_at
            )
            VALUES (
                $1, $2, $3,
                $4, $5, $6,
                $7, $8, $9::jsonb,
                $10, $11
            )
            ON CONFLICT (user_id, provider) DO UPDATE SET
                access_token = EXCLUDED.access_token,
                refresh_token = EXCLUDED.refresh_token,
                user_token = EXCLUDED.user_token,
                expires_at = EXCLUDED.expires_at,
                scope = EXCLUDED.scope,
                extra = EXCLUDED.extra,
                updated_at = EXCLUDED.updated_at
            """,
            row_id, user_id, provider,
            access_token, refresh_token, user_token,
            expires_at, scope, extra_json,
            now, now,
        )
    finally:
        await conn.close()


async def load(user_id: UUID, provider: str) -> Optional[CredentialRow]:
    """Return the credential row for `(user_id, provider)` or None."""
    conn = await asyncpg.connect(_raw_database_url())
    try:
        row = await conn.fetchrow(
            """
            SELECT user_id, provider, access_token, refresh_token,
                   user_token, expires_at, scope, extra
            FROM integration_credentials
            WHERE user_id = $1 AND provider = $2
            """,
            user_id, provider,
        )
    finally:
        await conn.close()
    if row is None:
        return None
    return _row_to_credential(row)


async def load_all(provider: str) -> list[CredentialRow]:
    """Return every credential row for a given provider (startup hydration)."""
    conn = await asyncpg.connect(_raw_database_url())
    try:
        rows = await conn.fetch(
            """
            SELECT user_id, provider, access_token, refresh_token,
                   user_token, expires_at, scope, extra
            FROM integration_credentials
            WHERE provider = $1
            """,
            provider,
        )
    finally:
        await conn.close()
    return [_row_to_credential(r) for r in rows]


async def delete(user_id: UUID, provider: str) -> bool:
    """Delete the row for `(user_id, provider)`. Returns True if it existed."""
    conn = await asyncpg.connect(_raw_database_url())
    try:
        result = await conn.execute(
            'DELETE FROM integration_credentials WHERE user_id = $1 AND provider = $2',
            user_id, provider,
        )
    finally:
        await conn.close()
    return result.endswith(' 1')


# ---------------------------------------------------------------------------
# Sync wrappers (used by auth managers called from sync tool paths)
# ---------------------------------------------------------------------------


# Tracks every fire-and-forget `loop.create_task(...)` scheduled by
# `save_background`/`delete_background` below. Nothing else holds a
# reference to those tasks, so if the process shuts down (SIGTERM, a
# deploy) a split second after one is scheduled -- e.g. right after an
# OAuth token refresh mid-request -- it gets silently cancelled and the
# refreshed credential is never written, leaving the stale one in the DB
# for next startup to rehydrate. `wait_for_pending` (called from the
# app's shutdown) gives these a bounded grace period to finish first.
_pending_background_tasks: set[asyncio.Task] = set()


def _track(task: asyncio.Task) -> asyncio.Task:
    _pending_background_tasks.add(task)
    task.add_done_callback(_pending_background_tasks.discard)
    return task


async def wait_for_pending(timeout: float = 5.0) -> None:
    """Give in-flight background credential writes a chance to finish.

    Call this during app shutdown, before the event loop closes.
    """
    pending = list(_pending_background_tasks)
    if not pending:
        return
    await asyncio.wait(pending, timeout=timeout)


def _run(coro):
    """Run a coroutine from sync code -- see services/run_async.py."""
    return run_async(coro)


def save_background(
    *,
    user_id: UUID,
    provider: str,
    access_token: Optional[str] = None,
    refresh_token: Optional[str] = None,
    user_token: Optional[str] = None,
    expires_at: Optional[datetime] = None,
    scope: Optional[str] = None,
    extra: Optional[dict[str, Any]] = None,
) -> None:
    """Persist a credential row, adapting to the current event loop state.

    - If a loop is already running (FastAPI request / OAuth callback),
      we schedule the insert as a background task so the caller is not
      forced to be async.
    - If no loop is running (agent tool running inside a worker thread),
      we block on the coroutine via `save_sync`.
    """
    kwargs = dict(
        user_id=user_id, provider=provider,
        access_token=access_token, refresh_token=refresh_token,
        user_token=user_token, expires_at=expires_at,
        scope=scope, extra=extra,
    )
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        save_sync(**kwargs)
        return
    _track(loop.create_task(save(**kwargs)))


def delete_background(user_id: UUID, provider: str) -> None:
    """Delete a credential row, picking sync/async like `save_background`."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        delete_sync(user_id, provider)
        return
    _track(loop.create_task(delete(user_id, provider)))


def save_sync(
    *,
    user_id: UUID,
    provider: str,
    access_token: Optional[str] = None,
    refresh_token: Optional[str] = None,
    user_token: Optional[str] = None,
    expires_at: Optional[datetime] = None,
    scope: Optional[str] = None,
    extra: Optional[dict[str, Any]] = None,
) -> None:
    _run(save(
        user_id=user_id, provider=provider,
        access_token=access_token, refresh_token=refresh_token,
        user_token=user_token, expires_at=expires_at,
        scope=scope, extra=extra,
    ))


def load_sync(user_id: UUID, provider: str) -> Optional[CredentialRow]:
    return _run(load(user_id, provider))


def delete_sync(user_id: UUID, provider: str) -> bool:
    return _run(delete(user_id, provider))


# ---------------------------------------------------------------------------
# user_id normalization
# ---------------------------------------------------------------------------


def coerce_user_id(value: Any) -> Optional[UUID]:
    """Return a UUID or None; never raises on bad input.

    Auth managers historically accept `user_id: str` and default to
    the sentinel `'default'`. DB persistence requires a UUID, so any
    non-UUID string (the sentinel or a bare username) simply skips
    persistence — in-memory cache still works for dev.
    """
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


def resolve_user_id(passed: Any) -> str:
    """Return the authoritative user id as a string for cache/DB lookups.

    Resolution order:
      1. If we're inside an agent invocation (`AgentRequestContext` set),
         trust the authenticated user from the chat request and ignore
         whatever the LLM sent as `user_id`.
      2. Otherwise fall back to the value the caller passed (routers pass
         the JWT-validated `str(user.user_id)`; legacy code passes
         `'default'`).
    """
    # Imported lazily to avoid a circular import: agents.context has no
    # dependency on integrations, but integrations are imported at
    # module load time by a few routers that also import agents.
    from agents.context import get_agent_context
    ctx = get_agent_context()
    if ctx is not None:
        return str(ctx.user_id)
    return str(passed) if passed is not None else 'default'
