"""Shared Projects: members, shared chats, handoff (docs/12, phase 3), against a
real Postgres. Skipped unless TEST_DATABASE_URL is set (see test_team_access.py)."""

import os
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from auth.supabase import CurrentUser
from database import access
from database.models import DealHandoff
from database.models import DealMember
from database.repositories import chat_messages as messages_repo
from database.repositories import chat_sessions as sessions_repo
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from database.repositories import orgs as orgs_repo
from models import DealMemberAdd
from models import HandoffCreate
from models import MessageResponse
from routers import deal_team as deal_team_router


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
    return CurrentUser(user_id=user_id, email=email)


async def _team(db: AsyncSession, size: int = 3, functions=('sdr', 'ae', 'cs')):
    """An org of `size` people; the first is its admin. Returns the users."""
    admin = await _user(db)
    await access.ensure_personal_org(db, admin.user_id)
    await db.execute(
        text('UPDATE org_members SET function = :f WHERE user_id = :u'),
        {'f': functions[0], 'u': admin.user_id},
    )
    await db.commit()
    users = [admin]
    for fn in functions[1:size]:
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


async def _deal(db, owner: CurrentUser, **kw):
    return await deals_repo.create(db, user_id=owner.user_id, name='Acme', **kw)


class TestMembers:
    async def test_owner_adds_a_teammate_who_then_sees_the_project(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        assert await deals_repo.get_for_user(db, deal_id=did, user_id=ae.user_id) is None
        out = await deal_team_router.add_deal_member(
            did, DealMemberAdd(user_id=ae.user_id), user=sdr, db=db
        )
        assert {(m.email, m.role) for m in out} == {(sdr.email, 'owner'), (ae.email, 'collaborator')}
        assert {m.function for m in out} == {'sdr', 'ae'}
        assert (await deals_repo.get_for_user(db, deal_id=did, user_id=ae.user_id)) is not None
        info = (await deals_repo.get_team_info(db, deals=[deal], user_id=ae.user_id))[did]
        assert info == ('collaborator', sdr.user_id, 2)

    async def test_collaborator_cannot_add_or_remove_others(self, db):
        sdr, ae, cs = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        with pytest.raises(HTTPException) as err:
            await deal_team_router.add_deal_member(
                did, DealMemberAdd(user_id=cs.user_id), user=ae, db=db
            )
        assert err.value.status_code == 403
        with pytest.raises(HTTPException) as err:
            await deal_team_router.remove_deal_member(did, sdr.user_id, user=ae, db=db)
        assert err.value.status_code == 403

    async def test_cannot_add_someone_from_another_org(self, db):
        sdr, _, _ = await _team(db)
        outsider = await _user(db)
        await access.ensure_personal_org(db, outsider.user_id)
        await db.commit()
        deal = await _deal(db, sdr)
        did = deal.id
        with pytest.raises(HTTPException) as err:
            await deal_team_router.add_deal_member(
                did, DealMemberAdd(user_id=outsider.user_id), user=sdr, db=db
            )
        assert err.value.status_code == 400
        assert await deals_repo.get_for_user(db, deal_id=did, user_id=outsider.user_id) is None

    async def test_non_members_get_404_for_everything(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        for call in (
            deal_team_router.list_deal_members(did, user=ae, db=db),
            deal_team_router.list_deal_handoffs(did, user=ae, db=db),
            deal_team_router.add_deal_member(did, DealMemberAdd(user_id=ae.user_id), user=ae, db=db),
            deal_team_router.hand_off_deal(did, HandoffCreate(to_user_id=ae.user_id), user=ae, db=db),
        ):
            with pytest.raises(HTTPException) as err:
                await call
            assert err.value.status_code == 404

    async def test_adding_the_same_person_twice_is_a_conflict(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        with pytest.raises(HTTPException) as err:
            await deal_team_router.add_deal_member(
                did, DealMemberAdd(user_id=ae.user_id), user=sdr, db=db
            )
        assert err.value.status_code == 409

    async def test_owner_removes_a_collaborator_and_a_collaborator_can_leave(self, db):
        sdr, ae, cs = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        for u in (ae, cs):
            await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=u.user_id)
        await deal_team_router.remove_deal_member(did, ae.user_id, user=sdr, db=db)
        assert await deals_repo.get_for_user(db, deal_id=did, user_id=ae.user_id) is None
        await deal_team_router.remove_deal_member(did, cs.user_id, user=cs, db=db)
        assert await deals_repo.get_for_user(db, deal_id=did, user_id=cs.user_id) is None

    async def test_the_owner_cannot_be_removed(self, db):
        sdr, _, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        with pytest.raises(HTTPException) as err:
            await deal_team_router.remove_deal_member(did, sdr.user_id, user=sdr, db=db)
        assert err.value.status_code == 409


class TestHandoff:
    async def test_handoff_moves_ownership_and_records_it(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr, company_name='Acme Corp')
        did = deal.id
        out = await deal_team_router.hand_off_deal(
            did, HandoffCreate(to_user_id=ae.user_id, note='  Demo booked Tuesday  '), user=sdr, db=db
        )
        assert out.from_user_id == sdr.user_id and out.to_user_id == ae.user_id
        assert out.note == 'Demo booked Tuesday'
        assert out.packet['from_function'] == 'sdr' and out.packet['to_function'] == 'ae'
        assert out.packet['deal']['company_name'] == 'Acme Corp'
        assert await access.deal_role(db, deal_id=did, user_id=ae.user_id) == 'owner'
        assert await access.deal_role(db, deal_id=did, user_id=sdr.user_id) == 'collaborator'
        owners = (await db.execute(
            select(DealMember).where(DealMember.deal_id == did, DealMember.role == 'owner')
        )).scalars().all()
        assert len(owners) == 1
        assert (await team_repo.owner_map(db, [did])) == {did: ae.user_id}

    async def test_previous_owner_loses_owner_powers_new_owner_gains_them(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id)
        assert await deals_repo.delete_for_user(db, deal_id=did, user_id=sdr.user_id) is False
        with pytest.raises(HTTPException) as err:
            await deal_team_router.hand_off_deal(
                did, HandoffCreate(to_user_id=sdr.user_id), user=sdr, db=db
            )
        assert err.value.status_code == 403

    async def test_a_three_step_handoff_chain_keeps_everyone_on_the_project(self, db):
        sdr, ae, cs = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id)
        await team_repo.handoff(db, deal_id=did, actor_id=ae.user_id, to_user_id=cs.user_id, note='Signed')
        roles = {
            u.user_id: await access.deal_role(db, deal_id=did, user_id=u.user_id)
            for u in (sdr, ae, cs)
        }
        assert roles == {sdr.user_id: 'collaborator', ae.user_id: 'collaborator', cs.user_id: 'owner'}
        history = await deal_team_router.list_deal_handoffs(did, user=sdr, db=db)
        assert [(h.from_user_id, h.to_user_id) for h in history] == [
            (ae.user_id, cs.user_id), (sdr.user_id, ae.user_id)
        ]

    async def test_handoff_to_a_collaborator_promotes_them(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id)
        assert await access.deal_role(db, deal_id=did, user_id=ae.user_id) == 'owner'
        count = (await db.execute(
            select(DealMember).where(DealMember.deal_id == did, DealMember.user_id == ae.user_id)
        )).scalars().all()
        assert len(count) == 1

    async def test_handoff_rejects_self_and_outsiders_and_changes_nothing(self, db):
        sdr, _, _ = await _team(db)
        outsider = await _user(db)
        await access.ensure_personal_org(db, outsider.user_id)
        await db.commit()
        deal = await _deal(db, sdr)
        did = deal.id
        for target, code in ((sdr.user_id, 400), (outsider.user_id, 400)):
            with pytest.raises(HTTPException) as err:
                await deal_team_router.hand_off_deal(
                    did, HandoffCreate(to_user_id=target), user=sdr, db=db
                )
            assert err.value.status_code == code
        assert await access.deal_role(db, deal_id=did, user_id=sdr.user_id) == 'owner'
        assert (await db.execute(select(DealHandoff).where(DealHandoff.deal_id == did))).first() is None


class TestSharedChat:
    async def test_deal_chat_is_visible_to_members_and_general_chat_stays_private(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        shared = await sessions_repo.create(db, user_id=sdr.user_id, type='deal', deal_id=did)
        private = await sessions_repo.create(db, user_id=sdr.user_id, type='general')
        assert await sessions_repo.get_for_user(db, session_id=shared.id, user_id=ae.user_id) is None
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        assert await sessions_repo.get_for_user(db, session_id=shared.id, user_id=ae.user_id) is not None
        assert await sessions_repo.get_for_user(db, session_id=private.id, user_id=ae.user_id) is None
        listed = await sessions_repo.list_for_user(db, user_id=ae.user_id, deal_id=did)
        assert [s.id for s in listed] == [shared.id]
        assert private.id not in [s.id for s in await sessions_repo.list_for_user(db, user_id=ae.user_id)]

    async def test_messages_carry_their_author(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        session = await sessions_repo.create(db, user_id=sdr.user_id, type='deal', deal_id=did)
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        await messages_repo.add(db, session_id=session.id, role='user', content='hi', author_user_id=sdr.user_id)
        await messages_repo.add(db, session_id=session.id, role='user', content='hello', author_user_id=ae.user_id)
        await messages_repo.add(db, session_id=session.id, role='assistant', content='answer')
        rows = await messages_repo.list_for_session(db, session_id=session.id)
        out = [MessageResponse.model_validate(m) for m in rows]
        assert [m.author_user_id for m in out] == [sdr.user_id, ae.user_id, None]

    async def test_removed_member_loses_the_chat_even_if_they_started_it(self, db):
        sdr, ae, _ = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        started_by_ae = await sessions_repo.create(db, user_id=ae.user_id, type='deal', deal_id=did)
        await team_repo.remove_member(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        assert await sessions_repo.get_for_user(db, session_id=started_by_ae.id, user_id=ae.user_id) is None
        assert await sessions_repo.get_for_user(db, session_id=started_by_ae.id, user_id=sdr.user_id) is not None

    async def test_owner_can_delete_a_teammates_deal_chat_but_a_peer_cannot(self, db):
        sdr, ae, cs = await _team(db)
        deal = await _deal(db, sdr)
        did = deal.id
        for u in (ae, cs):
            await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=u.user_id)
        chat = await sessions_repo.create(db, user_id=ae.user_id, type='deal', deal_id=did)
        assert await sessions_repo.delete_for_user(db, session_id=chat.id, user_id=cs.user_id) is False
        assert await sessions_repo.delete_for_user(db, session_id=chat.id, user_id=sdr.user_id) is True

    async def test_general_chat_cannot_be_deleted_by_a_teammate(self, db):
        sdr, ae, _ = await _team(db)
        private = await sessions_repo.create(db, user_id=sdr.user_id, type='general')
        assert await sessions_repo.delete_for_user(db, session_id=private.id, user_id=ae.user_id) is False
        assert await sessions_repo.delete_for_user(db, session_id=private.id, user_id=sdr.user_id) is True


class TestMemoryIsScrubbedWhenTheProjectIsShared:
    MEMORY = {
        'hubspot': {'deals': [{'name': 'Acme renewal', 'amount': 5000}]},
        'gmail': {'total_results': 2, 'emails': [{'subject': 'Pricing', 'snippet': 'secret terms'}]},
        'slack': {'total': 1, 'mentions': [{'text': 'private dm text'}]},
    }

    async def _deal_with_memory(self, db, owner):
        deal = await _deal(db, owner, company_name='Acme')
        return await deals_repo.set_memory(db, deal=deal, memory=self.MEMORY)

    async def test_adding_a_collaborator_strips_raw_mail_and_slack_but_keeps_crm_facts(self, db):
        sdr, ae, _ = await _team(db)
        deal = await self._deal_with_memory(db, sdr)
        did = deal.id
        await team_repo.add_collaborator(db, deal_id=did, actor_id=sdr.user_id, user_id=ae.user_id)
        seen_by_ae = await deals_repo.get_for_user(db, deal_id=did, user_id=ae.user_id)
        blob = str(seen_by_ae.memory)
        assert 'secret terms' not in blob and 'private dm text' not in blob
        assert seen_by_ae.memory['hubspot']['deals'][0]['amount'] == 5000
        assert seen_by_ae.memory['gmail']['matches'] == 2 and seen_by_ae.memory['gmail']['private']
        assert seen_by_ae.memory['slack']['matches'] == 1

    async def test_handoff_rearms_the_background_alerts_for_the_new_owner(self, db):
        sdr, ae, _ = await _team(db)
        deal = await self._deal_with_memory(db, sdr)
        did = deal.id
        deal.stale_notified_at = deal.updated_at
        deal.closed_notified_ids = ['hs-1']
        await db.commit()
        await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id)
        fresh = await deals_repo.get_for_user(db, deal_id=did, user_id=ae.user_id)
        assert fresh.stale_notified_at is None and fresh.closed_notified_ids == []

    async def test_handoff_also_scrubs_and_the_packet_has_no_raw_content(self, db):
        sdr, ae, _ = await _team(db)
        deal = await self._deal_with_memory(db, sdr)
        did = deal.id
        record = await team_repo.handoff(db, deal_id=did, actor_id=sdr.user_id, to_user_id=ae.user_id)
        assert 'secret terms' not in str(record.packet) and 'private dm text' not in str(record.packet)
        assert record.packet['memory_sources'] == ['gmail', 'hubspot', 'slack']
        fresh = await deals_repo.get_for_user(db, deal_id=did, user_id=ae.user_id)
        assert 'secret terms' not in str(fresh.memory)
