"""Tests for services.crm_proposals — human-readable confirmation summaries,
and the execute_proposal confirm/execute pipeline.
"""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import ANY
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

import pytest

from agents.context import get_agent_context
from services.crm_proposals import ProposalNotEditableError
from services.crm_proposals import ProposalNotFoundError
from services.crm_proposals import ProposalStateError
from services.crm_proposals import _looks_like_same_target
from services.crm_proposals import build_summary
from services.crm_proposals import cancel_proposal
from services.crm_proposals import edit_proposal
from services.crm_proposals import execute_proposal


def _fake_session_factory():
    """A `get_session_factory` replacement whose `async with factory() as db`
    works, without touching a real database."""
    @asynccontextmanager
    async def _session():
        yield MagicMock()

    return lambda: _session()


def _make_pending_row(**overrides):
    defaults = dict(
        id=uuid4(), user_id=uuid4(), provider="hubspot", action="create_contact",
        payload={"email": "lead@acme.com"}, status="pending",
    )
    defaults.update(overrides)
    row = MagicMock(**defaults)
    return row


class TestBuildSummaryHubspot:
    def test_create_contact(self):
        summary = build_summary(
            "hubspot", "create_contact",
            {"first_name": "Juan", "last_name": "Perez", "email": "juan@acme.com"},
        )
        assert summary == "Create HubSpot contact: Juan Perez <juan@acme.com>"

    def test_create_contact_missing_fields_use_placeholders(self):
        summary = build_summary("hubspot", "create_contact", {})
        assert summary == "Create HubSpot contact: ? <?>"

    def test_update_contact_lists_changed_fields(self):
        summary = build_summary(
            "hubspot", "update_contact",
            {"contact_id": "123", "email": "new@acme.com", "user_id": "ignored"},
        )
        assert "Update HubSpot contact 123" in summary
        assert "email=new@acme.com" in summary
        assert "user_id" not in summary

    def test_unknown_action_falls_back_to_generic_label(self):
        assert build_summary("hubspot", "delete_contact", {}) == "HubSpot delete_contact"


class TestBuildSummarySalesforce:
    def test_create_lead(self):
        summary = build_summary(
            "salesforce", "create_lead",
            {"first_name": "Ana", "last_name": "Gomez", "email": "ana@acme.com", "company": "Acme"},
        )
        assert summary == "Create Salesforce lead: Ana Gomez <ana@acme.com> at Acme"


class TestBuildSummaryCalendar:
    def test_create_event(self):
        summary = build_summary(
            "calendar", "create_event",
            {"title": "Intro call", "start_time": "2026-01-01T10:00:00"},
        )
        assert summary == 'Create calendar event: "Intro call" on 2026-01-01T10:00:00'


class TestBuildSummaryGmail:
    def test_send_email(self):
        summary = build_summary(
            "gmail", "send_email",
            {"to": "lead@acme.com", "subject": "Hello"},
        )
        assert summary == 'Send Gmail to lead@acme.com: "Hello"'

    def test_send_email_no_subject_uses_placeholder(self):
        summary = build_summary("gmail", "send_email", {"to": "lead@acme.com"})
        assert summary == 'Send Gmail to lead@acme.com: "(no subject)"'


class TestBuildSummaryUnknownProvider:
    def test_unrecognized_provider_falls_back_to_generic_label(self):
        assert build_summary("unknown_provider", "do_thing", {}) == "unknown_provider do_thing"


