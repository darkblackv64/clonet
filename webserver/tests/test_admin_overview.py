"""Admin overview (docs/12, phase 4), against a real Postgres. Skipped unless
TEST_DATABASE_URL is set (see tests/test_team_access.py)."""

import os
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from auth.supabase import CurrentUser
from database import access
from database.repositories import crm_audit as audit_repo
from database.repositories import chat_sessions as sessions_repo
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from database.repositories import orgs as orgs_repo
from routers import admin as admin_router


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


async def _user(db: AsyncSession) -> CurrentUser:
    user_id = uuid4()
    email = f'{user_id}@test.invalid'
    await db.execute(
        text('INSERT INTO auth.users (id, email) VALUES (:i, :e)'), {'i': user_id, 'e': email}
    )
    await db.commit()
    return CurrentUser(user_id=user_id, email=email, email_verified=True)


async def _team(db: AsyncSession, functions=('manager', 'sdr', 'ae')):
    """An org whose first person is the admin. Returns the users."""
    admin = await _user(db)
    await access.ensure_personal_org(db, admin.user_id)
    await db.execute(
        text('UPDATE org_members SET function = :f WHERE user_id = :u'),
        {'f': functions[0], 'u': admin.user_id},
    )
    await db.commit()
    users = [admin]
    for fn in functions[1:]:
        person = await _user(db)
        _, raw = await orgs_repo.create_invite(
            db,
            org_id=(await access.get_membership(db, admin.user_id)).org_id,
            created_by=admin.user_id,
            permission='member',
            function=fn,
            invited_email=None,
        )
        await orgs_repo.accept_invite(db, raw_token=raw, user_id=person.user_id, user_email=person.email)
        users.append(person)
    return users


async def _old_deal(db: AsyncSession, owner: CurrentUser, *, days_quiet: int, name='Old deal'):
    """A deal last touched `days_quiet` days ago (a direct INSERT: the updated_at
    trigger only fires on UPDATE, so the old timestamp sticks)."""
    org_id = await access.ensure_personal_org(db, owner.user_id)
    deal_id = uuid4()
    when = datetime.now(timezone.utc) - timedelta(days=days_quiet)
    await db.execute(
        text(
            'INSERT INTO deals (id, user_id, org_id, name, created_at, updated_at) '
            'VALUES (:i, :u, :o, :n, :t, :t)'
        ),
        {'i': deal_id, 'u': owner.user_id, 'o': org_id, 'n': name, 't': when},
    )
    await db.execute(
        text("INSERT INTO deal_members (deal_id, user_id, role) VALUES (:d, :u, 'owner')"),
        {'d': deal_id, 'u': owner.user_id},
    )
    await db.commit()
    return deal_id


async def _projects(db, admin, **kw):
    args = dict(owner_user_id=None, quiet_only=False, sort='quiet', limit=50, offset=0)
    args.update(kw)
    return await admin_router.admin_projects(user=admin, db=db, **args)


class TestAccessToTheAdminViews:
    async def test_non_admins_get_403_everywhere(self, db):
        boss, rep, _ = await _team(db)
        deal = await deals_repo.create(db, user_id=rep.user_id, name='Rep deal')
        calls = (
            admin_router.admin_summary(user=rep, db=db),
            _projects(db, rep),
            admin_router.admin_project_detail(deal.id, user=rep, db=db),
            admin_router.admin_audit(
                actor_user_id=None, status_filter=None, limit=50, offset=0, user=rep, db=db
            ),
        )
        for call in calls:
            with pytest.raises(HTTPException) as err:
                await call
            assert err.value.status_code == 403

    async def test_admin_sees_every_project_in_their_org_and_none_from_another(self, db):
        boss, sdr, ae = await _team(db)
        other_boss, other_rep, _ = await _team(db)
        mine = [await deals_repo.create(db, user_id=u.user_id, name=f'D{i}') for i, u in enumerate((sdr, ae))]
        foreign = await deals_repo.create(db, user_id=other_rep.user_id, name='Foreign')
        ids = {i.id for i in (await _projects(db, boss)).items}
        assert ids == {d.id for d in mine}
        assert foreign.id not in ids
        assert foreign.id in {i.id for i in (await _projects(db, other_boss)).items}

    async def test_admin_cannot_open_another_orgs_project_and_it_looks_like_not_found(self, db):
        boss, _, _ = await _team(db)
        other_boss, other_rep, _ = await _team(db)
        foreign = await deals_repo.create(db, user_id=other_rep.user_id, name='Foreign')
        with pytest.raises(HTTPException) as err:
            await admin_router.admin_project_detail(foreign.id, user=boss, db=db)
        assert err.value.status_code == 404

    async def test_admin_view_does_not_make_them_a_member(self, db):
        boss, sdr, _ = await _team(db)
        deal = await deals_repo.create(db, user_id=sdr.user_id, name='Rep deal')
        await admin_router.admin_project_detail(deal.id, user=boss, db=db)
        assert await deals_repo.get_for_user(db, deal_id=deal.id, user_id=boss.user_id) is None
        assert await access.deal_role(db, deal_id=deal.id, user_id=boss.user_id) is None


