"""The whole outreach loop against a real Postgres, with only the outside world faked
(email check, web research, the LLM, Gmail send, Gmail thread read).

import -> verify -> prioritize -> enrich -> draft -> approve -> send -> follow-up ->
reply. Skipped without TEST_DATABASE_URL. tests/conftest.py points DATABASE_URL at the
same test database, so code that opens its own connection never touches a real one.
"""

import io
import json
import os
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import crm_audit as audit_repo
from database.repositories import lead_messages as messages_repo
from database.repositories import leads as leads_repo
from models import LeadDecisionRequest
from models import LeadDraftRequest
from routers import leads as leads_router
from services import crm_proposals
from services import lead_followups
from services import lead_reply_sync
from tests.test_admin_overview import _user

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')

DRAFT = 'SUBJECT: Your backlog\nBODY:\nSaw you are hiring two SDRs. How do you work your backlog today?\n\nThanks,'
FOLLOWUP = 'SUBJECT: Re: Your backlog\nBODY:\nOne different angle: what would make this a no for you?\n\nThanks,'


@pytest_asyncio.fixture
async def env():
    engine = create_async_engine(TEST_DATABASE_URL)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        with patch('services.crm_proposals.get_session_factory', return_value=factory):
            yield SimpleNamespace(db=db, factory=factory)
    await engine.dispose()


def _llm(*replies):
    llm = MagicMock()
    llm.ainvoke = AsyncMock(side_effect=[SimpleNamespace(content=r) for r in replies])
    return llm


async def _import(db, user, rows):
    csv = 'Name,Company,Email\n' + ''.join(f'{n},{c},{e}\n' for n, c, e in rows)
    return await leads_router.import_leads(UploadFile(file=io.BytesIO(csv.encode()), filename='b.csv'), user=user, db=db)


async def _verify(db, user, bad_marker='bad.invalid'):
    async def fake(email):
        return {'valid': bad_marker not in email, 'reason': 'test', 'provider': 'free'}
    with patch('routers.leads.lead_verification.verify_email', fake):
        return await leads_router.verify_leads(user=user, db=db)


async def _draft(db, user, lead_id, *llm_replies, kind='initial'):
    with patch('services.lead_drafting.get_llm', return_value=_llm(*llm_replies)):
        return await leads_router.draft_for_lead(lead_id, LeadDraftRequest(kind=kind), user=user, db=db)


async def _approve(env, user, message, *, gmail_result=None):
    result = gmail_result or {'message_id': f'm-{uuid4().hex[:6]}', 'thread_id': f't-{uuid4().hex[:6]}'}
    with patch('services.crm_proposals.crm_executors.execute', return_value=result) as ex:
        row = await crm_proposals.execute_proposal(audit_id=message.crm_audit_id, user_id=user.user_id)
    return row, ex


async def _status(db, user, lead_id):
    db.expire_all()
    return (await leads_router.get_lead(lead_id, user=user, db=db)).status


async def _sent_lead(env, user):
    """One lead taken all the way to 'sent'. Returns (lead_id, thread_id)."""
    db = env.db
    email = f'{uuid4()}@acme.com'
    result = await _import(db, user, [('Ana Ruiz', 'Acme', email)])
    lead_id = result.imported[0].id
    await _verify(db, user)
    message = await _draft(db, user, lead_id, DRAFT)
    row, _ = await _approve(env, user, message, gmail_result={'message_id': 'm1', 'thread_id': 'thread-1'})
    assert row.status == 'executed'
    return lead_id, 'thread-1'


def _thread(reply_from, *, gmail_id='g-reply-1', body='Sounds interesting, tell me more'):
    payload = {'thread_id': 'thread-1', 'messages': [
        {'id': 'm1', 'from': 'me@us.com', 'subject': 'Your backlog', 'body': 'x'},
        {'id': gmail_id, 'from': reply_from, 'subject': 'Re: Your backlog', 'body': body},
    ]}
    tool = MagicMock()
    tool.func.return_value = json.dumps(payload)
    return tool


