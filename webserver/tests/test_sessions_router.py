"""Chat session API (routers/sessions.py). Real Postgres; skipped without TEST_DATABASE_URL."""

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import deals as deals_repo
from models import SessionCreate
from models import SessionUpdate
from routers import sessions as sessions_router
from tests.test_admin_overview import _user

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


async def _status_of(coro):
    with pytest.raises(HTTPException) as exc:
        await coro
    return exc.value.status_code


async def test_no_payload_creates_a_general_session(db):
    a = await _user(db)
    s = await sessions_router.create_session(None, user=a, db=db)
    assert s.type == 'general' and s.deal_id is None


async def test_deal_session_needs_a_deal_id(db):
    a = await _user(db)
    assert await _status_of(sessions_router.create_session(SessionCreate(type='deal'), user=a, db=db)) == 400


async def test_deal_session_on_someone_elses_deal_is_404(db):
    owner, other = await _user(db), await _user(db)
    deal = await deals_repo.create(db, user_id=owner.user_id, name='Private')
    body = SessionCreate(type='deal', deal_id=deal.id)
    assert await _status_of(sessions_router.create_session(body, user=other, db=db)) == 404
    assert await _status_of(
        sessions_router.create_session(SessionCreate(type='deal', deal_id=uuid4()), user=owner, db=db)
    ) == 404


async def test_deal_session_on_own_deal_works_and_filters_by_deal(db):
    a = await _user(db)
    deal = await deals_repo.create(db, user_id=a.user_id, name='Mine')
    s = await sessions_router.create_session(SessionCreate(type='deal', deal_id=deal.id), user=a, db=db)
    await sessions_router.create_session(None, user=a, db=db)
    listed = await sessions_router.list_sessions(deal_id=deal.id, user=a, db=db)
    assert [x.id for x in listed] == [s.id]


async def test_lists_are_scoped_to_the_caller(db):
    a, b = await _user(db), await _user(db)
    await sessions_router.create_session(None, user=a, db=db)
    assert await sessions_router.list_sessions(user=b, db=db) == []


async def test_other_users_session_is_404_for_every_operation(db):
    owner, intruder = await _user(db), await _user(db)
    s = await sessions_router.create_session(None, user=owner, db=db)
    for coro in (
        sessions_router.get_session(s.id, user=intruder, db=db),
        sessions_router.list_session_messages(s.id, user=intruder, db=db),
        sessions_router.update_session(s.id, SessionUpdate(title='x'), user=intruder, db=db),
        sessions_router.delete_session(s.id, user=intruder, db=db),
    ):
        assert await _status_of(coro) == 404
    assert (await sessions_router.get_session(s.id, user=owner, db=db)).id == s.id


async def test_rename_trims_and_rejects_blank_titles(db):
    a = await _user(db)
    s = await sessions_router.create_session(None, user=a, db=db)
    renamed = await sessions_router.update_session(s.id, SessionUpdate(title='  Q4 plan  '), user=a, db=db)
    assert renamed.title == 'Q4 plan'
    assert await _status_of(
        sessions_router.update_session(s.id, SessionUpdate(title='   '), user=a, db=db)
    ) == 400


async def test_delete_then_get_is_404(db):
    a = await _user(db)
    s = await sessions_router.create_session(None, user=a, db=db)
    await sessions_router.delete_session(s.id, user=a, db=db)
    assert await _status_of(sessions_router.get_session(s.id, user=a, db=db)) == 404
