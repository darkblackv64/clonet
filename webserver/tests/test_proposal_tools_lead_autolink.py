"""Tests for the lead auto-link fix in agents.proposal_tools.

Found via live testing while verifying the draft-email flow from a deal
chat: gmail_create_draft/gmail_send_email/calendar_create_event (the
agent tools used for ANY free-form chat request, "send Maria a
follow-up", "schedule a call with Maria Thursday") never set `lead_id`
on the proposal they create -- only services.lead_drafting's dedicated
backlog pipeline ever did, since it builds the proposal directly rather
than through these agent tools. That meant a lead discussed naturally in
chat rather than through the backlog UI's own buttons never got its
status updated, its reply thread tracked by reply-sync, or -- the more
serious case -- auto-converted to a Deal when a meeting booked via chat
actually executed (services.lead_pipeline's hooks only fire for
lead-linked proposals).
"""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from agents.context import AgentRequestContext
from agents.context import use_agent_context
from agents.proposal_tools import _find_lead_id_by_email
from agents.proposal_tools import calendar_create_event
from agents.proposal_tools import gmail_create_draft
from agents.proposal_tools import gmail_send_email


def _fake_scoped_session(lead=None):
    @asynccontextmanager
    async def _session():
        yield MagicMock()

    return lambda: _session(), lead


class TestFindLeadIdByEmail:
    async def test_matching_lead_returns_its_id(self):
        user_id = uuid4()
        lead = MagicMock(id=uuid4())
        with (
            patch("agents.proposal_tools.create_scoped_session", side_effect=lambda: _fake_scoped_session()[0]()),
            patch("agents.proposal_tools.leads_repo.get_by_email", AsyncMock(return_value=lead)),
        ):
            result = await _find_lead_id_by_email(user_id, "maria@acme.com")
        assert result == lead.id

    async def test_no_matching_lead_returns_none(self):
        user_id = uuid4()
        with (
            patch("agents.proposal_tools.create_scoped_session", side_effect=lambda: _fake_scoped_session()[0]()),
            patch("agents.proposal_tools.leads_repo.get_by_email", AsyncMock(return_value=None)),
        ):
            result = await _find_lead_id_by_email(user_id, "nobody@acme.com")
        assert result is None

    async def test_multiple_recipients_never_auto_links(self):
        """A multi-recipient send isn't unambiguously 'the' lead follow-up."""
        user_id = uuid4()
        lookup_mock = AsyncMock()
        with patch("agents.proposal_tools.leads_repo.get_by_email", lookup_mock):
            result = await _find_lead_id_by_email(user_id, "maria@acme.com, john@acme.com")
        assert result is None
        lookup_mock.assert_not_called()

    async def test_empty_email_returns_none(self):
        result = await _find_lead_id_by_email(uuid4(), "")
        assert result is None


class TestGmailSendEmailAutoLinksMatchingLead:
    def test_matching_lead_is_linked_on_the_proposal(self):
        user_id = uuid4()
        lead_id = uuid4()
        ctx = AgentRequestContext(user_id=user_id)
        fake_row = MagicMock(superseded_audit_id=None)
        with (
            use_agent_context(ctx),
            patch("agents.proposal_tools._find_lead_id_by_email", AsyncMock(return_value=lead_id)),
            patch("agents.proposal_tools.crm_proposals.record_proposal", AsyncMock(return_value=fake_row)) as record_mock,
            patch("agents.proposal_tools.crm_proposals.build_summary", return_value="Send Gmail to maria@acme.com"),
        ):
            gmail_send_email.func(to="maria@acme.com", subject="Hi", body="Following up")
        _, kwargs = record_mock.call_args
        assert kwargs["lead_id"] == lead_id

    def test_no_matching_lead_proposal_has_no_lead_id(self):
        user_id = uuid4()
        ctx = AgentRequestContext(user_id=user_id)
        fake_row = MagicMock(superseded_audit_id=None)
        with (
            use_agent_context(ctx),
            patch("agents.proposal_tools._find_lead_id_by_email", AsyncMock(return_value=None)),
            patch("agents.proposal_tools.crm_proposals.record_proposal", AsyncMock(return_value=fake_row)) as record_mock,
            patch("agents.proposal_tools.crm_proposals.build_summary", return_value="Send Gmail to x@acme.com"),
        ):
            gmail_send_email.func(to="x@acme.com", subject="Hi", body="Hello")
        _, kwargs = record_mock.call_args
        assert kwargs["lead_id"] is None


class TestGmailCreateDraftAutoLinksMatchingLead:
    def test_matching_lead_is_linked_on_the_proposal(self):
        user_id = uuid4()
        lead_id = uuid4()
        ctx = AgentRequestContext(user_id=user_id)
        fake_row = MagicMock(superseded_audit_id=None)
        with (
            use_agent_context(ctx),
            patch("agents.proposal_tools._find_lead_id_by_email", AsyncMock(return_value=lead_id)),
            patch("agents.proposal_tools.crm_proposals.record_proposal", AsyncMock(return_value=fake_row)) as record_mock,
            patch("agents.proposal_tools.crm_proposals.build_summary", return_value="Create Gmail draft"),
        ):
            gmail_create_draft.func(to="maria@acme.com", subject="Hi", body="Draft")
        _, kwargs = record_mock.call_args
        assert kwargs["lead_id"] == lead_id


class TestCalendarCreateEventAutoLinksMatchingLead:
    def test_matching_attendee_lead_is_linked_and_can_convert_the_lead_to_a_deal(self):
        """The case that matters most: services.lead_pipeline.on_meeting_scheduled
        only fires for a lead-linked calendar proposal -- without lead_id,
        a meeting booked via chat would never convert the lead to a Deal."""
        user_id = uuid4()
        lead_id = uuid4()
        ctx = AgentRequestContext(user_id=user_id)
        fake_row = MagicMock(superseded_audit_id=None)
        with (
            use_agent_context(ctx),
            patch("agents.proposal_tools._find_lead_id_by_email", AsyncMock(return_value=lead_id)),
            patch("agents.proposal_tools.crm_proposals.record_proposal", AsyncMock(return_value=fake_row)) as record_mock,
            patch("agents.proposal_tools.crm_proposals.build_summary", return_value="Create calendar event"),
        ):
            calendar_create_event.func(
                title="Call with Maria", start_time="2026-10-20T14:00:00",
                end_time="2026-10-20T14:30:00", attendees="maria@acme.com",
            )
        _, kwargs = record_mock.call_args
        assert kwargs["lead_id"] == lead_id

    def test_no_attendees_skips_the_lookup_entirely(self):
        user_id = uuid4()
        ctx = AgentRequestContext(user_id=user_id)
        fake_row = MagicMock(superseded_audit_id=None)
        with (
            use_agent_context(ctx),
            patch("agents.proposal_tools._find_lead_id_by_email", AsyncMock()) as lookup_mock,
            patch("agents.proposal_tools.crm_proposals.record_proposal", AsyncMock(return_value=fake_row)),
            patch("agents.proposal_tools.crm_proposals.build_summary", return_value="Create calendar event"),
        ):
            calendar_create_event.func(
                title="Internal sync", start_time="2026-10-20T14:00:00", end_time="2026-10-20T14:30:00",
            )
        lookup_mock.assert_not_called()