class TestExecuteProposalConfirmPipeline:
    """Regression tests for two bugs found via live QA: confirming a pending
    proposal never actually resolved the real user, and even once it did,
    the sync executor's internal `loop.run_until_complete()` blew up because
    confirming runs inside an already-running request-handler event loop.
    Both meant no confirmed write had ever actually succeeded before the fix
    in services/crm_proposals.py's `execute_proposal`.
    """

    @pytest.fixture(autouse=True)
    def _no_pending_row_for_precheck(self):
        # execute_proposal reads the row once before claiming it (to refuse
        # unfinished draft text); these tests only exercise the claim onward.
        with patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=None)):
            yield

    async def test_execute_runs_under_the_real_proposal_owners_context(self):
        """Bug A: the executor used to run with no AgentRequestContext set at
        all, so credential lookups fell back to the literal user 'default'
        instead of the proposal's actual owner."""
        row = _make_pending_row()
        executed_row = _make_pending_row(
            id=row.id, user_id=row.user_id, status="executed", lead_id=None,
        )
        seen_user_ids = []

        def fake_execute(provider, action, payload):
            ctx = get_agent_context()
            seen_user_ids.append(ctx.user_id if ctx else None)
            return {"id": "123"}

        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.claim_pending", AsyncMock(return_value=row)),
            patch("services.crm_proposals.crm_audit_repo.mark_executed", AsyncMock(return_value=executed_row)),
            patch("services.crm_proposals.crm_executors.execute", side_effect=fake_execute),
        ):
            result = await execute_proposal(audit_id=row.id, user_id=row.user_id)

        assert seen_user_ids == [row.user_id]
        assert result.status == "executed"

    async def test_execute_runs_off_thread_so_a_nested_event_loop_does_not_conflict(self):
        """Bug B: the underlying write tools are sync functions that
        internally do `loop.run_until_complete(...)` (the `_run_async`
        pattern) to call async service code. That blows up with "This event
        loop is already running" when called directly from this already
        -running async request handler. `execute_proposal` must run the
        executor in a real separate thread (`asyncio.to_thread`), not just
        await it, so that pattern keeps working."""
        row = _make_pending_row()
        executed_row = _make_pending_row(
            id=row.id, user_id=row.user_id, status="executed", lead_id=None,
        )

        def fake_execute_like_a_real_write_tool(provider, action, payload):
            # Mirrors `_run_async`: fails immediately if a loop is already
            # running on the calling thread.
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(asyncio.sleep(0, result={"id": "123"}))
            finally:
                loop.close()

        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.claim_pending", AsyncMock(return_value=row)),
            patch("services.crm_proposals.crm_audit_repo.mark_executed", AsyncMock(return_value=executed_row)),
            patch(
                "services.crm_proposals.crm_executors.execute",
                side_effect=fake_execute_like_a_real_write_tool,
            ),
        ):
            # This call itself runs inside pytest-asyncio's running loop --
            # the exact condition that used to raise "event loop is already
            # running" before the asyncio.to_thread fix.
            result = await execute_proposal(audit_id=row.id, user_id=row.user_id)

        assert result.status == "executed"

    async def test_failed_execution_marks_proposal_failed_not_raised(self):
        from services import crm_executors

        row = _make_pending_row()
        failed_row = _make_pending_row(
            id=row.id, user_id=row.user_id, status="failed", lead_id=None,
        )

        def fake_execute(provider, action, payload):
            raise crm_executors.CrmExecutionError("HubSpot API error: invalid email")

        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.claim_pending", AsyncMock(return_value=row)),
            patch("services.crm_proposals.crm_audit_repo.mark_failed", AsyncMock(return_value=failed_row)),
            patch("services.crm_proposals.crm_executors.execute", side_effect=fake_execute),
        ):
            result = await execute_proposal(audit_id=row.id, user_id=row.user_id)

        assert result.status == "failed"


class TestExecuteProposalRaceSafety:
    """Regression tests for a double-execute race found via live testing
    against a real database: `execute_proposal` used to do a plain SELECT
    then check `row.status == 'pending'` in Python, with the real external
    write happening after that check. Two near-simultaneous confirms (a
    double-click, a client retry, two tabs) could both pass the check
    before either wrote, so both ran the real write -- confirmed with 5
    concurrent attempts against the real crm_audit_log table, 2 of which
    both believed they'd won. The fix is `crm_audit_repo.claim_pending`,
    an atomic `UPDATE ... WHERE status = 'pending'` that only one caller
    can ever win. These tests cover `execute_proposal`'s contract when the
    claim is lost, not the atomicity itself (that's a DB guarantee, not
    application logic)."""

    @pytest.fixture(autouse=True)
    def _no_pending_row_for_precheck(self):
        # execute_proposal reads the row once before claiming it (to refuse
        # unfinished draft text); these tests only exercise the claim onward.
        with patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=None)):
            yield

    async def test_losing_the_claim_to_a_concurrent_confirm_raises_without_executing(self):
        row = _make_pending_row(status="executed")  # what the winner left behind
        executor = MagicMock()
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.claim_pending", AsyncMock(return_value=None)),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
            patch("services.crm_proposals.crm_executors.execute", executor),
        ):
            with pytest.raises(ProposalStateError):
                await execute_proposal(audit_id=row.id, user_id=row.user_id)
        executor.assert_not_called()

    async def test_claim_miss_on_a_nonexistent_proposal_raises_not_found(self):
        audit_id, user_id = uuid4(), uuid4()
        executor = MagicMock()
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.claim_pending", AsyncMock(return_value=None)),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=None)),
            patch("services.crm_proposals.crm_executors.execute", executor),
        ):
            with pytest.raises(ProposalNotFoundError):
                await execute_proposal(audit_id=audit_id, user_id=user_id)
        executor.assert_not_called()

    async def test_winning_the_claim_proceeds_to_execute_as_before(self):
        row = _make_pending_row()
        executed_row = _make_pending_row(id=row.id, user_id=row.user_id, status="executed", lead_id=None)
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.claim_pending", AsyncMock(return_value=row)),
            patch("services.crm_proposals.crm_audit_repo.mark_executed", AsyncMock(return_value=executed_row)),
            patch("services.crm_proposals.crm_executors.execute", return_value={"id": "123"}),
        ):
            result = await execute_proposal(audit_id=row.id, user_id=row.user_id)
        assert result.status == "executed"