class TestProjectList:
    async def test_rows_show_owner_function_team_size_and_the_latest_handoff(self, db):
        boss, sdr, ae = await _team(db)
        deal = await deals_repo.create(db, user_id=sdr.user_id, name='Acme', company_name='Acme Corp')
        did = deal.id
        before = (await _projects(db, boss)).items[0]
        assert (before.owner_email, before.owner_function, before.member_count) == (sdr.email, 'sdr', 1)
        assert before.last_handoff_at is None
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id)
        after = (await _projects(db, boss)).items[0]
        assert (after.owner_email, after.owner_function, after.member_count) == (ae.email, 'ae', 2)
        assert after.last_handoff_at is not None and after.company_name == 'Acme Corp'

    async def test_quiet_projects_sort_first_and_can_be_filtered(self, db):
        boss, sdr, ae = await _team(db)
        stale = await _old_deal(db, sdr, days_quiet=20, name='Stale')
        older = await _old_deal(db, ae, days_quiet=40, name='Staler')
        fresh = await deals_repo.create(db, user_id=ae.user_id, name='Fresh')
        listing = await _projects(db, boss)
        assert [i.id for i in listing.items] == [older, stale, fresh.id]
        assert [i.is_quiet for i in listing.items] == [True, True, False]
        quiet = await _projects(db, boss, quiet_only=True)
        assert {i.id for i in quiet.items} == {older, stale} and quiet.total == 2
        recent_first = await _projects(db, boss, sort='recent')
        assert recent_first.items[0].id == fresh.id

    async def test_recent_chat_activity_keeps_a_project_from_counting_as_quiet(self, db):
        boss, sdr, _ = await _team(db)
        deal_id = await _old_deal(db, sdr, days_quiet=30)
        assert (await _projects(db, boss)).items[0].is_quiet is True
        await sessions_repo.create(db, user_id=sdr.user_id, type='deal', deal_id=deal_id)
        assert (await _projects(db, boss)).items[0].is_quiet is False

    async def test_filter_by_owner_and_pagination_total(self, db):
        boss, sdr, ae = await _team(db)
        for i in range(3):
            await deals_repo.create(db, user_id=sdr.user_id, name=f'S{i}')
        await deals_repo.create(db, user_id=ae.user_id, name='A0')
        only_sdr = await _projects(db, boss, owner_user_id=sdr.user_id)
        assert only_sdr.total == 3 and {i.owner_email for i in only_sdr.items} == {sdr.email}
        page = await _projects(db, boss, limit=2, offset=0)
        assert page.total == 4 and len(page.items) == 2
        rest = await _projects(db, boss, limit=2, offset=2)
        assert len(rest.items) == 2 and not ({i.id for i in page.items} & {i.id for i in rest.items})


