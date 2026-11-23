"""The team change log: every change to the team leaves an entry, in the same
transaction. Found missing in a simulation. Real Postgres; skipped without TEST_DATABASE_URL."""

import os

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import deals as deals_repo
from models import HandoffCreate
from models import InviteAccept
from models import InviteCreate
from models import MemberUpdate
from models import OrgRename
from routers import admin as admin_router
from routers import org as org_router
from tests.test_admin_overview import _team
from tests.test_admin_overview import _user

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


async def _log(db, boss):
    return (await admin_router.admin_events(limit=200, offset=0, user=boss, db=db)).items


async def test_each_kind_of_change_is_recorded_with_who_did_it(db):
    boss = await _user(db)
    rep = await _user(db)
    await _user(db)
    await org_router.rename_org(OrgRename(name='Revenue Team'), user=boss, db=db)
    invite = await org_router.create_invite(InviteCreate(function='sdr', invited_email=rep.email), user=boss, db=db)
    spare = await org_router.create_invite(InviteCreate(), user=boss, db=db)
    await org_router.revoke_invite(spare.id, user=boss, db=db)
    await deals_repo.create(db, user_id=rep.user_id, name='Brought along')
    await org_router.accept_invite(InviteAccept(token=invite.token), user=rep, db=db)
    await org_router.update_member(rep.user_id, MemberUpdate(function='ae', permission='admin'), user=boss, db=db)
    await org_router.update_member(rep.user_id, MemberUpdate(function='ae'), user=boss, db=db)  # no change: no entry
    d = await deals_repo.create(db, user_id=boss.user_id, name='Acme')
    got = await admin_router.admin_reassign_project(d.id, HandoffCreate(to_user_id=rep.user_id), user=boss, db=db)
    assert got.to_user_id == rep.user_id
    await org_router.remove_member(rep.user_id, reassign_to=None, user=boss, db=db)

    events = await _log(db, boss)
    kinds = [e.kind for e in reversed(events)]
    assert kinds == ['team_renamed', 'invite_created', 'invite_created', 'invite_revoked', 'member_joined',
                     'member_updated', 'project_reassigned', 'member_removed']
    by_kind = {e.kind: e for e in events}
    assert by_kind['team_renamed'].detail == {'from': 'Personal workspace', 'to': 'Revenue Team'}
    assert by_kind['team_renamed'].actor_email == boss.email
    joined = by_kind['member_joined']
    assert joined.subject_email == rep.email and joined.detail['projects_brought'] == 1
    assert by_kind['member_updated'].detail == {'function': {'from': 'sdr', 'to': 'ae'}, 'permission': {'from': 'member', 'to': 'admin'}}
    assert by_kind['invite_created'].detail.get('for_a_specific_email') in (True, False)
    assert rep.email not in str(by_kind['invite_created'].detail)  # the address itself is not logged
    removed = by_kind['member_removed']
    assert removed.subject_email == rep.email and removed.actor_email == boss.email
    assert by_kind['project_reassigned'].detail['project'] == 'Acme'


async def test_only_admins_read_the_log_and_only_their_own_teams(db):
    boss, rep, _ = await _team(db)
    other_boss = await _user(db)
    with pytest.raises(HTTPException) as err:
        await admin_router.admin_events(limit=50, offset=0, user=rep, db=db)
    assert err.value.status_code == 403
    await org_router.rename_org(OrgRename(name='Other team'), user=other_boss, db=db)
    mine = await _log(db, boss)
    assert all(e.detail.get('to') != 'Other team' for e in mine)


async def test_paging_and_order(db):
    boss = await _user(db)
    for i in range(5):
        await org_router.rename_org(OrgRename(name=f'Name {i}'), user=boss, db=db)
    page = await admin_router.admin_events(limit=2, offset=0, user=boss, db=db)
    rest = await admin_router.admin_events(limit=2, offset=2, user=boss, db=db)
    assert page.total == 5 and [e.detail['to'] for e in page.items] == ['Name 4', 'Name 3']
    assert [e.detail['to'] for e in rest.items] == ['Name 2', 'Name 1']


async def test_a_failed_change_leaves_no_entry(db):
    boss, rep, _ = await _team(db)
    before = len(await _log(db, boss))
    with pytest.raises(HTTPException):
        await org_router.update_member(boss.user_id, MemberUpdate(permission='member'), user=boss, db=db)  # last admin
    assert len(await _log(db, boss)) == before
