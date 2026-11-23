"""What the assistant is told about people in a shared Project chat. Found in a
multi-user simulation: it could not tell who was asking, and handoff notes never
reached the next owner's assistant. Real Postgres; skipped without TEST_DATABASE_URL."""

import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from auth.supabase import CurrentUser
from database import access
from database.repositories import deal_team as team_repo
from database.repositories import deals as deals_repo
from database.repositories import orgs as orgs_repo
from routers import chat as chat_router
from services import team_context

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')
needs_db = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


async def _team(db: AsyncSession):
    users = []
    for i in range(2):
        uid = uuid4()
        await db.execute(text('INSERT INTO auth.users (id,email) VALUES (:i,:e)'),
                         {'i': uid, 'e': f'{"ana" if i == 0 else "carlos"}.{uid.hex[:6]}@t.invalid'})
        users.append(CurrentUser(user_id=uid, email=None))
    await db.commit()
    await access.ensure_personal_org(db, users[0].user_id)
    await db.execute(text("UPDATE org_members SET function='sdr' WHERE user_id=:u"), {'u': users[0].user_id})
    await db.commit()
    org = (await access.get_membership(db, users[0].user_id)).org_id
    _, raw = await orgs_repo.create_invite(db, org_id=org, created_by=users[0].user_id,
                                           permission='member', function='ae', invited_email=None)
    await orgs_repo.accept_invite(db, raw_token=raw, user_id=users[1].user_id, user_email=None)
    return users


@needs_db
class TestTeamContext:
    async def test_solo_project_gets_no_extra_context(self, db):
        ana, _ = await _team(db)
        deal = await deals_repo.create(db, user_id=ana.user_id, name='Solo')
        ctx, names = await team_context.build(db, deal=deal, user_id=ana.user_id, prior_authors=set())
        assert ctx is None and names is None

    async def test_handoff_note_and_speaker_identity_reach_the_assistant(self, db):
        ana, carlos = await _team(db)
        deal = await deals_repo.create(db, user_id=ana.user_id, name='Acme')
        did = deal.id
        await team_repo.handoff(db, deal_id=did, actor_id=ana.user_id, to_user_id=carlos.user_id,
                                note='Promised the SOC2 report within 2 weeks')
        deal = await deals_repo.get_for_user(db, deal_id=did, user_id=carlos.user_id)
        ctx, names = await team_context.build(db, deal=deal, user_id=carlos.user_id, prior_authors={ana.user_id})
        assert 'You are speaking with Carlos' in ctx and '(AE)' in ctx
        assert 'Ana' in ctx and '(SDR)' in ctx
        assert 'Promised the SOC2 report within 2 weeks' in ctx
        assert 'brackets' in ctx
        assert set(names) >= {ana.user_id, carlos.user_id}


class TestHistoryLabelling:
    def _msg(self, role, content, author=None):
        return SimpleNamespace(role=role, content=content, author_user_id=author)

    def test_each_persons_message_is_prefixed_with_their_name_in_a_shared_chat(self):
        a, c = uuid4(), uuid4()
        hist = chat_router._messages_to_langchain_history(
            [self._msg('user', 'status?', a), self._msg('assistant', 'it is stalled'),
             self._msg('user', 'what did Ana ask?', c)],
            {a: 'Ana (SDR)', c: 'Carlos (AE)'},
        )
        assert [m.content for m in hist] == [
            '[Ana (SDR)]: status?', 'it is stalled', '[Carlos (AE)]: what did Ana ask?']

    def test_solo_chats_are_unchanged(self):
        hist = chat_router._messages_to_langchain_history([self._msg('user', 'hi', uuid4())], None)
        assert hist[0].content == 'hi'

    def test_current_message_is_labelled_only_when_names_are_given(self):
        me = CurrentUser(user_id=uuid4(), email=None)
        assert chat_router._current_message('hello', me, None).content == 'hello'
        assert chat_router._current_message('hello', me, {me.user_id: 'Carlos (AE)'}).content == '[Carlos (AE)]: hello'
