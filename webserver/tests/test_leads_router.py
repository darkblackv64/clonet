"""Leads API (routers/leads.py): the main product path.

Real Postgres; skipped without TEST_DATABASE_URL. Handlers are called directly,
like the other router tests. External services (email check, web research, LLM)
are patched; the database and the access scoping are real.
"""

import io
import os
from unittest.mock import AsyncMock
from unittest.mock import patch
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.repositories import leads as leads_repo
from models import LeadDraftRequest
from routers import leads as leads_router
from tests.test_admin_overview import _user

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


async def _lead(db, owner, email=None, **kw):
    lead = await leads_repo.create(
        db, user_id=owner.user_id, name='Lead', email=email or f'{uuid4()}@x.com', **kw
    )
    return lead


def _upload(text: str | bytes) -> UploadFile:
    data = text.encode('utf-8') if isinstance(text, str) else text
    return UploadFile(file=io.BytesIO(data), filename='backlog.csv')


class TestImport:
    async def test_import_saves_leads_for_the_caller_only(self, db):
        a, b = await _user(db), await _user(db)
        email = f'{uuid4()}@acme.com'
        result = await leads_router.import_leads(
            _upload(f'Name,Company,Email\nAna,Acme,{email}\n'), user=a, db=db
        )
        assert len(result.imported) == 1
        assert [l.email for l in await leads_router.list_leads(user=a, db=db)] == [email]
        assert await leads_router.list_leads(user=b, db=db) == []

    async def test_same_email_for_two_users_is_not_a_duplicate(self, db):
        a, b = await _user(db), await _user(db)
        email = f'{uuid4()}@shared.com'
        csv = f'Name,Email\nAna,{email}\n'
        await leads_router.import_leads(_upload(csv), user=a, db=db)
        second = await leads_router.import_leads(_upload(csv), user=b, db=db)
        assert len(second.imported) == 1 and second.duplicates == 0

    async def test_reimport_counts_duplicates(self, db):
        a = await _user(db)
        csv = f'Name,Email\nAna,{uuid4()}@x.com\n'
        await leads_router.import_leads(_upload(csv), user=a, db=db)
        again = await leads_router.import_leads(_upload(csv), user=a, db=db)
        assert again.duplicates == 1 and not again.imported

    async def test_non_utf8_file_is_a_clear_400(self, db):
        a = await _user(db)
        with pytest.raises(HTTPException) as exc:
            await leads_router.import_leads(_upload(b'Name,Email\n\xff\xfe,x@y.com\n'), user=a, db=db)
        assert exc.value.status_code == 400 and 'UTF-8' in exc.value.detail

    async def test_bom_file_from_excel_keeps_the_name(self, db):
        a = await _user(db)
        raw = '﻿Name,Company,Email\nCy Dan,Foo,'.encode('utf-8') + f'{uuid4()}@foo.com\n'.encode()
        result = await leads_router.import_leads(_upload(raw), user=a, db=db)
        assert result.imported[0].name == 'Cy Dan'


class TestOwnershipScoping:
    """One user must never read or change another user's leads."""

    async def test_other_users_lead_is_404_everywhere(self, db):
        owner, intruder = await _user(db), await _user(db)
        lead = await _lead(db, owner)
        calls = [
            leads_router.get_lead(lead.id, user=intruder, db=db),
            leads_router.enrich_lead(lead.id, user=intruder, db=db),
            leads_router.draft_for_lead(lead.id, LeadDraftRequest(kind='initial'), user=intruder, db=db),
            leads_router.check_lead_replies(lead.id, user=intruder, db=db),
            leads_router.do_not_contact(lead.id, user=intruder, db=db),
            leads_router.convert_lead_to_deal(lead.id, user=intruder, db=db),
            leads_router.delete_lead(lead.id, user=intruder, db=db),
        ]
        for call in calls:
            with pytest.raises(HTTPException) as exc:
                await call
            assert exc.value.status_code == 404
        # ...and nothing changed for the real owner.
        assert (await leads_router.get_lead(lead.id, user=owner, db=db)).status == 'new'


class TestVerifyAndPrioritize:
    async def test_verify_moves_valid_to_ready_and_invalid_out_of_the_pipeline(self, db):
        a = await _user(db)
        good = await _lead(db, a, email=f'{uuid4()}@good.com')
        bad = await _lead(db, a, email=f'{uuid4()}@bad.invalid')

        async def fake_verify(email):
            return {'valid': 'good.com' in email}

        with patch('routers.leads.lead_verification.verify_email', fake_verify):
            result = await leads_router.verify_leads(user=a, db=db)
        assert (result.checked, result.valid, result.invalid) == (2, 1, 1)
        assert (await leads_router.get_lead(good.id, user=a, db=db)).status == 'ready'
        assert (await leads_router.get_lead(bad.id, user=a, db=db)).status == 'invalid_email'

    async def test_verify_does_not_touch_other_users_leads(self, db):
        a, b = await _user(db), await _user(db)
        theirs = await _lead(db, b)
        with patch('routers.leads.lead_verification.verify_email', AsyncMock(return_value={'valid': True})):
            result = await leads_router.verify_leads(user=a, db=db)
        assert result.checked == 0
        assert (await leads_router.get_lead(theirs.id, user=b, db=db)).status == 'new'

    async def test_prioritize_scores_only_ready_leads_and_company_ranks_higher(self, db):
        a = await _user(db)
        with_co = await _lead(db, a, company_name='Acme')
        without = await _lead(db, a)
        still_new = await _lead(db, a)
        for lead in (with_co, without):
            await leads_repo.update_status(db, lead=lead, status='ready')
        scored = await leads_router.prioritize_leads(user=a, db=db)
        by_id = {l.id: l.priority_score for l in scored}
        assert set(by_id) == {with_co.id, without.id}
        assert by_id[with_co.id] > by_id[without.id]
        assert (await leads_router.get_lead(still_new.id, user=a, db=db)).priority_score is None


