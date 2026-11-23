"""Tests for database.connection.create_scoped_session.

Root-caused live: agents/leads_tool.py's three tools (search_leads,
get_lead_detail, list_pending_approvals) and agents/deal_memory_tool.py's
refresh_deal_memory all ran a DB query through get_session_factory()'s
process-wide SQLAlchemy engine from inside services.run_async.run_async --
a worker thread's own disposable event loop, not the main FastAPI loop
that engine's connections are bound to. Isolated down to a minimal
reproduction: a plain `SELECT 1` through the shared engine from a
run_async-created loop on a separate thread immediately corrupted the
pool for the main loop -- surfacing as an asyncpg "Future attached to a
different loop" RuntimeError in one run, and as a silent
`InternalClientError("got result for unknown protocol state 3")` on a
LATER, unrelated query in another (confirmed via a standalone script
against the real database; not reproduced here since the corruption only
manifests with real asyncpg connections across real OS threads).

`create_scoped_session` is the fix: a fresh, disposable engine per call,
never shared with the main loop's engine. These tests cover its own
mechanics (disposal, URL resolution) with a mocked engine -- the
multi-loop corruption itself isn't practical to reproduce in a fast,
isolated unit test.
"""

from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

from database.connection import create_scoped_session


def _fake_engine():
    engine = MagicMock()
    engine.dispose = AsyncMock()
    return engine


class TestCreateScopedSession:
    async def test_yields_a_session_and_disposes_the_engine_on_exit(self):
        engine = _fake_engine()
        fake_session = MagicMock()

        with (
            patch("database.connection._get_database_url", return_value="postgresql+asyncpg://x"),
            patch("database.connection.create_async_engine", return_value=engine) as create_engine,
            patch("database.connection.async_sessionmaker") as session_maker_cls,
        ):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def _session_cm():
                yield fake_session

            session_maker_cls.return_value = lambda: _session_cm()

            async with create_scoped_session() as db:
                assert db is fake_session

        create_engine.assert_called_once_with("postgresql+asyncpg://x", echo=False)
        engine.dispose.assert_awaited_once()

    async def test_disposes_the_engine_even_if_the_body_raises(self):
        engine = _fake_engine()

        with (
            patch("database.connection._get_database_url", return_value="postgresql+asyncpg://x"),
            patch("database.connection.create_async_engine", return_value=engine),
            patch("database.connection.async_sessionmaker") as session_maker_cls,
        ):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def _session_cm():
                yield MagicMock()

            session_maker_cls.return_value = lambda: _session_cm()

            try:
                async with create_scoped_session():
                    raise ValueError("boom")
            except ValueError:
                pass

        engine.dispose.assert_awaited_once()

    async def test_each_call_creates_its_own_independent_engine(self):
        """The whole point: no shared state between calls -- unlike
        get_session_factory()'s process-wide singleton."""
        engines = [_fake_engine(), _fake_engine()]

        with (
            patch("database.connection._get_database_url", return_value="postgresql+asyncpg://x"),
            patch("database.connection.create_async_engine", side_effect=engines) as create_engine,
            patch("database.connection.async_sessionmaker") as session_maker_cls,
        ):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def _session_cm():
                yield MagicMock()

            session_maker_cls.return_value = lambda: _session_cm()

            async with create_scoped_session():
                pass
            async with create_scoped_session():
                pass

        assert create_engine.call_count == 2
        for engine in engines:
            engine.dispose.assert_awaited_once()
