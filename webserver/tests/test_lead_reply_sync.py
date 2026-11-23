"""Tests for services.lead_reply_sync -- the pipeline's "monitor" stage.

Found via live testing: `sync_lead_replies` calls `gmail_get_thread.func(
thread_id=...)` directly (not through an agent tool invocation), so there
is no AgentRequestContext for its credential lookup to fall back on --
the literal default `user_id='default'` was always used instead, which
matches no real user's stored credentials. Confirmed live: the same call
returns "Gmail not connected" even when
`google_auth_manager.is_authenticated('gmail', <real user id>)` is True.
That failure then gets swallowed as "not valid JSON" by `sync_lead_replies`
own error handling, so neither the 15-minute background job
(`main.py`'s `_run_reply_sync_job`) nor the manual "Check for replies"
button ever actually detected a reply, for any real user, despite both
already receiving the correct `user_id` and simply failing to forward it
one level deeper.
"""

import json
from unittest.mock import AsyncMock
from unittest.mock import patch
from uuid import uuid4

from database.models import Lead
from services.lead_reply_sync import sync_lead_replies


def _make_lead(**overrides) -> Lead:
    defaults = dict(
        id=uuid4(), user_id=uuid4(), name="Maria Lopez", email="maria@acme.com",
        status="sent", gmail_thread_id="thread-123",
    )
    defaults.update(overrides)
    return Lead(**defaults)


class TestSyncLeadRepliesForwardsTheRealUserId:
    async def test_gmail_get_thread_receives_the_real_user_id_not_the_default(self):
        lead = _make_lead()

        with (
            patch("services.lead_reply_sync.gmail_get_thread.func", return_value=json.dumps({"messages": []})) as gmail_call,
            patch("services.lead_reply_sync.lead_messages_repo.list_for_lead", AsyncMock(return_value=[])),
            patch("services.lead_reply_sync.leads_repo.touch_reply_checked", AsyncMock(return_value=lead)),
        ):
            await sync_lead_replies(AsyncMock(), lead=lead, user_id=lead.user_id)

        gmail_call.assert_called_once_with(thread_id="thread-123", user_id=str(lead.user_id))

    async def test_a_new_inbound_message_from_the_lead_is_ingested_and_marks_replied(self):
        lead = _make_lead()
        thread_json = json.dumps({
            "messages": [
                {"id": "gm-1", "from": "Maria Lopez <maria@acme.com>", "subject": "Re: intro", "body": "Sounds good!"},
            ]
        })
        new_message = AsyncMock()

        with (
            patch("services.lead_reply_sync.gmail_get_thread.func", return_value=thread_json),
            patch("services.lead_reply_sync.lead_messages_repo.list_for_lead", AsyncMock(return_value=[])),
            patch("services.lead_reply_sync.lead_messages_repo.create", AsyncMock(return_value=new_message)) as create_message,
            patch("services.lead_reply_sync.leads_repo.update_status", AsyncMock(return_value=lead)),
            patch("services.lead_reply_sync.leads_repo.touch_reply_checked", AsyncMock(return_value=lead)),
            patch("services.lead_reply_sync._classify_and_respond", AsyncMock()) as classify,
        ):
            result = await sync_lead_replies(AsyncMock(), lead=lead, user_id=lead.user_id)

        assert result == [new_message]
        create_message.assert_awaited_once()
        classify.assert_awaited_once()

    async def test_a_message_not_from_the_lead_is_ignored(self):
        """Our own sent message (or anything else on the thread) must not
        be mistaken for a reply."""
        lead = _make_lead()
        thread_json = json.dumps({
            "messages": [
                {"id": "gm-1", "from": "us@oursales.com", "subject": "intro", "body": "Hi Maria"},
            ]
        })

        with (
            patch("services.lead_reply_sync.gmail_get_thread.func", return_value=thread_json),
            patch("services.lead_reply_sync.lead_messages_repo.list_for_lead", AsyncMock(return_value=[])),
            patch("services.lead_reply_sync.lead_messages_repo.create", AsyncMock()) as create_message,
            patch("services.lead_reply_sync.leads_repo.touch_reply_checked", AsyncMock(return_value=lead)),
        ):
            result = await sync_lead_replies(AsyncMock(), lead=lead, user_id=lead.user_id)

        assert result == []
        create_message.assert_not_called()

    async def test_a_disconnected_or_errored_gmail_call_is_handled_without_raising(self):
        """Regression guard for the bug itself: if the credential lookup
        ever again resolves to the wrong user, gmail_get_thread returns a
        plain error string (not JSON) -- this must be handled gracefully,
        not crash the sync job for every other lead behind it."""
        lead = _make_lead()

        with (
            patch(
                "services.lead_reply_sync.gmail_get_thread.func",
                return_value="Error: Gmail not connected. Please connect your Gmail account first.",
            ),
            patch("services.lead_reply_sync.leads_repo.touch_reply_checked", AsyncMock(return_value=lead)) as touch,
        ):
            result = await sync_lead_replies(AsyncMock(), lead=lead, user_id=lead.user_id)

        assert result == []
        touch.assert_awaited_once()

    async def test_skips_leads_with_no_thread_or_a_terminal_status(self):
        no_thread = _make_lead(gmail_thread_id=None)
        assert await sync_lead_replies(AsyncMock(), lead=no_thread, user_id=no_thread.user_id) == []

        for status in ("do_not_contact", "closed", "awaiting_decision"):
            lead = _make_lead(status=status)
            with patch("services.lead_reply_sync.gmail_get_thread.func") as gmail_call:
                assert await sync_lead_replies(AsyncMock(), lead=lead, user_id=lead.user_id) == []
            gmail_call.assert_not_called()