class TestDraftingGuards:
    @pytest.mark.parametrize('status', ['invalid_email', 'do_not_contact'])
    async def test_cannot_draft_to_a_blocked_lead(self, db, status):
        a = await _user(db)
        lead = await _lead(db, a)
        await leads_repo.update_status(db, lead=lead, status=status)
        draft = AsyncMock()
        with patch('routers.leads.lead_drafting.generate_draft', draft):
            with pytest.raises(HTTPException) as exc:
                await leads_router.draft_for_lead(lead.id, LeadDraftRequest(kind='initial'), user=a, db=db)
        assert exc.value.status_code == 400
        draft.assert_not_awaited()

    async def test_do_not_contact_then_draft_is_blocked(self, db):
        a = await _user(db)
        lead = await _lead(db, a)
        await leads_router.do_not_contact(lead.id, user=a, db=db)
        with pytest.raises(HTTPException) as exc:
            await leads_router.draft_for_lead(lead.id, LeadDraftRequest(kind='initial'), user=a, db=db)
        assert exc.value.status_code == 400


class TestEnrich:
    async def test_enrich_stores_the_research_snapshot(self, db):
        a = await _user(db)
        lead = await _lead(db, a, company_name='Acme')
        with patch('routers.leads.lead_enrichment.enrich_lead',
                   AsyncMock(return_value={'summary': 'Acme sells anvils.', 'generated_at': 'now'})):
            out = await leads_router.enrich_lead(lead.id, user=a, db=db)
        assert out.research['summary'] == 'Acme sells anvils.'


class TestConvertAndDelete:
    async def test_convert_twice_is_409_and_blocked_lead_is_400(self, db):
        a = await _user(db)
        lead = await _lead(db, a, company_name='Acme')
        await leads_router.convert_lead_to_deal(lead.id, user=a, db=db)
        with pytest.raises(HTTPException) as again:
            await leads_router.convert_lead_to_deal(lead.id, user=a, db=db)
        assert again.value.status_code == 409

        dnc = await _lead(db, a)
        await leads_router.do_not_contact(dnc.id, user=a, db=db)
        with pytest.raises(HTTPException) as blocked:
            await leads_router.convert_lead_to_deal(dnc.id, user=a, db=db)
        assert blocked.value.status_code == 400

    async def test_delete_removes_the_lead(self, db):
        a = await _user(db)
        lead = await _lead(db, a)
        await leads_router.delete_lead(lead.id, user=a, db=db)
        with pytest.raises(HTTPException) as exc:
            await leads_router.get_lead(lead.id, user=a, db=db)
        assert exc.value.status_code == 404

    async def test_delete_cancels_the_leads_pending_approvals(self, db):
        """The audit FK is SET NULL, so an unsent draft's approval card stayed
        confirmable (and would still send) after its lead was deleted."""
        from database.repositories import crm_audit as crm_audit_repo

        a = await _user(db)
        lead = await _lead(db, a)
        row = await crm_audit_repo.create_pending(
            db, user_id=a.user_id, provider='gmail', action='send_email',
            payload={'to': 'x@example.com'}, lead_id=lead.id,
        )
        await leads_router.delete_lead(lead.id, user=a, db=db)
        after = await crm_audit_repo.get_for_user(db, audit_id=row.id, user_id=a.user_id)
        await db.refresh(after)
        assert after.status == 'cancelled'

    async def test_do_not_contact_lead_cannot_be_deleted(self, db):
        """Deleting the row dropped the opt-out: re-importing the CSV re-added the lead."""
        a = await _user(db)
        lead = await _lead(db, a)
        await leads_router.do_not_contact(lead.id, user=a, db=db)
        with pytest.raises(HTTPException) as exc:
            await leads_router.delete_lead(lead.id, user=a, db=db)
        assert exc.value.status_code == 409
        assert (await leads_router.get_lead(lead.id, user=a, db=db)).status == 'do_not_contact'


