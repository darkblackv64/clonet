"""What a head of sales needs when people change: reassign a Project, remove someone.
Found missing in a simulation: only a Project's owner could move it, so a rep who
left (or went on holiday) left their deals stuck with no way for the admin to act.
Real Postgres; skipped without TEST_DATABASE_URL."""

import os

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database import access
from database.repositories import chat_sessions as sessions_repo
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from models import HandoffCreate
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


class TestAdminReassign:
    async def test_admin_moves_any_project_and_the_history_says_an_admin_did_it(self, db):
        boss, sdr, ae = await _team(db)
        d = await deals_repo.create(db, user_id=sdr.user_id, name='Acme')
        did = d.id
        out = await admin_router.admin_reassign_project(
            did, HandoffCreate(to_user_id=ae.user_id, note='Ana is out this month'), user=boss, db=db)
        assert (out.from_user_id, out.to_user_id) == (sdr.user_id, ae.user_id)
        assert out.packet['by_admin'] is True and out.packet['performed_by'] == str(boss.user_id)
        assert await access.deal_role(db, deal_id=did, user_id=ae.user_id) == 'owner'
        assert await access.deal_role(db, deal_id=did, user_id=sdr.user_id) == 'collaborator'
        # the admin did not become a member
        assert await access.deal_role(db, deal_id=did, user_id=boss.user_id) is None

    async def test_a_member_cannot_and_neither_can_an_admin_of_another_team(self, db):
        boss, sdr, ae = await _team(db)
        other_boss, _, _ = await _team(db)
        d = await deals_repo.create(db, user_id=sdr.user_id, name='Acme')
        did = d.id
        for caller, code in ((sdr, 403), (other_boss, 404)):
            with pytest.raises(HTTPException) as err:
                await admin_router.admin_reassign_project(
                    did, HandoffCreate(to_user_id=ae.user_id), user=caller, db=db)
            assert err.value.status_code == code
        assert await access.deal_role(db, deal_id=did, user_id=sdr.user_id) == 'owner'

    async def test_target_must_be_in_the_team_and_not_already_the_owner(self, db):
        boss, sdr, ae = await _team(db)
        outsider = await _user(db)
        await access.ensure_personal_org(db, outsider.user_id)
        await db.commit()
        d = await deals_repo.create(db, user_id=sdr.user_id, name='Acme')
        did = d.id
        for target in (outsider.user_id, sdr.user_id):
            with pytest.raises(HTTPException) as err:
                await admin_router.admin_reassign_project(did, HandoffCreate(to_user_id=target), user=boss, db=db)
            assert err.value.status_code == 400


class TestRemoveMember:
    async def test_owned_projects_go_to_the_admin_by_default_and_the_person_loses_access(self, db):
        boss, sdr, ae = await _team(db)
        owned = await deals_repo.create(db, user_id=sdr.user_id, name='Owned')
        helping = await deals_repo.create(db, user_id=ae.user_id, name='Helping')
        oid, hid = owned.id, helping.id
        await team_repo.add_collaborator(db, deal_id=hid, actor_id=ae.user_id, user_id=sdr.user_id)
        chat = await sessions_repo.create(db, user_id=sdr.user_id, type='deal', deal_id=oid)
        out = await org_router.remove_member(sdr.user_id, reassign_to=None, user=boss, db=db)
        assert out.reassigned_projects == 1 and out.reassigned_to == boss.user_id and out.left_projects == 1  # the one Project they only helped on
        assert await access.deal_role(db, deal_id=oid, user_id=boss.user_id) == 'owner'
        assert await access.deal_role(db, deal_id=oid, user_id=sdr.user_id) is None
        assert await access.deal_role(db, deal_id=hid, user_id=sdr.user_id) is None
        assert await deals_repo.list_for_user(db, user_id=sdr.user_id) == []
        # the chat stays with the project for the new owner; the leaver cannot read it
        assert await sessions_repo.get_for_user(db, session_id=chat.id, user_id=boss.user_id) is not None
        assert await sessions_repo.get_for_user(db, session_id=chat.id, user_id=sdr.user_id) is None
        roster = await org_router.get_my_org(user=boss, db=db)
        assert sdr.email not in {m.email for m in roster.members}

    async def test_admin_can_choose_who_takes_over(self, db):
        boss, sdr, ae = await _team(db)
        d = await deals_repo.create(db, user_id=sdr.user_id, name='Owned')
        did = d.id
        out = await org_router.remove_member(sdr.user_id, reassign_to=ae.user_id, user=boss, db=db)
        assert out.reassigned_to == ae.user_id
        assert await access.deal_role(db, deal_id=did, user_id=ae.user_id) == 'owner'

    async def test_the_leaver_gets_a_fresh_workspace_and_keeps_their_own_data(self, db):
        boss, sdr, _ = await _team(db)
        await org_router.remove_member(sdr.user_id, reassign_to=None, user=boss, db=db)
        assert await access.get_membership(db, sdr.user_id) is None
        mine = await org_router.get_my_org(user=sdr, db=db)  # first visit after removal
        assert [m.email for m in mine.members] == [sdr.email] and mine.my_permission == 'admin'
        assert mine.id != (await access.get_membership(db, boss.user_id)).org_id

    async def test_guardrails(self, db):
        boss, sdr, ae = await _team(db)
        outsider = await _user(db)
        await access.ensure_personal_org(db, outsider.user_id)
        await db.commit()
        cases = [
            (dict(member_user_id=boss.user_id, reassign_to=None, user=boss), 409),      # yourself
            (dict(member_user_id=sdr.user_id, reassign_to=None, user=ae), 403),         # not an admin
            (dict(member_user_id=outsider.user_id, reassign_to=None, user=boss), 404),  # not on your team
            (dict(member_user_id=sdr.user_id, reassign_to=outsider.user_id, user=boss), 400),  # target outside
            (dict(member_user_id=sdr.user_id, reassign_to=sdr.user_id, user=boss), 400),       # target is leaver
        ]
        for kwargs, code in cases:
            with pytest.raises(HTTPException) as err:
                await org_router.remove_member(db=db, **kwargs)
            assert err.value.status_code == code, kwargs
        assert await access.get_membership(db, sdr.user_id) is not None  # nothing changed

    async def test_the_last_admin_cannot_be_removed_by_another_admin_demotion_trick(self, db):
        boss, sdr, _ = await _team(db)
        await org_router.update_member(sdr.user_id, __import__('models').MemberUpdate(permission='admin'), user=boss, db=db)
        out = await org_router.remove_member(boss.user_id, reassign_to=sdr.user_id, user=sdr, db=db)
        assert out.removed_user_id == boss.user_id  # fine: sdr is also an admin
        with pytest.raises(HTTPException) as err:  # now sdr is the only admin and cannot remove self
            await org_router.remove_member(sdr.user_id, reassign_to=None, user=sdr, db=db)
        assert err.value.status_code == 409


class TestRenameTeam:
    async def test_admin_renames_and_a_member_cannot(self, db):
        from models import OrgRename
        boss, sdr, _ = await _team(db)
        out = await org_router.rename_org(OrgRename(name='  Acme Revenue Team '), user=boss, db=db)
        assert out.name == 'Acme Revenue Team'
        assert (await org_router.get_my_org(user=sdr, db=db)).name == 'Acme Revenue Team'
        with pytest.raises(HTTPException) as err:
            await org_router.rename_org(OrgRename(name='Mine now'), user=sdr, db=db)
        assert err.value.status_code == 403
        with pytest.raises(HTTPException) as err:
            await org_router.rename_org(OrgRename(name='   '), user=boss, db=db)
        assert err.value.status_code == 400