class TestHappyPath:
    async def test_import_to_sent_updates_every_record(self, env):
        db, user = env.db, await _user(env.db)
        emails = [f'{uuid4()}@acme.com', f'{uuid4()}@globex.com', f'{uuid4()}@bad.invalid']
        imported = await _import(db, user, [('Ana', 'Acme', emails[0]), ('Bo', '', emails[1]), ('Cy', 'Bad', emails[2])])
        assert len(imported.imported) == 3

        verified = await _verify(db, user)
        assert (verified.valid, verified.invalid) == (2, 1)

        scored = await leads_router.prioritize_leads(user=user, db=db)
        assert len(scored) == 2
        by_name = {l.name: l.priority_score for l in scored}
        assert by_name['Ana'] > by_name['Bo']  # has a company

        ana = next(l for l in scored if l.name == 'Ana')
        with patch('routers.leads.lead_enrichment.enrich_lead',
                   AsyncMock(return_value={'summary': 'Acme is hiring SDRs.', 'generated_at': 'now'})):
            await leads_router.enrich_lead(ana.id, user=user, db=db)

        message = await _draft(db, user, ana.id, DRAFT)
        assert message.status == 'pending_approval' and message.kind == 'initial'
        assert await _status(db, user, ana.id) == 'pending_approval'
        audit = await audit_repo.get_for_user(db, audit_id=message.crm_audit_id, user_id=user.user_id)
        assert audit.status == 'pending' and audit.payload['to'] == emails[0]  # nothing sent yet

        row, executor = await _approve(env, user, message, gmail_result={'message_id': 'm1', 'thread_id': 'thread-1'})
        assert row.status == 'executed'
        assert executor.call_args.args[:2] == ('gmail', 'send_email')

        lead = await leads_router.get_lead(ana.id, user=user, db=db)
        assert lead.status == 'sent' and lead.gmail_thread_id == 'thread-1'
        assert [m.status for m in lead.messages] == ['sent']

    async def test_nothing_is_sent_without_approval(self, env):
        db, user = env.db, await _user(env.db)
        lead_id = (await _import(db, user, [('Ana', 'Acme', f'{uuid4()}@acme.com')])).imported[0].id
        await _verify(db, user)
        with patch('services.crm_proposals.crm_executors.execute') as ex:
            await _draft(db, user, lead_id, DRAFT)
        ex.assert_not_called()


class TestSendGuardInThePipeline:
    async def test_daily_cap_blocks_the_next_send_and_the_lead_goes_back_to_ready(self, env, monkeypatch):
        monkeypatch.setenv('OUTREACH_DAILY_SEND_CAP', '1')
        db, user = env.db, await _user(env.db)
        res = await _import(db, user, [('Ana', 'A', f'{uuid4()}@a.com'), ('Bo', 'B', f'{uuid4()}@b.com')])
        await _verify(db, user)
        first, second = (l.id for l in res.imported)
        m1 = await _draft(db, user, first, DRAFT)
        m2 = await _draft(db, user, second, DRAFT)

        ok, _ = await _approve(env, user, m1)
        assert ok.status == 'executed'
        blocked, executor = await _approve(env, user, m2)
        executor.assert_not_called()
        assert blocked.status == 'failed' and 'cap reached' in blocked.result['error']
        assert await _status(db, user, second) == 'ready'

    async def test_lead_opted_out_after_drafting_is_never_emailed(self, env):
        db, user = env.db, await _user(env.db)
        lead_id = (await _import(db, user, [('Ana', 'A', f'{uuid4()}@a.com')])).imported[0].id
        await _verify(db, user)
        message = await _draft(db, user, lead_id, DRAFT)
        lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
        await leads_repo.update_status(db, lead=lead, status='do_not_contact')
        row, executor = await _approve(env, user, message)
        executor.assert_not_called()
        assert row.status == 'failed' and 'do not contact' in row.result['error']
        assert await _status(db, user, lead_id) == 'do_not_contact'  # not resurrected to ready