class TestVerifyRobustness:
    async def test_a_failing_check_leaves_that_lead_new_and_the_batch_continues(self, db):
        a = await _user(db)
        ok = await _lead(db, a, email=f'{uuid4()}@ok.com')
        boom = await _lead(db, a, email=f'{uuid4()}@boom.com')

        async def flaky(email):
            if 'boom' in email:
                raise RuntimeError('dns exploded')
            return {'valid': True, 'reason': 'ok', 'provider': 'free'}

        with patch('routers.leads.lead_verification.verify_email', flaky):
            result = await leads_router.verify_leads(user=a, db=db)
        assert (result.checked, result.valid, result.invalid) == (1, 1, 0)
        assert (await leads_router.get_lead(ok.id, user=a, db=db)).status == 'ready'
        assert (await leads_router.get_lead(boom.id, user=a, db=db)).status == 'new'

    async def test_checks_run_concurrently_not_one_by_one(self, db):
        import asyncio
        a = await _user(db)
        for _ in range(6):
            await _lead(db, a)
        running = peak = 0

        async def slow(email):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.05)
            running -= 1
            return {'valid': True, 'reason': 'ok', 'provider': 'free'}

        with patch('routers.leads.lead_verification.verify_email', slow):
            await leads_router.verify_leads(user=a, db=db)
        assert 1 < peak <= leads_router._VERIFY_CONCURRENCY


class TestImportBulk:
    async def test_large_file_spans_chunks_and_counts_existing_as_duplicates(self, db):
        owner = await _user(db)
        await _lead(db, owner, email='already@acme.com')
        rows = ''.join(f'P{i},Co,p{i}@bulk.example\n' for i in range(1203))
        text = 'Name,Company,Email\nAlready,Co,already@acme.com\n' + rows
        result = await leads_router.import_leads(_upload(text), user=owner, db=db)

        assert len(result.imported) == 1203
        assert result.duplicates == 1
        assert result.total_rows == 1204
        assert len(await leads_router.list_leads(user=owner, db=db, limit=5000)) == 1204

    async def test_reimporting_the_same_file_imports_nothing_new(self, db):
        owner = await _user(db)
        text = 'Name,Email\n' + ''.join(f'Q{i},q{i}@again.example\n' for i in range(40))
        await leads_router.import_leads(_upload(text), user=owner, db=db)
        second = await leads_router.import_leads(_upload(text), user=owner, db=db)

        assert second.imported == []
        assert second.duplicates == 40


class TestDraftProviderErrors:
    async def test_dead_api_key_becomes_a_readable_502(self, db):
        import httpx
        from openai import AuthenticationError

        a = await _user(db)
        lead = await _lead(db, a)
        resp = httpx.Response(401, request=httpx.Request('POST', 'https://x.test'))
        boom = AsyncMock(side_effect=AuthenticationError('User not found.', response=resp, body=None))
        with patch('routers.leads.lead_drafting.generate_draft', boom):
            with pytest.raises(HTTPException) as err:
                await leads_router.draft_for_lead(lead.id, LeadDraftRequest(kind='initial'), user=a, db=db)
        assert err.value.status_code == 502
        assert 'OPENROUTER_API_KEY' in err.value.detail

    async def test_any_other_failure_is_a_502_not_a_bare_500(self, db):
        a = await _user(db)
        lead = await _lead(db, a)
        with patch('routers.leads.lead_drafting.generate_draft', AsyncMock(side_effect=RuntimeError('x'))):
            with pytest.raises(HTTPException) as err:
                await leads_router.draft_for_lead(lead.id, LeadDraftRequest(kind='initial'), user=a, db=db)
        assert err.value.status_code == 502


class TestOutreachStats:
    async def test_counts_only_sent_outreach_and_real_replies(self, db):
        """Rates must be honest: drafts don't count as contacted, and a lead
        converted by hand without replying is not a positive reply."""
        from database.repositories import lead_messages as msgs

        a, other = await _user(db), await _user(db)

        async def lead_with(status=None, *, sent=True, reply=False, followups=0, owner=a):
            lead = await _lead(db, owner)
            if sent:
                await msgs.create(db, user_id=owner.user_id, lead_id=lead.id, direction='outbound',
                                  kind='initial', body='hi', status='sent')
            for _ in range(followups):
                await msgs.create(db, user_id=owner.user_id, lead_id=lead.id, direction='outbound',
                                  kind='followup', body='bump', status='sent')
            if reply:
                await msgs.create(db, user_id=owner.user_id, lead_id=lead.id, direction='inbound',
                                  kind='reply', body='re', status='received')
            if status:
                await leads_repo.update_status(db, lead=lead, status=status)
            return lead

        await lead_with('sent', followups=2)                  # contacted, no reply yet
        await lead_with('converted', reply=True)              # positive reply
        await lead_with('awaiting_decision', reply=True)      # polite no
        await lead_with('do_not_contact', reply=True)         # opt-out
        await lead_with('replied', reply=True)                # unclear reply
        await lead_with('bounced')                            # bounced
        await lead_with('converted')                          # converted by hand, never replied
        await lead_with('pending_approval', sent=False)       # draft only: not contacted
        await lead_with('converted', reply=True, owner=other) # someone else's lead

        stats = await leads_router.outreach_stats(user=a, db=db)
        assert stats.model_dump() == {
            'contacted': 7, 'replied': 4, 'positive': 1, 'negative': 2,
            'opted_out': 1, 'bounced': 1, 'followups_sent': 2,
        }
