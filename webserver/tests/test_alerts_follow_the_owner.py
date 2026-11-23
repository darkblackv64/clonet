"""The 'gone quiet' Slack alert must go to the Project's CURRENT owner, also after a
handoff or an admin reassignment. Real Postgres; skipped without TEST_DATABASE_URL."""

import os
from unittest.mock import AsyncMock
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import deal_team as team_repo
from services import deal_staleness
from tests.test_admin_overview import _old_deal
from tests.test_admin_overview import _team

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


async def _who_gets_alerted_about(db, deal_id):
    calls = []

    async def fake_notify(*, user_id, stale_deals, now):
        calls.append((user_id, {d.id for d, _ in stale_deals}))
        return False  # do not mark as notified

    with patch.object(deal_staleness, '_notify_user', AsyncMock(side_effect=fake_notify)):
        await deal_staleness.check_and_notify_stale_deals(db)
    return {user for user, deals in calls if deal_id in deals}


async def test_alert_goes_to_the_creator_then_to_the_new_owner_after_a_handoff(db):
    boss, sdr, ae = await _team(db)
    deal_id = await _old_deal(db, sdr, days_quiet=20)
    assert await _who_gets_alerted_about(db, deal_id) == {sdr.user_id}
    await team_repo.handoff(db, deal_id=deal_id, actor_id=sdr.user_id, to_user_id=ae.user_id)
    await db.execute(__import__('sqlalchemy').text('alter table deals disable trigger trg_deals_updated_at'))
    await db.execute(__import__('sqlalchemy').text(
        "update deals set updated_at = now() - interval '20 days' where id = :i"), {'i': deal_id})
    await db.execute(__import__('sqlalchemy').text('alter table deals enable trigger trg_deals_updated_at'))
    await db.commit()
    assert await _who_gets_alerted_about(db, deal_id) == {ae.user_id}


async def test_alert_follows_an_admin_reassignment_too(db):
    boss, sdr, ae = await _team(db)
    deal_id = await _old_deal(db, sdr, days_quiet=20)
    await team_repo.admin_reassign(db, deal_id=deal_id, admin_id=boss.user_id, to_user_id=ae.user_id)
    assert await _who_gets_alerted_about(db, deal_id) == {ae.user_id}
