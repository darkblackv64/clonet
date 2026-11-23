"""Cluster-wide "only one replica runs this job" lock, using Postgres advisory locks.

Why: the background jobs (reply sync, follow-up drafting, stale-deal and closed-deal
Slack alerts) run on a timer inside every API process. With two replicas each job would
run twice: duplicate follow-up drafts and duplicate Slack DMs.

How: before a run, the process asks Postgres for a named lock (`pg_try_advisory_lock`) on
a dedicated connection and holds that connection until the run ends. If another replica
holds it, this run is skipped. The lock is tied to the connection, so if a replica
crashes mid-run Postgres releases it automatically.

Caveat: advisory locks need a *session*-level connection. They are not reliable through a
transaction-mode pooler (Supabase port 6543, PgBouncer transaction mode); use the direct
or session-pooler connection string (port 5432) for `DATABASE_URL`.
"""

from __future__ import annotations

import hashlib
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy import text

from database.connection import get_engine


logger = logging.getLogger(__name__)


def lock_key(name: str) -> int:
    """Stable signed 64-bit key for a job name (Postgres advisory locks take a bigint)."""
    digest = hashlib.sha256(f'clonet-job:{name}'.encode()).digest()[:8]
    return int.from_bytes(digest, 'big', signed=True)


@asynccontextmanager
async def job_lock(name: str) -> AsyncIterator[bool]:
    """Yield True if this process won the lock for `name`, else False.

    Usage:
        async with job_lock('reply_sync') as acquired:
            if not acquired:
                return
            ...
    If the database cannot be reached, yields False: the job itself needs the database,
    so skipping the run loses nothing.
    """
    key = lock_key(name)
    try:
        conn = await get_engine().connect()
    except Exception:
        logger.exception('Job lock %s: could not connect; skipping this run', name)
        yield False
        return
    acquired = False
    try:
        conn = await conn.execution_options(isolation_level='AUTOCOMMIT')
        acquired = bool(
            (await conn.execute(text('SELECT pg_try_advisory_lock(:k)'), {'k': key})).scalar()
        )
        if not acquired:
            logger.info('Job %s is running on another instance; skipping', name)
        yield acquired
    finally:
        try:
            if acquired:
                await conn.execute(text('SELECT pg_advisory_unlock(:k)'), {'k': key})
        except Exception:
            logger.warning('Job lock %s: unlock failed (released when connection closes)', name)
        finally:
            await conn.close()
