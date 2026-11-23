"""Tests for services.lead_followups — drafting follow-ups for silent leads."""

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import patch
from uuid import uuid4

from services import lead_followups
from services.lead_followups import is_followup_due
from services.lead_followups import propose_due_followups

NOW = datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)


def _lead(**kw):
    base = dict(
        id=uuid4(), user_id=uuid4(), status='sent',
        last_contacted_at=NOW - timedelta(days=4), gmail_thread_id='t1',
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _msg(direction='outbound', kind='initial', status='sent', created_at=None):
    return SimpleNamespace(
        direction=direction, kind=kind, status=status,
        created_at=created_at or NOW - timedelta(days=4),
    )


class TestIsFollowupDue:
    def test_silent_lead_past_the_wait_is_due(self):
        assert is_followup_due(_lead(), [_msg()], now=NOW)

    def test_too_soon_is_not_due(self):
        lead = _lead(last_contacted_at=NOW - timedelta(days=1))
        assert not is_followup_due(lead, [_msg()], now=NOW)

    def test_exactly_at_the_threshold_is_due(self):
        lead = _lead(last_contacted_at=NOW - timedelta(days=3))
        assert is_followup_due(lead, [_msg()], now=NOW)

    def test_naive_timestamp_is_treated_as_utc(self):
        lead = _lead(last_contacted_at=(NOW - timedelta(days=5)).replace(tzinfo=None))
        assert is_followup_due(lead, [_msg()], now=NOW)

    def test_only_sent_leads_are_eligible(self):
        for status in ('replied', 'do_not_contact', 'converted', 'closed', 'bounced',
                       'pending_approval', 'ready', 'new'):
            assert not is_followup_due(_lead(status=status), [_msg()], now=NOW), status

    def test_never_contacted_or_no_thread_is_not_due(self):
        assert not is_followup_due(_lead(last_contacted_at=None), [_msg()], now=NOW)
        assert not is_followup_due(_lead(gmail_thread_id=None), [_msg()], now=NOW)

    def test_any_inbound_reply_means_not_our_job(self):
        assert not is_followup_due(_lead(), [_msg(), _msg('inbound', 'reply', 'received')], now=NOW)

    def test_draft_already_waiting_for_approval_blocks_another(self):
        pending = _msg(kind='followup', status='pending_approval')
        assert not is_followup_due(_lead(), [_msg(), pending], now=NOW)

    def test_stops_after_the_follow_up_limit(self, monkeypatch):
        monkeypatch.setenv('MAX_FOLLOWUPS_PER_LEAD', '2')
        one = [_msg(), _msg(kind='followup')]
        two = one + [_msg(kind='followup')]
        assert is_followup_due(_lead(), one, now=NOW)
        assert not is_followup_due(_lead(), two, now=NOW)

    def test_rejected_followup_is_not_redrafted(self):
        rejected = _msg(kind='followup', status='cancelled', created_at=NOW - timedelta(hours=2))
        assert not is_followup_due(_lead(), [_msg(), rejected], now=NOW)

    def test_wait_days_are_configurable(self, monkeypatch):
        monkeypatch.setenv('FOLLOWUP_AFTER_DAYS', '7')
        assert not is_followup_due(_lead(), [_msg()], now=NOW)

    def test_garbage_env_values_fall_back_to_defaults(self, monkeypatch):
        monkeypatch.setenv('FOLLOWUP_AFTER_DAYS', 'soon')
        monkeypatch.setenv('MAX_FOLLOWUPS_PER_LEAD', '')
        assert lead_followups.followup_after_days() == lead_followups.DEFAULT_FOLLOWUP_AFTER_DAYS
        assert lead_followups.max_followups() == lead_followups.DEFAULT_MAX_FOLLOWUPS


class TestProposeDueFollowups:
    async def _run(self, leads, messages_by_lead, draft):
        async def list_for_lead(db, *, lead_id, user_id):
            return messages_by_lead.get(lead_id, [])

        with patch('services.lead_followups.leads_repo.list_all_by_status', AsyncMock(return_value=leads)), \
             patch('services.lead_followups.lead_messages_repo.list_for_lead', list_for_lead), \
             patch('services.lead_followups.lead_drafting.generate_draft', draft):
            return await propose_due_followups(AsyncMock(), now=NOW)

    async def test_drafts_only_for_due_leads_and_always_as_followup(self):
        due, fresh = _lead(), _lead(last_contacted_at=NOW - timedelta(hours=5))
        draft = AsyncMock()
        count = await self._run([due, fresh], {due.id: [_msg()], fresh.id: [_msg()]}, draft)
        assert count == 1
        draft.assert_awaited_once()
        assert draft.call_args.kwargs['kind'] == 'followup'
        assert draft.call_args.kwargs['lead'] is due
        assert draft.call_args.kwargs['user_id'] == due.user_id

    async def test_per_user_cap_limits_a_single_run(self, monkeypatch):
        monkeypatch.setenv('MAX_FOLLOWUP_DRAFTS_PER_USER_PER_RUN', '2')
        owner = uuid4()
        leads = [_lead(user_id=owner) for _ in range(5)]
        other = _lead()
        msgs = {l.id: [_msg()] for l in [*leads, other]}
        draft = AsyncMock()
        count = await self._run([*leads, other], msgs, draft)
        assert count == 3  # 2 for the busy owner + 1 for the other user

    async def test_one_failure_does_not_stop_the_rest(self):
        a, b = _lead(), _lead()
        msgs = {a.id: [_msg()], b.id: [_msg()]}
        draft = AsyncMock(side_effect=[RuntimeError('llm down'), None])
        assert await self._run([a, b], msgs, draft) == 1
        assert draft.await_count == 2