class TestCancelProposalRaceSafety:
    """Same race, the other direction: a 'Cancel' click landing just after
    a concurrent 'Confirm' already claimed the row must not report success
    -- the write it's trying to stop may already be in flight."""

    async def test_losing_the_claim_to_a_concurrent_confirm_raises(self):
        row = _make_pending_row(status="confirmed")
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.cancel_if_pending", AsyncMock(return_value=None)),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
        ):
            with pytest.raises(ProposalStateError):
                await cancel_proposal(audit_id=row.id, user_id=row.user_id)

    async def test_winning_the_claim_cancels_as_before(self):
        row = _make_pending_row()
        cancelled_row = _make_pending_row(id=row.id, user_id=row.user_id, status="cancelled", lead_id=None)
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.cancel_if_pending", AsyncMock(return_value=cancelled_row)),
        ):
            result = await cancel_proposal(audit_id=row.id, user_id=row.user_id)
        assert result.status == "cancelled"


class TestLooksLikeSameTarget:
    """Regression tests for the duplicate-pending-proposal bug: correcting
    an unconfirmed draft ("make that status Contacted instead") used to
    leave both the stale and corrected drafts pending side by side. Found
    via live QA against a real Salesforce org."""

    def test_correction_with_shared_identity_fields_is_the_same_target(self):
        old = {"status": "New", "company": "Tidewater Logistics", "last_name": "Harmon", "first_name": "Elise"}
        new = {"status": "Contacted", "company": "Tidewater Logistics", "last_name": "Harmon", "first_name": "Elise"}
        assert _looks_like_same_target(old, new) is True

    def test_different_person_at_same_account_is_not_the_same_target(self):
        old = {"last_name": "Delgado", "first_name": "Marcus", "account_id": "001Tidewater"}
        new = {"last_name": "Doe", "first_name": "Jane", "account_id": "001Tidewater"}
        assert _looks_like_same_target(old, new) is False

    def test_update_action_matches_on_target_id_field(self):
        old = {"opportunity_id": "006abc", "stage_name": "Qualify"}
        new = {"opportunity_id": "006abc", "stage_name": "Closed Won"}
        assert _looks_like_same_target(old, new) is True

    def test_update_action_on_a_different_id_is_not_the_same_target(self):
        old = {"opportunity_id": "006abc", "stage_name": "Qualify"}
        new = {"opportunity_id": "006xyz", "stage_name": "Qualify"}
        assert _looks_like_same_target(old, new) is False

    def test_no_shared_identity_fields_is_not_a_match(self):
        old = {"amount": 50000, "stage_name": "Propose"}
        new = {"amount": 60000, "stage_name": "Propose"}
        assert _looks_like_same_target(old, new) is False

    def test_empty_values_do_not_count_as_a_match(self):
        old = {"email": "", "last_name": "Harmon"}
        new = {"email": "", "last_name": "Harmon"}
        # Both emails are empty -- shouldn't count as a matching identity
        # field, but last_name does, so this should still match.
        assert _looks_like_same_target(old, new) is True
        old2 = {"email": "", "amount": 50000}
        new2 = {"email": "", "amount": 60000}
        assert _looks_like_same_target(old2, new2) is False


