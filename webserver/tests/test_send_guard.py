"""Tests for services.send_guard — the last checks before an approved
outreach email goes out (daily cap, opted-out leads)."""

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
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from database.models import CrmAuditLog
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import leads as leads_repo
from services import send_guard
from services.crm_proposals import execute_proposal
from tests.test_crm_proposals import _fake_session_factory


def _send_row(**overrides):
    defaults = dict(
        id=uuid4(), user_id=uuid4(), lead_id=uuid4(), provider='gmail',
        action='send_email', payload={'to': 'a@b.com', 'subject': 's', 'body': 'b'},
        status='confirmed',
    )
    defaults.update(overrides)
    return MagicMock(**defaults)


@pytest.fixture(autouse=True)
def _no_followup_draft():
    with patch('services.send_guard.lead_messages_repo.get_by_crm_audit_id', AsyncMock(return_value=None)):
        yield


class TestCheckOutreachSend:
    async def test_non_outreach_rows_are_never_blocked(self):
        for row in (
            _send_row(lead_id=None),               # chat email, not outreach
            _send_row(provider='slack'),
            _send_row(action='create_draft'),
        ):
            assert await send_guard.check_outreach_send(MagicMock(), row=row) is None

    async def test_opted_out_lead_is_blocked(self):
        for status in ('do_not_contact', 'invalid_email', 'awaiting_decision'):
            with patch('services.send_guard.leads_repo.get_for_user',
                       AsyncMock(return_value=SimpleNamespace(status=status))):
                reason = await send_guard.check_outreach_send(MagicMock(), row=_send_row())
            assert reason is not None and status.replace('_', ' ') in reason

    async def test_under_cap_is_allowed(self, monkeypatch):
        monkeypatch.setenv('OUTREACH_DAILY_SEND_CAP', '5')
        with patch('services.send_guard.leads_repo.get_for_user',
                   AsyncMock(return_value=SimpleNamespace(status='ready'))), \
             patch('services.send_guard.crm_audit_repo.count_executed_outreach_since',
                   AsyncMock(return_value=4)):
            assert await send_guard.check_outreach_send(MagicMock(), row=_send_row()) is None

    async def test_at_cap_is_blocked_with_a_clear_reason(self, monkeypatch):
        monkeypatch.setenv('OUTREACH_DAILY_SEND_CAP', '5')
        with patch('services.send_guard.leads_repo.get_for_user',
                   AsyncMock(return_value=SimpleNamespace(status='ready'))), \
             patch('services.send_guard.crm_audit_repo.count_executed_outreach_since',
                   AsyncMock(return_value=5)):
            reason = await send_guard.check_outreach_send(MagicMock(), row=_send_row())
        assert 'cap reached (5/5' in reason

    async def test_cap_of_zero_disables_the_cap(self, monkeypatch):
        monkeypatch.setenv('OUTREACH_DAILY_SEND_CAP', '0')
        count = AsyncMock(return_value=999)
        with patch('services.send_guard.leads_repo.get_for_user',
                   AsyncMock(return_value=SimpleNamespace(status='ready'))), \
             patch('services.send_guard.crm_audit_repo.count_executed_outreach_since', count):
            assert await send_guard.check_outreach_send(MagicMock(), row=_send_row()) is None
        count.assert_not_called()

    def test_garbage_cap_value_falls_back_to_default(self, monkeypatch):
        monkeypatch.setenv('OUTREACH_DAILY_SEND_CAP', 'lots')
        assert send_guard.daily_cap() == send_guard.DEFAULT_DAILY_CAP


