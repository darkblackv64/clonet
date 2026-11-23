"""Background jobs must run on one replica at a time.

Each API process starts the same timers; with two replicas every follow-up draft and
Slack DM would be produced twice. `job_lock` uses a Postgres advisory lock so the
second replica skips the run. Needs the throwaway test Postgres.
"""

import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from services import job_lock as jl

needs_db = pytest.mark.skipif(not os.getenv('TEST_DATABASE_URL'), reason='TEST_DATABASE_URL not set')


def test_lock_key_is_stable_distinct_and_a_signed_64_bit_int():
    assert jl.lock_key('reply_sync') == jl.lock_key('reply_sync')
    assert jl.lock_key('reply_sync') != jl.lock_key('lead_followup')
    assert -(2**63) <= jl.lock_key('anything') < 2**63


@pytest.fixture
async def engine(monkeypatch):
    # Own engine: the app-wide one is bound to a different event loop than this test's.
    eng = create_async_engine(os.environ['TEST_DATABASE_URL'])
    monkeypatch.setattr(jl, 'get_engine', lambda: eng)
    yield eng
    await eng.dispose()


@needs_db
async def test_second_holder_is_refused_until_the_first_finishes(engine):
    async with jl.job_lock('t_exclusive') as first:
        assert first is True
        async with jl.job_lock('t_exclusive') as second:
            assert second is False
    async with jl.job_lock('t_exclusive') as again:
        assert again is True


@needs_db
async def test_different_jobs_do_not_block_each_other(engine):
    async with jl.job_lock('t_a') as a, jl.job_lock('t_b') as b:
        assert a is True and b is True


@needs_db
async def test_lock_is_released_when_the_job_raises(engine):
    with pytest.raises(ValueError):
        async with jl.job_lock('t_raise') as got:
            assert got
            raise ValueError('job failed')
    async with jl.job_lock('t_raise') as again:
        assert again is True


async def test_unreachable_database_skips_instead_of_crashing(monkeypatch):
    class Boom:
        def connect(self):
            raise OSError('db down')
    monkeypatch.setattr(jl, 'get_engine', lambda: Boom())
    async with jl.job_lock('t_down') as got:
        assert got is False
