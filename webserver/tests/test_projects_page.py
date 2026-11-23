"""Projects screen paging: search, filter and sort happen in the database, so the screen
works with any number of Projects (it used to load at most 200 and filter in the browser).
Real Postgres; skipped without TEST_DATABASE_URL."""

import os

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import chat_sessions as sessions_repo
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from routers import deals as deals_router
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


async def _page(db, user, **kw):
    args = dict(q='', view='all', sort='recent', limit=30, offset=0)
    args.update(kw)
    return await deals_router.list_deals_page(user=user, db=db, **args)


async def test_paging_gives_every_project_exactly_once_with_the_right_total(db):
    boss, sdr, _ = await _team(db)
    for i in range(7):
        await deals_repo.create(db, user_id=sdr.user_id, name=f'Deal {i}')
    seen, offset = [], 0
    while True:
        page = await _page(db, sdr, limit=3, offset=offset)
        assert page.total == 7
        if not page.items:
            break
        seen += [d.id for d in page.items]
        offset += 3
    assert len(seen) == 7 == len(set(seen))


async def test_search_matches_name_or_company_and_treats_wildcards_literally(db):
    boss, sdr, _ = await _team(db)
    await deals_repo.create(db, user_id=sdr.user_id, name='Alpha rollout', company_name='Acme')
    await deals_repo.create(db, user_id=sdr.user_id, name='Beta', company_name='Northwind')
    await deals_repo.create(db, user_id=sdr.user_id, name='100% growth', company_name='Pct_Co')
    assert [d.name for d in (await _page(db, sdr, q='ACME')).items] == ['Alpha rollout']
    assert [d.name for d in (await _page(db, sdr, q='north')).items] == ['Beta']
    assert [d.name for d in (await _page(db, sdr, q='%')).items] == ['100% growth']      # not "match everything"
    assert [d.company_name for d in (await _page(db, sdr, q='_co')).items] == ['Pct_Co']  # not "any character"
    assert (await _page(db, sdr, q='zzz')).total == 0


async def test_views_and_chip_counts_are_server_side_and_ignore_the_search_text(db):
    boss, sdr, ae = await _team(db)
    await deals_repo.create(db, user_id=sdr.user_id, name='Mine')
    theirs = await deals_repo.create(db, user_id=ae.user_id, name='Following this')
    await team_repo.add_collaborator(db, deal_id=theirs.id, actor_id=ae.user_id, user_id=sdr.user_id)
    quiet_id = await _old_deal(db, sdr, days_quiet=20, name='Gone quiet')
    base = await _page(db, sdr)
    assert base.counts.model_dump() == {'all': 3, 'mine': 2, 'following': 1, 'quiet': 1}
    assert {d.name for d in (await _page(db, sdr, view='mine')).items} == {'Mine', 'Gone quiet'}
    assert [d.name for d in (await _page(db, sdr, view='following')).items] == ['Following this']
    quiet = await _page(db, sdr, view='quiet')
    assert [d.id for d in quiet.items] == [quiet_id] and quiet.total == 1
    assert (await _page(db, sdr, q='Mine')).counts.all == 3        # counts ignore the search
    await sessions_repo.create(db, user_id=sdr.user_id, type='deal', deal_id=quiet_id)
    assert (await _page(db, sdr)).counts.quiet == 0                # a recent chat clears "quiet"


async def test_quiet_first_orders_by_last_activity_and_items_carry_team_fields(db):
    boss, sdr, ae = await _team(db)
    await deals_repo.create(db, user_id=sdr.user_id, name='Fresh')
    await _old_deal(db, sdr, days_quiet=40, name='Oldest')
    await _old_deal(db, sdr, days_quiet=15, name='Older')
    page = await _page(db, sdr, sort='quiet')
    assert [d.name for d in page.items] == ['Oldest', 'Older', 'Fresh']
    first = page.items[0]
    assert first.my_role == 'owner' and first.owner_user_id == sdr.user_id and first.member_count == 1


async def test_only_projects_the_person_works_ever_appear(db):
    boss, sdr, ae = await _team(db)
    await deals_repo.create(db, user_id=ae.user_id, name='Not mine')
    page = await _page(db, sdr)
    assert page.total == 0 and page.items == [] and page.counts.all == 0


def test_page_size_is_bounded_by_the_api_schema():
    import inspect
    bounds = {type(m).__name__: m for m in inspect.signature(deals_router.list_deals_page)
              .parameters['limit'].default.metadata}
    assert bounds['Ge'].ge == 1 and bounds['Le'].le == 100