class TestSyncAllSelectsTheRightLeads:
    async def test_sent_leads_and_pending_leads_with_a_thread_are_checked_others_are_not(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from services import lead_reply_sync

        sent = SimpleNamespace(id=1, user_id='u', status='sent', gmail_thread_id=None)
        pending_with_thread = SimpleNamespace(id=2, user_id='u', status='pending_approval', gmail_thread_id='t')
        pending_never_sent = SimpleNamespace(id=3, user_id='u', status='pending_approval', gmail_thread_id=None)
        checked = []

        async def fake_sync(db, *, lead, user_id):
            checked.append(lead.id)
            return []

        with patch('services.lead_reply_sync.leads_repo.list_all_by_status',
                   AsyncMock(return_value=[sent, pending_with_thread, pending_never_sent])), \
             patch('services.lead_reply_sync.sync_lead_replies', fake_sync):
            await lead_reply_sync.sync_all_sent_leads(AsyncMock())
        assert checked == [1, 2]


class TestReplyRule:
    """Any real answer except a clear no becomes a project; auto-replies and
    failed classifications do not."""

    async def _run(self, intent, lead=None, previous_status="sent"):
        from services import lead_reply_sync

        lead = lead or _make_lead(status="replied")
        reply = AsyncMock(id=uuid4(), body="hi")
        with (
            patch("services.lead_reply_sync.lead_messages_repo.list_for_lead", AsyncMock(return_value=[])),
            patch("services.lead_reply_sync.classify_reply", AsyncMock(return_value=intent)),
            patch("services.lead_reply_sync.lead_drafting.generate_reply_response", AsyncMock()) as draft,
            patch("services.lead_reply_sync.lead_conversion.convert_lead_to_deal", AsyncMock()) as convert,
            patch("services.lead_reply_sync.leads_repo.update_status", AsyncMock()) as set_status,
        ):
            await lead_reply_sync._classify_and_respond(
                AsyncMock(), lead=lead, reply=reply, user_id=lead.user_id,
                previous_status=previous_status,
            )
        return draft, convert, set_status

    async def test_interested_and_meeting_proposals_are_drafted_and_converted(self):
        for intent in ("interested", "meeting_time_proposed"):
            draft, convert, _ = await self._run(intent)
            draft.assert_awaited_once()
            convert.assert_awaited_once()

    async def test_unclear_is_converted_without_a_draft(self):
        draft, convert, _ = await self._run("unclear")
        draft.assert_not_awaited()
        convert.assert_awaited_once()

    async def test_explicit_opt_out_blocks_the_lead_and_is_not_converted(self):
        draft, convert, set_status = await self._run("opt_out")
        convert.assert_not_awaited()
        draft.assert_not_awaited()
        assert set_status.await_args.kwargs["status"] == "do_not_contact"

    async def test_a_plain_no_pauses_the_lead_for_the_rep_to_decide(self):
        draft, convert, set_status = await self._run("declined")
        convert.assert_not_awaited()
        draft.assert_not_awaited()
        assert set_status.await_args.kwargs["status"] == "awaiting_decision"

    async def test_out_of_office_is_not_an_answer_and_restores_the_prior_status(self):
        draft, convert, set_status = await self._run("out_of_office", previous_status="sent")
        convert.assert_not_awaited()
        assert set_status.await_args.kwargs["status"] == "sent"

    async def test_failed_classification_is_never_converted(self):
        draft, convert, set_status = await self._run("classifier_error")
        convert.assert_not_awaited()
        draft.assert_not_awaited()
        set_status.assert_not_awaited()

    async def test_already_converted_lead_stays_a_project_after_its_reply_draft(self):
        lead = _make_lead(status="converted", deal_id=uuid4())

        async def draft_flips_status(*args, **kwargs):
            lead.status = "pending_approval"

        from services import lead_reply_sync

        reply = AsyncMock(id=uuid4(), body="Thursday works")
        with (
            patch("services.lead_reply_sync.lead_messages_repo.list_for_lead", AsyncMock(return_value=[])),
            patch("services.lead_reply_sync.classify_reply", AsyncMock(return_value="meeting_time_proposed")),
            patch("services.lead_reply_sync.lead_drafting.generate_reply_response", draft_flips_status),
            patch("services.lead_reply_sync.lead_conversion.convert_lead_to_deal", AsyncMock()) as convert,
            patch("services.lead_reply_sync.leads_repo.update_status", AsyncMock()) as set_status,
        ):
            await lead_reply_sync._classify_and_respond(
                AsyncMock(), lead=lead, reply=reply, user_id=lead.user_id, previous_status="converted",
            )
        convert.assert_not_awaited()
        assert set_status.await_args.kwargs["status"] == "converted"

    async def test_a_conversion_error_does_not_break_reply_syncing(self):
        lead = _make_lead(status="replied")
        from services import lead_reply_sync

        with patch(
            "services.lead_reply_sync.lead_conversion.convert_lead_to_deal",
            AsyncMock(side_effect=RuntimeError("memory build failed")),
        ):
            await lead_reply_sync._auto_convert(AsyncMock(), lead=lead, user_id=lead.user_id)


class TestRetryUnclassifiedReply:
    """A reply saved while the model was down must be classified on a later sync."""

    async def _run(self, lead, thread, intent="unclear"):
        from services import lead_reply_sync

        with (
            patch("services.lead_reply_sync.lead_messages_repo.list_for_lead", AsyncMock(return_value=thread)),
            patch("services.lead_reply_sync.classify_reply", AsyncMock(return_value=intent)) as classify,
            patch("services.lead_reply_sync.lead_conversion.convert_lead_to_deal", AsyncMock()) as convert,
        ):
            tried = await lead_reply_sync.retry_unclassified_reply(
                AsyncMock(), lead=lead, user_id=lead.user_id
            )
        return tried, classify, convert

    @staticmethod
    def _msg(direction, minute):
        from datetime import datetime, timezone
        from types import SimpleNamespace

        return SimpleNamespace(
            id=uuid4(), direction=direction, kind="reply", subject="s", body="b",
            created_at=datetime(2026, 1, 1, 10, minute, tzinfo=timezone.utc),
        )

    async def test_a_stranded_reply_is_classified_and_acted_on(self):
        lead = _make_lead(status="replied")
        tried, classify, convert = await self._run(
            lead, [self._msg("outbound", 0), self._msg("inbound", 5)]
        )
        assert tried is True
        classify.assert_awaited_once()
        convert.assert_awaited_once()

    async def test_a_reply_already_followed_by_our_draft_is_not_classified_again(self):
        lead = _make_lead(status="replied")
        tried, classify, _ = await self._run(
            lead, [self._msg("inbound", 5), self._msg("outbound", 6)]
        )
        assert tried is False
        classify.assert_not_awaited()

    async def test_only_leads_at_replied_are_retried(self):
        for status in ("sent", "converted", "awaiting_decision", "do_not_contact"):
            tried, classify, _ = await self._run(
                _make_lead(status=status), [self._msg("inbound", 5)]
            )
            assert tried is False and not classify.await_count

    async def test_a_second_failure_leaves_the_lead_for_a_human_without_converting(self):
        lead = _make_lead(status="replied")
        tried, _, convert = await self._run(
            lead, [self._msg("inbound", 5)], intent="classifier_error"
        )
        assert tried is True
        convert.assert_not_awaited()
