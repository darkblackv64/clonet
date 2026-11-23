"""Invites, joining and member management, against a real Postgres.
Skipped unless TEST_DATABASE_URL is set (see tests/test_team_access.py)."""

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
from database.repositories import deals as deals_repo
from database.repositories import orgs as orgs_repo
from models import InviteAccept
from models import InviteCreate
from models import MemberUpdate
from routers import org as org_router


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


async def _invite(db, admin: CurrentUser, **kw) -> str:
    created = await org_router.create_invite(InviteCreate(**kw), user=admin, db=db)
    return created.token


class TestInvites:
    async def test_only_the_hash_is_stored_and_the_token_is_returned_once(self, db):
        admin = await _user(db)
        created = await org_router.create_invite(InviteCreate(function='ae'), user=admin, db=db)
        assert created.join_path == f'/join/{created.token}'
        row = (await db.execute(text('SELECT token_hash FROM org_invites WHERE id = :i'),
                                {'i': created.id})).scalar_one()
        assert row != created.token and row == orgs_repo.hash_token(created.token)
        listed = await org_router.list_invites(user=admin, db=db)
        assert all(not hasattr(i, 'token') for i in listed)

    async def test_a_plain_member_cannot_create_invites(self, db):
        admin, rep = await _user(db), await _user(db)
        token = await _invite(db, admin)
        await org_router.accept_invite(InviteAccept(token=token), user=rep, db=db)
        with pytest.raises(HTTPException) as err:
            await org_router.create_invite(InviteCreate(), user=rep, db=db)
        assert err.value.status_code == 403

    async def test_revoked_invite_cannot_be_used(self, db):
        admin, rep = await _user(db), await _user(db)
        created = await org_router.create_invite(InviteCreate(), user=admin, db=db)
        await org_router.revoke_invite(created.id, user=admin, db=db)
        with pytest.raises(HTTPException) as err:
            await org_router.accept_invite(InviteAccept(token=created.token), user=rep, db=db)
        assert err.value.status_code == 400

    async def test_an_admin_cannot_revoke_another_orgs_invite(self, db):
        admin_a, admin_b = await _user(db), await _user(db)
        created = await org_router.create_invite(InviteCreate(), user=admin_a, db=db)
        with pytest.raises(HTTPException) as err:
            await org_router.revoke_invite(created.id, user=admin_b, db=db)
        assert err.value.status_code == 404


class TestJoining:
    async def test_solo_user_joins_and_brings_their_deals(self, db):
        admin, rep = await _user(db), await _user(db)
        deal = await deals_repo.create(db, user_id=rep.user_id, name='Rep deal')
        old_org = deal.org_id
        token = await _invite(db, admin, function='sdr')
        resp = await org_router.accept_invite(InviteAccept(token=token), user=rep, db=db)
        admin_membership = await access.get_membership(db, admin.user_id)
        assert resp.id == admin_membership.org_id and resp.my_function == 'sdr'
        assert resp.my_permission == 'member'
        await db.refresh(deal)
        assert deal.org_id == admin_membership.org_id
        assert await orgs_repo.get_org(db, old_org) is None  # empty personal org removed
        # still theirs; the admin is not a member of it, so no access via the member path
        assert await deals_repo.get_for_user(db, deal_id=deal.id, user_id=rep.user_id) is not None
        assert await deals_repo.get_for_user(db, deal_id=deal.id, user_id=admin.user_id) is None
        assert await access.admin_can_read_deal(db, deal=deal, user_id=admin.user_id) is True

    async def test_token_works_once(self, db):
        admin, a, b = await _user(db), await _user(db), await _user(db)
        token = await _invite(db, admin)
        await org_router.accept_invite(InviteAccept(token=token), user=a, db=db)
        with pytest.raises(HTTPException) as err:
            await org_router.accept_invite(InviteAccept(token=token), user=b, db=db)
        assert err.value.status_code == 400

    async def test_expired_and_unknown_tokens_get_the_same_answer(self, db):
        admin, rep = await _user(db), await _user(db)
        created = await org_router.create_invite(InviteCreate(), user=admin, db=db)
        await db.execute(
            text('UPDATE org_invites SET expires_at = :t WHERE id = :i'),
            {'t': datetime.now(timezone.utc) - timedelta(minutes=1), 'i': created.id},
        )
        await db.commit()
        for token in (created.token, 'not-a-real-token-at-all'):
            with pytest.raises(HTTPException) as err:
                await org_router.accept_invite(InviteAccept(token=token), user=rep, db=db)
            assert err.value.status_code == 400

    async def test_invite_bound_to_an_email_rejects_other_people(self, db):
        admin, rep, other = await _user(db), await _user(db), await _user(db)
        token = await _invite(db, admin, invited_email=rep.email.upper())
        with pytest.raises(HTTPException) as err:
            await org_router.accept_invite(InviteAccept(token=token), user=other, db=db)
        assert err.value.status_code == 403
        await org_router.accept_invite(InviteAccept(token=token), user=rep, db=db)

    async def test_someone_already_in_a_team_is_refused(self, db):
        admin_a, admin_b, rep = await _user(db), await _user(db), await _user(db)
        await org_router.accept_invite(
            InviteAccept(token=await _invite(db, admin_a)), user=rep, db=db
        )
        with pytest.raises(HTTPException) as err:
            await org_router.accept_invite(
                InviteAccept(token=await _invite(db, admin_b)), user=rep, db=db
            )
        assert err.value.status_code == 409
        still = await access.get_membership(db, rep.user_id)
        assert still.org_id == (await access.get_membership(db, admin_a.user_id)).org_id

    async def test_failed_join_does_not_burn_the_invite(self, db):
        admin_a, admin_b = await _user(db), await _user(db)
        rep, fresh = await _user(db), await _user(db)
        await org_router.accept_invite(
            InviteAccept(token=await _invite(db, admin_a)), user=rep, db=db
        )
        token = await _invite(db, admin_b)
        with pytest.raises(HTTPException):
            await org_router.accept_invite(InviteAccept(token=token), user=rep, db=db)
        await org_router.accept_invite(InviteAccept(token=token), user=fresh, db=db)