class TestFollowUps:
    async def _age(self, env, lead_id, days):
        await env.db.execute(text('UPDATE leads SET last_contacted_at = :t WHERE id = :i'),
                             {'t': datetime.now(timezone.utc) - timedelta(days=days), 'i': lead_id})
        await env.db.commit()

    async def test_silent_lead_gets_one_followup_draft_that_waits_for_approval(self, env):
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        assert await lead_followups.propose_due_followups(db) == 0  # too soon

        await self._age(env, lead_id, 4)
        with patch('services.lead_drafting.get_llm', return_value=_llm(FOLLOWUP)):
            assert await lead_followups.propose_due_followups(db) >= 1
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        followup = [m for m in lead.messages if m.kind == 'followup']
        assert len(followup) == 1 and followup[0].status == 'pending_approval'
        assert lead.status == 'pending_approval'

        # Running the job again must not stack a second draft.
        with patch('services.lead_drafting.get_llm', return_value=_llm(FOLLOWUP)):
            await lead_followups.propose_due_followups(db)
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        assert len([m for m in lead.messages if m.kind == 'followup']) == 1

    async def test_rejecting_a_followup_keeps_the_lead_contacted_and_is_not_redrafted(self, env):
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        await self._age(env, lead_id, 4)
        with patch('services.lead_drafting.get_llm', return_value=_llm(FOLLOWUP)):
            await lead_followups.propose_due_followups(db)
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        pending = next(m for m in lead.messages if m.kind == 'followup')

        await crm_proposals.cancel_proposal(audit_id=pending.crm_audit_id, user_id=user.user_id)
        assert await _status(db, user, lead_id) == 'sent'  # NOT 'ready' (first-email queue)

        with patch('services.lead_drafting.get_llm', return_value=_llm(FOLLOWUP)) as llm:
            await lead_followups.propose_due_followups(db)
        assert llm.return_value.ainvoke.await_count == 0


class TestReplies:
    async def _sync(self, db, lead_id, user, thread, intent):
        lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
        with patch('services.lead_reply_sync.gmail_get_thread', thread), \
             patch('services.lead_reply_sync.classify_reply', AsyncMock(return_value=intent)):
            return await lead_reply_sync.sync_lead_replies(db, lead=lead, user_id=user.user_id)

    async def test_a_plain_no_pauses_the_lead_and_the_rep_can_stop_it(self, env):
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        await self._sync(db, lead_id, user, _thread(lead.email, body='not interested'), 'declined')
        assert await _status(db, user, lead_id) == 'awaiting_decision'
        await TestFollowUps()._age(env, lead_id, 10)
        assert await lead_followups.propose_due_followups(db) == 0, 'paused lead was followed up'
        with pytest.raises(Exception):  # cannot draft to a paused lead
            await leads_router.draft_for_lead(
                lead_id, LeadDraftRequest(kind='followup'), user=user, db=db)
        stopped = await leads_router.decide_paused_lead(
            lead_id, LeadDecisionRequest(action='stop'), user=user, db=db)
        assert stopped.status == 'do_not_contact' and stopped.review_decision == 'stopped'
        with pytest.raises(Exception):  # already decided
            await leads_router.decide_paused_lead(
                lead_id, LeadDecisionRequest(action='stop'), user=user, db=db)

    async def test_the_rep_can_keep_going_and_the_paused_lead_becomes_a_project(self, env):
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        await self._sync(db, lead_id, user, _thread(lead.email, body='not now'), 'declined')
        kept = await leads_router.decide_paused_lead(
            lead_id, LeadDecisionRequest(action='continue'), user=user, db=db)
        assert kept.status == 'converted' and kept.deal_id is not None
        assert kept.review_decision == 'continued'

    async def test_opt_out_reply_blocks_the_lead_and_stops_follow_ups(self, env):
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        new = await self._sync(db, lead_id, user, _thread(lead.email, body='no thanks, stop'), 'opt_out')
        assert len(new) == 1
        assert await _status(db, user, lead_id) == 'do_not_contact'
        await TestFollowUps()._age(env, lead_id, 10)
        assert await lead_followups.propose_due_followups(db) == 0

    async def test_reply_is_found_even_while_a_followup_waits_for_approval(self, env):
        """A lead answers while our follow-up draft is still in the approval queue.
        The reply must be noticed (background sync) so nobody sends 'just following
        up' to someone who already replied."""
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        await TestFollowUps()._age(env, lead_id, 4)
        with patch('services.lead_drafting.get_llm', return_value=_llm(FOLLOWUP)):
            await lead_followups.propose_due_followups(db)
        assert await _status(db, user, lead_id) == 'pending_approval'

        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        with patch('services.lead_reply_sync.gmail_get_thread', _thread(lead.email)), \
             patch('services.lead_reply_sync.classify_reply', AsyncMock(return_value='unclear')):
            await lead_reply_sync.sync_all_sent_leads(db)

        after = await leads_router.get_lead(lead_id, user=user, db=db)
        assert any(m.direction == 'inbound' for m in after.messages), 'reply was never ingested'

    async def test_followup_is_blocked_if_the_lead_replied_after_it_was_drafted(self, env):
        db, user = env.db, await _user(env.db)
        lead_id, _ = await _sent_lead(env, user)
        await TestFollowUps()._age(env, lead_id, 4)
        with patch('services.lead_drafting.get_llm', return_value=_llm(FOLLOWUP)):
            await lead_followups.propose_due_followups(db)
        lead = await leads_router.get_lead(lead_id, user=user, db=db)
        followup = next(m for m in lead.messages if m.kind == 'followup')
        await messages_repo.create(
            db, user_id=user.user_id, lead_id=lead_id, direction='inbound', kind='reply',
            subject='Re', body='yes!', status='received', gmail_message_id='g-late',
        )
        row, executor = await _approve(env, user, followup)
        executor.assert_not_called()
        assert row.status == 'failed' and 'replied' in row.result['error']