class TestEditProposal:
    """Only Confirm/Cancel existed before this -- changing anything about
    a drafted email meant cancelling the whole proposal and having the
    agent redraft from scratch. These cover the new PATCH path."""

    async def test_edits_an_allowed_field_on_a_pending_gmail_draft(self):
        row = _make_pending_row(
            provider="gmail", action="send_email", lead_id=None,
            payload={"to": "lead@acme.com", "subject": "Old subject", "body": "Old body"},
        )
        updated_row = _make_pending_row(
            id=row.id, user_id=row.user_id, provider="gmail", action="send_email",
            lead_id=None, payload={"to": "lead@acme.com", "subject": "New subject", "body": "Old body"},
        )
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
            patch(
                "services.crm_proposals.crm_audit_repo.update_payload_if_pending",
                AsyncMock(return_value=updated_row),
            ) as update_mock,
        ):
            result = await edit_proposal(
                audit_id=row.id, user_id=row.user_id, field_updates={"subject": "New subject"},
            )
        assert result.payload["subject"] == "New subject"
        update_mock.assert_awaited_once_with(
            ANY, audit_id=row.id, user_id=row.user_id, field_updates={"subject": "New subject"},
        )

    async def test_syncs_the_linked_lead_message_when_lead_linked(self):
        lead_id = uuid4()
        row = _make_pending_row(provider="gmail", action="send_email", lead_id=lead_id)
        updated_row = _make_pending_row(
            id=row.id, user_id=row.user_id, provider="gmail", action="send_email", lead_id=lead_id,
        )
        fake_message = MagicMock()
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
            patch(
                "services.crm_proposals.crm_audit_repo.update_payload_if_pending",
                AsyncMock(return_value=updated_row),
            ),
            patch(
                "services.crm_proposals.lead_messages_repo.get_by_crm_audit_id",
                AsyncMock(return_value=fake_message),
            ),
            patch(
                "services.crm_proposals.lead_messages_repo.update_content", AsyncMock(),
            ) as sync_mock,
        ):
            await edit_proposal(
                audit_id=row.id, user_id=row.user_id,
                field_updates={"subject": "New subject", "body": "New body"},
            )
        sync_mock.assert_awaited_once_with(
            ANY, message=fake_message, subject="New subject", body="New body",
        )

    async def test_disallowed_field_is_rejected(self):
        row = _make_pending_row(
            provider="gmail", action="send_email", lead_id=None,
            payload={"to": "lead@acme.com", "subject": "x", "body": "y"},
        )
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
        ):
            with pytest.raises(ProposalNotEditableError):
                await edit_proposal(
                    audit_id=row.id, user_id=row.user_id, field_updates={"to": "someone-else@acme.com"},
                )

    async def test_unsupported_provider_action_is_rejected(self):
        row = _make_pending_row(provider="hubspot", action="create_contact", lead_id=None)
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
        ):
            with pytest.raises(ProposalNotEditableError):
                await edit_proposal(
                    audit_id=row.id, user_id=row.user_id, field_updates={"email": "x@acme.com"},
                )

    async def test_already_resolved_proposal_raises_state_error(self):
        row = _make_pending_row(provider="gmail", action="send_email", status="executed", lead_id=None)
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
        ):
            with pytest.raises(ProposalStateError):
                await edit_proposal(
                    audit_id=row.id, user_id=row.user_id, field_updates={"subject": "New subject"},
                )

    async def test_nonexistent_proposal_raises_not_found(self):
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=None)),
        ):
            with pytest.raises(ProposalNotFoundError):
                await edit_proposal(
                    audit_id=uuid4(), user_id=uuid4(), field_updates={"subject": "x"},
                )

    async def test_losing_a_race_to_a_concurrent_confirm_raises_state_error(self):
        """The status check passed, but update_payload_if_pending's own
        atomic WHERE status='pending' guard lost to a confirm/cancel that
        landed in between -- must not report success."""
        row = _make_pending_row(provider="gmail", action="send_email", lead_id=None)
        with (
            patch("services.crm_proposals.get_session_factory", return_value=_fake_session_factory()),
            patch("services.crm_proposals.crm_audit_repo.get_for_user", AsyncMock(return_value=row)),
            patch(
                "services.crm_proposals.crm_audit_repo.update_payload_if_pending",
                AsyncMock(return_value=None),
            ),
        ):
            with pytest.raises(ProposalStateError):
                await edit_proposal(
                    audit_id=row.id, user_id=row.user_id, field_updates={"subject": "New subject"},
                )