class TestSummary:
    async def test_counts_quiet_handoffs_and_the_per_owner_breakdown(self, db):
        boss, sdr, ae = await _team(db)
        await _old_deal(db, sdr, days_quiet=25)
        await _old_deal(db, sdr, days_quiet=30)
        fresh = await deals_repo.create(db, user_id=ae.user_id, name='Fresh')
        await team_repo.handoff(db, deal_id=fresh.id, actor_id=ae.user_id, to_user_id=sdr.user_id)
        s = await admin_router.admin_summary(user=boss, db=db)
        assert (s.projects, s.quiet, s.handed_off_last_30_days, s.quiet_after_days) == (3, 2, 1, 7)
        by = {r.email: (r.projects, r.quiet) for r in s.by_owner}
        assert by == {sdr.email: (3, 2)}  # the fresh deal was handed to the SDR
        assert s.by_owner[0].email == sdr.email


class TestDetail:
    async def test_detail_has_members_handoffs_and_the_shared_memory_without_raw_content(self, db):
        boss, sdr, ae = await _team(db)
        deal = await deals_repo.create(db, user_id=sdr.user_id, name='Acme')
        did = deal.id
        await deals_repo.set_memory(
            db,
            deal=deal,
            memory={'hubspot': {'deals': [{'name': 'Renewal'}]}, 'gmail': {'total_results': 1, 'emails': [{'snippet': 'secret'}]}},
        )
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id, note='Warm lead')
        d = await admin_router.admin_project_detail(did, user=boss, db=db)
        assert {(m.email, m.role) for m in d.members} == {(ae.email, 'owner'), (sdr.email, 'collaborator')}
        assert [h.note for h in d.handoffs] == ['Warm lead']
        assert d.memory['hubspot']['deals'][0]['name'] == 'Renewal'
        assert 'secret' not in str(d.memory) and d.memory['gmail']['private'] is True
        assert d.is_quiet is False


class TestAudit:
    async def _action(self, db, user, deal_id=None, status='pending', action='send_email'):
        row = await audit_repo.create_pending(
            db, user_id=user.user_id, provider='gmail', action=action,
            payload={'to': 'customer@example.invalid', 'body': 'private draft text'}, deal_id=deal_id,
        )
        if status != 'pending':
            await db.execute(text('UPDATE crm_audit_log SET status = :s WHERE id = :i'), {'s': status, 'i': row.id})
            await db.commit()
        return row.id

    async def test_org_wide_log_has_who_what_outcome_and_no_payload(self, db):
        boss, sdr, ae = await _team(db)
        deal = await deals_repo.create(db, user_id=sdr.user_id, name='Acme')
        a = await self._action(db, sdr, deal_id=deal.id, status='executed')
        b = await self._action(db, ae, status='cancelled', action='update_deal')
        out = await admin_router.admin_audit(
            actor_user_id=None, status_filter=None, limit=50, offset=0, user=boss, db=db
        )
        assert out.total == 2 and {r.id for r in out.items} == {a, b}
        row = next(r for r in out.items if r.id == a)
        assert (row.actor_email, row.provider, row.action, row.status, row.deal_name) == (
            sdr.email, 'gmail', 'send_email', 'executed', 'Acme'
        )
        assert 'private draft text' not in out.model_dump_json() and 'customer@example' not in out.model_dump_json()

    async def test_filters_and_other_orgs_actions_never_appear(self, db):
        boss, sdr, ae = await _team(db)
        other_boss, other_rep, _ = await _team(db)
        mine_executed = await self._action(db, sdr, status='executed')
        await self._action(db, ae, status='failed')
        theirs = await self._action(db, other_rep, status='executed')
        executed = await admin_router.admin_audit(
            actor_user_id=None, status_filter='executed', limit=50, offset=0, user=boss, db=db
        )
        assert [r.id for r in executed.items] == [mine_executed]
        by_actor = await admin_router.admin_audit(
            actor_user_id=ae.user_id, status_filter=None, limit=50, offset=0, user=boss, db=db
        )
        assert {r.actor_user_id for r in by_actor.items} == {ae.user_id}
        everything = await admin_router.admin_audit(
            actor_user_id=None, status_filter=None, limit=50, offset=0, user=boss, db=db
        )
        assert theirs not in {r.id for r in everything.items}