class TestEditedDraftIsRechecked:
    """A rep who edits a draft can reintroduce what the generator was stopped from
    writing (an unfilled [Name], an empty body). Save shows notes; approve refuses."""

    async def _pending(self, env, user):
        email = f'{uuid4()}@acme.com'
        result = await _import(env.db, user, [('Ana Ruiz', 'Acme', email)])
        await _verify(env.db, user)
        return await _draft(env.db, user, result.imported[0].id, DRAFT)

    async def _edit(self, message, user, **fields):
        return await crm_proposals.edit_proposal(
            audit_id=message.crm_audit_id, user_id=user.user_id, field_updates=fields
        )

    async def test_clean_draft_has_no_blocking_note(self, env):
        from routers.crm_confirmations import _to_response

        user = await _user(env.db)
        message = await self._pending(env, user)
        row = await audit_repo.get_for_user(env.db, audit_id=message.crm_audit_id, user_id=user.user_id)
        assert not any(n.startswith('Fix before sending') for n in _to_response(row, 's').warnings)

    async def test_editing_in_a_placeholder_is_flagged_on_the_response(self, env):
        from routers.crm_confirmations import _to_response

        user = await _user(env.db)
        message = await self._pending(env, user)
        row = await self._edit(message, user, body='Hi [First Name], quick question about your backlog?')
        notes = _to_response(row, 's').warnings
        assert notes and notes[0].startswith('Fix before sending') and '[First Name]' in notes[0]

    async def test_approving_unfinished_text_is_refused_and_stays_pending(self, env):
        user = await _user(env.db)
        message = await self._pending(env, user)
        await self._edit(message, user, body='Hi [First Name], quick question?')
        with patch('services.crm_proposals.crm_executors.execute') as sent:
            with pytest.raises(crm_proposals.ProposalInvalidError):
                await crm_proposals.execute_proposal(audit_id=message.crm_audit_id, user_id=user.user_id)
        sent.assert_not_called()
        row = await audit_repo.get_for_user(env.db, audit_id=message.crm_audit_id, user_id=user.user_id)
        assert row.status == 'pending'

    async def test_fixing_the_draft_then_approving_sends_it(self, env):
        user = await _user(env.db)
        message = await self._pending(env, user)
        await self._edit(message, user, body='Hi [First Name], quick question?')
        await self._edit(message, user, body='Hi Ana, quick question about your backlog?')
        row, executor = await _approve(env, user, message)
        assert row.status == 'executed'
        executor.assert_called_once()

    async def test_emptying_the_body_is_refused(self, env):
        user = await _user(env.db)
        message = await self._pending(env, user)
        await self._edit(message, user, body='   ')
        with pytest.raises(crm_proposals.ProposalInvalidError):
            await crm_proposals.execute_proposal(audit_id=message.crm_audit_id, user_id=user.user_id)
