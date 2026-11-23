"""Access matrix for shared deals (docs/12-multiplayer-team-model-plan.md).

The backend bypasses Postgres row-level security, so `database.access` and the
deals repository are the only thing keeping one team's data from another. These
tests run against a REAL Postgres with migrations 001-012 applied; they are
skipped unless TEST_DATABASE_URL is set, e.g.

    docker run -d --name clonet-test-pg -e POSTGRES_PASSWORD=test \
        -e POSTGRES_DB=clonet_test -p 54329:5432 postgres:16-alpine
    # create an `auth` schema with users(id, email) and uid(), apply migrations
    TEST_DATABASE_URL=postgresql+asyncpg://postgres:test@localhost:54329/clonet_test \
        uv run pytest tests/test_team_access.py
"""

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database import access
from database.models import DealMember
from database.models import OrgMember
from database.repositories import deals as deals_repo


TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set (needs a real Postgres)'
)


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _user(db: AsyncSession) -> uuid4:
    user_id = uuid4()
    await db.execute(
        text('INSERT INTO auth.users (id, email) VALUES (:i, :e)'),
        {'i': user_id, 'e': f'{user_id}@test.invalid'},
    )
    await db.commit()
    return user_id


async def _join(db: AsyncSession, *, user_id, org_id, permission='member'):
    """Move a user into another org (their personal one is removed first)."""
    await db.execute(text('DELETE FROM org_members WHERE user_id = :u'), {'u': user_id})
    db.add(OrgMember(org_id=org_id, user_id=user_id, permission=permission))
    await db.commit()


class TestCreation:
    async def test_first_deal_creates_personal_org_and_owner_row(self, db):
        alice = await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        membership = await access.get_membership(db, alice)
        assert membership is not None and membership.permission == 'admin'
        assert deal.org_id == membership.org_id
        assert await access.deal_role(db, deal_id=deal.id, user_id=alice) == 'owner'

    async def test_second_deal_reuses_the_same_org(self, db):
        alice = await _user(db)
        first = await deals_repo.create(db, user_id=alice, name='One')
        second = await deals_repo.create(db, user_id=alice, name='Two')
        assert first.org_id == second.org_id

    async def test_one_org_per_user_is_enforced_by_the_database(self, db):
        alice = await _user(db)
        await access.ensure_personal_org(db, alice)
        await db.commit()
        other_org = await access.ensure_personal_org(db, await _user(db))
        await db.commit()
        db.add(OrgMember(org_id=other_org, user_id=alice))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()

    async def test_a_deal_can_have_only_one_owner(self, db):
        alice, bob = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        db.add(DealMember(deal_id=deal.id, user_id=bob, role='owner'))
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()


class TestMemberAccess:
    async def test_owner_reads_lists_and_deletes(self, db):
        alice = await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        assert (await deals_repo.get_for_user(db, deal_id=deal.id, user_id=alice)).id == deal.id
        assert deal.id in [d.id for d in await deals_repo.list_for_user(db, user_id=alice)]
        assert await deals_repo.delete_for_user(db, deal_id=deal.id, user_id=alice) is True

    async def test_stranger_in_another_org_sees_nothing(self, db):
        alice, mallory = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        await access.ensure_personal_org(db, mallory)
        await db.commit()
        assert await deals_repo.get_for_user(db, deal_id=deal.id, user_id=mallory) is None
        assert deal.id not in [d.id for d in await deals_repo.list_for_user(db, user_id=mallory)]
        assert await deals_repo.delete_for_user(db, deal_id=deal.id, user_id=mallory) is False

    async def test_collaborator_can_read_and_list_but_not_delete(self, db):
        alice, bob = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        db.add(DealMember(deal_id=deal.id, user_id=bob, role='collaborator', added_by=alice))
        await db.commit()
        assert (await deals_repo.get_for_user(db, deal_id=deal.id, user_id=bob)) is not None
        assert deal.id in [d.id for d in await deals_repo.list_for_user(db, user_id=bob)]
        assert await deals_repo.delete_for_user(db, deal_id=deal.id, user_id=bob) is False
        assert (await deals_repo.get_for_user(db, deal_id=deal.id, user_id=alice)) is not None

    async def test_same_org_member_who_is_not_on_the_deal_sees_nothing(self, db):
        alice, carol = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        await _join(db, user_id=carol, org_id=deal.org_id, permission='member')
        assert await deals_repo.get_for_user(db, deal_id=deal.id, user_id=carol) is None
        assert await access.admin_can_read_deal(db, deal=deal, user_id=carol) is False


class TestAdminAccess:
    async def test_org_admin_can_read_but_endpoints_stay_member_only(self, db):
        alice, boss = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        await _join(db, user_id=boss, org_id=deal.org_id, permission='admin')
        assert await access.admin_can_read_deal(db, deal=deal, user_id=boss) is True
        ids = (await db.execute(access.org_deal_ids_for_admin(boss))).scalars().all()
        assert deal.id in ids
        # No existing endpoint gains admin visibility by accident.
        assert await deals_repo.get_for_user(db, deal_id=deal.id, user_id=boss) is None
        assert await deals_repo.delete_for_user(db, deal_id=deal.id, user_id=boss) is False

    async def test_admin_of_a_different_org_cannot_read(self, db):
        alice, other_boss = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=alice, name='Acme')
        await access.ensure_personal_org(db, other_boss)  # admin of their own org only
        await db.commit()
        assert await access.admin_can_read_deal(db, deal=deal, user_id=other_boss) is False
        ids = (await db.execute(access.org_deal_ids_for_admin(other_boss))).scalars().all()
        assert deal.id not in ids
