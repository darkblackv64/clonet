"""A cancelled or failed email must not push an already-contacted lead back
into the first-email queue (services.lead_pipeline)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import patch
from uuid import uuid4

import pytest

from services import lead_pipeline


def _msg(direction, status):
    return SimpleNamespace(direction=direction, status=status)


async def _status_for(messages):
    lead = SimpleNamespace(id=uuid4(), user_id=uuid4(), status='pending_approval')
    with patch('services.lead_pipeline.lead_messages_repo.list_for_lead',
               AsyncMock(return_value=messages)):
        return await lead_pipeline._status_after_unsent_draft(AsyncMock(), lead=lead)


class TestStatusAfterUnsentDraft:
    async def test_never_emailed_goes_back_to_ready(self):
        assert await _status_for([_msg('outbound', 'pending_approval')]) == 'ready'
        assert await _status_for([]) == 'ready'

    async def test_already_emailed_stays_sent_not_ready(self):
        msgs = [_msg('outbound', 'sent'), _msg('outbound', 'pending_approval')]
        assert await _status_for(msgs) == 'sent'

    async def test_lead_who_replied_stays_replied(self):
        msgs = [_msg('outbound', 'sent'), _msg('inbound', 'received'),
                _msg('outbound', 'pending_approval')]
        assert await _status_for(msgs) == 'replied'


    @pytest.mark.parametrize('status', ['do_not_contact', 'replied', 'closed', 'converted', 'invalid_email'])
    async def test_a_newer_status_is_never_overwritten(self, status):
        lead = SimpleNamespace(id=uuid4(), user_id=uuid4(), status=status)
        with patch('services.lead_pipeline.lead_messages_repo.list_for_lead',
                   AsyncMock(return_value=[])):
            assert await lead_pipeline._status_after_unsent_draft(AsyncMock(), lead=lead) == status


@pytest.mark.parametrize('hook', ['on_outreach_failed', 'on_outreach_cancelled'])
async def test_hooks_use_the_restored_status(hook):
    lead = SimpleNamespace(id=uuid4(), user_id=uuid4(), status='pending_approval')
    audit = SimpleNamespace(id=uuid4(), lead_id=lead.id, user_id=lead.user_id)
    update_status = AsyncMock()
    with patch('services.lead_pipeline.lead_messages_repo.get_by_crm_audit_id', AsyncMock(return_value=None)), \
         patch('services.lead_pipeline.leads_repo.get_for_user', AsyncMock(return_value=lead)), \
         patch('services.lead_pipeline.leads_repo.update_status', update_status), \
         patch('services.lead_pipeline.lead_messages_repo.list_for_lead',
               AsyncMock(return_value=[_msg('outbound', 'sent')])):
        await getattr(lead_pipeline, hook)(AsyncMock(), audit_row=audit)
    assert update_status.call_args.kwargs['status'] == 'sent'