class TestVerifiedEmailInvites:
    """An invite meant for one address must not be claimable by someone who only TYPED
    that address when signing up."""

    async def test_an_unverified_account_cannot_use_an_invite_bound_to_its_email(self, db):
        admin, rep = await _user(db), await _user(db)
        token = await _invite(db, admin, invited_email=rep.email)
        unverified = CurrentUser(user_id=rep.user_id, email=rep.email, email_verified=False)
        with pytest.raises(HTTPException) as err:
            await org_router.accept_invite(InviteAccept(token=token), user=unverified, db=db)
        assert err.value.status_code == 403 and 'Confirm your email' in err.value.detail
        # the failed attempt did not burn the invite
        await org_router.accept_invite(InviteAccept(token=token), user=rep, db=db)

    async def test_an_open_invite_does_not_need_a_verified_email(self, db):
        admin, rep = await _user(db), await _user(db)
        token = await _invite(db, admin)
        unverified = CurrentUser(user_id=rep.user_id, email=rep.email, email_verified=False)
        await org_router.accept_invite(InviteAccept(token=token), user=unverified, db=db)

    def test_the_login_token_claim_is_read_from_user_metadata(self):
        from auth.supabase import _payload_to_user
        sub = str(uuid4())
        assert _payload_to_user({'sub': sub, 'email': 'a@b.test', 'user_metadata': {'email_verified': True}}).email_verified is True
        assert _payload_to_user({'sub': sub, 'email': 'a@b.test', 'user_metadata': {}}).email_verified is False
        assert _payload_to_user({'sub': sub, 'email': 'a@b.test'}).email_verified is False
        assert _payload_to_user({'sub': sub, 'email': 'a@b.test', 'email_verified': True}).email_verified is True


class TestMembers:
    async def test_member_sets_own_function_but_not_permission_or_others(self, db):
        admin, rep, peer = await _user(db), await _user(db), await _user(db)
        for u in (rep, peer):
            await org_router.accept_invite(
                InviteAccept(token=await _invite(db, admin)), user=u, db=db
            )
        out = await org_router.update_member(
            rep.user_id, MemberUpdate(function='cs'), user=rep, db=db
        )
        assert out.function == 'cs'
        for target, body in ((rep.user_id, MemberUpdate(permission='admin')),
                             (peer.user_id, MemberUpdate(function='ae'))):
            with pytest.raises(HTTPException) as err:
                await org_router.update_member(target, body, user=rep, db=db)
            assert err.value.status_code == 403

    async def test_admin_can_promote_and_the_last_admin_cannot_demote_themselves(self, db):
        admin, rep = await _user(db), await _user(db)
        await org_router.accept_invite(InviteAccept(token=await _invite(db, admin)), user=rep, db=db)
        with pytest.raises(HTTPException) as err:
            await org_router.update_member(
                admin.user_id, MemberUpdate(permission='member'), user=admin, db=db
            )
        assert err.value.status_code == 409
        await org_router.update_member(rep.user_id, MemberUpdate(permission='admin'), user=admin, db=db)
        await org_router.update_member(admin.user_id, MemberUpdate(permission='member'), user=admin, db=db)

    async def test_admin_cannot_touch_a_member_of_another_org(self, db):
        admin_a, admin_b = await _user(db), await _user(db)
        await access.ensure_personal_org(db, admin_a.user_id)
        await db.commit()
        with pytest.raises(HTTPException) as err:
            await org_router.update_member(
                admin_a.user_id, MemberUpdate(function='ae'), user=admin_b, db=db
            )
        assert err.value.status_code == 404

    async def test_org_listing_shows_teammates_but_never_another_orgs(self, db):
        admin, rep, stranger = await _user(db), await _user(db), await _user(db)
        await org_router.accept_invite(InviteAccept(token=await _invite(db, admin)), user=rep, db=db)
        mine = await org_router.get_my_org(user=admin, db=db)
        emails = {m.email for m in mine.members}
        assert emails == {admin.email, rep.email}
        theirs = await org_router.get_my_org(user=stranger, db=db)
        assert {m.email for m in theirs.members} == {stranger.email}