class TestFollowUpAfterReply:
    def _draft(self, kind, hours_ago=2):
        return SimpleNamespace(kind=kind, created_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago))

    async def _check(self, draft, thread):
        with patch('services.send_guard.leads_repo.get_for_user',
                   AsyncMock(return_value=SimpleNamespace(status='replied'))), \
             patch('services.send_guard.lead_messages_repo.get_by_crm_audit_id', AsyncMock(return_value=draft)), \
             patch('services.send_guard.lead_messages_repo.list_for_lead', AsyncMock(return_value=thread)), \
             patch('services.send_guard.crm_audit_repo.count_executed_outreach_since', AsyncMock(return_value=0)):
            return await send_guard.check_outreach_send(MagicMock(), row=_send_row())

    def _inbound(self, hours_ago):
        return SimpleNamespace(direction='inbound',
                               created_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago))

    async def test_reply_after_the_draft_blocks_a_followup(self):
        assert 'replied' in await self._check(self._draft('followup'), [self._inbound(1)])

    async def test_reply_from_before_the_draft_does_not_block(self):
        assert await self._check(self._draft('followup'), [self._inbound(5)]) is None

    async def test_the_rule_only_applies_to_followups(self):
        assert await self._check(self._draft('reply'), [self._inbound(1)]) is None
        assert await self._check(self._draft('initial'), [self._inbound(1)]) is None


class TestBlockedSendNeverReachesGmail:

    @pytest.fixture(autouse=True)
    def _no_pending_row_for_precheck(self):
        # execute_proposal reads the row once before claiming it (to refuse
        # unfinished draft text); these tests only exercise the claim onward.
        with patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=None)):
            yield
    async def test_guard_block_fails_the_proposal_without_calling_the_executor(self):
        row = _send_row()
        failed = _send_row(id=row.id, user_id=row.user_id, status='failed')
        execute = MagicMock()
        mark_failed = AsyncMock(return_value=failed)
        on_failed = AsyncMock()
        with (
            patch('services.crm_proposals.get_session_factory', return_value=_fake_session_factory()),
            patch('services.crm_proposals.crm_audit_repo.claim_pending', AsyncMock(return_value=row)),
            patch('services.crm_proposals.send_guard.check_outreach_send',
                  AsyncMock(return_value='Not sent: daily outreach cap reached (30/30 in the last 24h).')),
            patch('services.crm_proposals.crm_audit_repo.mark_failed', mark_failed),
            patch('services.crm_proposals._on_proposal_failed_or_cancelled', on_failed),
            patch('services.crm_proposals.crm_executors.execute', execute),
        ):
            result = await execute_proposal(audit_id=row.id, user_id=row.user_id)

        execute.assert_not_called()
        assert mark_failed.call_args.kwargs['error'].startswith('Not sent')
        on_failed.assert_awaited_once()
        assert result.status == 'failed'


TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')


@pytest_asyncio.fixture
async def db():
    if not TEST_DATABASE_URL:
        pytest.skip('TEST_DATABASE_URL not set (needs a real Postgres)')
    engine = create_async_engine(TEST_DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session
    await engine.dispose()


class TestCountExecutedOutreachSince:
    """Real Postgres: only executed, lead-linked gmail sends inside the window count."""

    async def test_counts_only_matching_rows_in_the_window(self, db):
        user_id = uuid4()
        await db.execute(text('INSERT INTO auth.users (id, email) VALUES (:i, :e)'),
                         {'i': user_id, 'e': f'{user_id}@test.invalid'})
        now = datetime.now(timezone.utc)
        other_user = uuid4()
        await db.execute(text('INSERT INTO auth.users (id, email) VALUES (:i, :e)'),
                         {'i': other_user, 'e': f'{other_user}@test.invalid'})

        async def lead_id_for(owner):
            lead = await leads_repo.create(
                db, user_id=owner, name='L', email=f'{uuid4()}@x.com'
            )
            return lead.id

        async def row(**kw):
            base = dict(user_id=user_id, provider='gmail', action='send_email',
                        status='executed', updated_at=now, payload={})
            base.setdefault('lead_id', await lead_id_for(kw.get('user_id', user_id)))
            base.update(kw)
            return CrmAuditLog(**base)

        db.add_all([
            await row(),                                           # counts
            await row(),                                           # counts
            await row(lead_id=None),                               # chat email: no
            await row(status='failed'),                            # not sent: no
            await row(provider='slack', action='send_message'),    # other provider: no
            await row(updated_at=now - timedelta(hours=30)),       # outside window: no
            await row(user_id=other_user),                         # someone else: no
        ])
        await db.commit()

        count = await crm_audit_repo.count_executed_outreach_since(
            db, user_id=user_id, since=now - timedelta(hours=24)
        )
        assert count == 2
