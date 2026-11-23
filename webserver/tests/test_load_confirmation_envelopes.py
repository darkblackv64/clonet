"""Tests for routers.chat._load_confirmation_envelopes.

Found via live testing of the lead auto-link feature
(agents.proposal_tools._find_lead_id_by_email): this function -- the one
that builds the confirmation cards shown directly in a live chat turn --
never included `lead_id` when constructing the CrmConfirmationEnvelope,
even though the audit row itself had the correct value. Invisible until
now because no chat-initiated proposal ever HAD a real lead_id before
the auto-link fix (only the dedicated backlog pipeline set it, via a
completely different code path -- routers/crm_confirmations.py's own,
separately-correct envelope builder). The moment a chat-proposed email
could carry a real lead_id, this silently dropped it back to None on
its way to the user.
"""

from datetime import datetime
from datetime import timezone
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from routers.chat import _load_confirmation_envelopes


def _make_audit_row(**overrides):
    now = datetime.now(timezone.utc)
    defaults = dict(
        id=uuid4(), user_id=uuid4(), session_id=uuid4(), deal_id=None, lead_id=None,
        provider="gmail", action="send_email", status="pending",
        payload={"to": "maria@acme.com", "subject": "Hi", "body": "Hello"},
        result=None, created_at=now, updated_at=now,
    )
    defaults.update(overrides)
    return MagicMock(**defaults)


class TestLoadConfirmationEnvelopes:
    async def test_includes_lead_id_when_the_audit_row_has_one(self):
        lead_id = uuid4()
        row = _make_audit_row(lead_id=lead_id)
        with patch("routers.chat.crm_audit_repo.get_for_user", AsyncMock(return_value=row)):
            envelopes = await _load_confirmation_envelopes(
                AsyncMock(), audit_ids=[row.id], user_id=row.user_id,
            )
        assert len(envelopes) == 1
        assert envelopes[0].lead_id == lead_id

    async def test_lead_id_stays_none_when_the_audit_row_has_none(self):
        row = _make_audit_row(lead_id=None)
        with patch("routers.chat.crm_audit_repo.get_for_user", AsyncMock(return_value=row)):
            envelopes = await _load_confirmation_envelopes(
                AsyncMock(), audit_ids=[row.id], user_id=row.user_id,
            )
        assert envelopes[0].lead_id is None

    async def test_skips_an_audit_id_that_does_not_resolve(self):
        with patch("routers.chat.crm_audit_repo.get_for_user", AsyncMock(return_value=None)):
            envelopes = await _load_confirmation_envelopes(
                AsyncMock(), audit_ids=[uuid4()], user_id=uuid4(),
            )
        assert envelopes == []

    async def test_deal_id_is_still_included_alongside_lead_id(self):
        """Regression guard -- deal_id already worked; make sure adding
        lead_id didn't knock anything else out."""
        deal_id, lead_id = uuid4(), uuid4()
        row = _make_audit_row(deal_id=deal_id, lead_id=lead_id)
        with patch("routers.chat.crm_audit_repo.get_for_user", AsyncMock(return_value=row)):
            envelopes = await _load_confirmation_envelopes(
                AsyncMock(), audit_ids=[row.id], user_id=row.user_id,
            )
        assert envelopes[0].deal_id == deal_id
        assert envelopes[0].lead_id == lead_id
