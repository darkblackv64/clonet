"""Tests for the Slack Socket Mode @mention listener.

`_handle_app_mention` is the core of the feature: resolve which Clonett
user owns the Slack workspace, run the exact same `routers.chat.
send_message` pipeline the web chat uses, then post the reply back in
the mention's thread. These tests verify that orchestration without a
live Slack connection or a live LLM.
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import UUID
from uuid import uuid4

from models import ChatResponse

import integrations.slack.socket_mode as socket_mode


REAL_USER_ID = UUID('11111111-1111-1111-1111-111111111111')

import pytest


@pytest.fixture(autouse=True)
def _connected_slack_person_is_u1():
    """By default the person who connected Slack is Slack user U1, and test events come from U1."""
    creds = MagicMock(authed_user={'id': 'U1'})
    with patch("integrations.slack.socket_mode.slack_auth_manager.get_credentials", return_value=creds):
        yield


def _fake_response(session_id=None, message="Here's the deal status."):
    return ChatResponse(
        session_id=session_id or uuid4(),
        message=message,
        created_at=datetime.now(timezone.utc),
    )


class TestMentionTextStripping:
    def test_strips_leading_mention_token(self):
        cleaned = socket_mode._MENTION_PATTERN.sub(
            '', '<@U0123ABCD> what is the status of Acme?', count=1
        ).strip()
        assert cleaned == 'what is the status of Acme?'

    def test_leaves_text_without_a_mention_unchanged(self):
        cleaned = socket_mode._MENTION_PATTERN.sub('', 'just a message', count=1).strip()
        assert cleaned == 'just a message'


class TestHandleAppMention:
    async def test_drops_event_with_no_connected_clonet_user(self):
        event = {'team': 'T999', 'channel': 'C1', 'text': '<@U1> hi', 'ts': '1.1'}
        with (
            patch("integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team", return_value=None),
            patch("integrations.slack.socket_mode.send_message") as mock_send,
        ):
            await socket_mode._handle_app_mention(event)
        mock_send.assert_not_called()

    async def test_ignores_events_carrying_a_bot_id(self):
        event = {'team': 'T1', 'channel': 'C1', 'text': 'hi', 'ts': '1.1', 'bot_id': 'B1'}
        with patch("integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team") as mock_find:
            await socket_mode._handle_app_mention(event)
        mock_find.assert_not_called()

    async def test_resolves_user_runs_chat_pipeline_and_replies_in_thread(self):
        socket_mode._THREAD_SESSIONS.clear()
        event = {
            'team': 'T1', 'channel': 'C1', 'text': '<@U1> what is the status of Acme?',
            'ts': '100.1', 'thread_ts': '100.1', 'user': 'U1',
        }
        fake_service = MagicMock()
        fake_service.send_message = AsyncMock(return_value={'ok': True, 'ts': '100.2'})
        response = _fake_response(message="Acme is in Negotiation.")

        with (
            patch(
                "integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team",
                return_value=str(REAL_USER_ID),
            ),
            patch("integrations.slack.socket_mode.get_session_factory") as mock_factory,
            patch("integrations.slack.socket_mode.send_message", AsyncMock(return_value=response)) as mock_send,
            patch("integrations.slack.socket_mode.get_slack_service", return_value=fake_service),
            patch("integrations.slack.socket_mode._get_orchestrator", return_value="fake-orchestrator"),
        ):
            fake_db = AsyncMock()
            mock_factory.return_value.return_value.__aenter__.return_value = fake_db
            mock_factory.return_value.return_value.__aexit__.return_value = None
            await socket_mode._handle_app_mention(event)

        mock_send.assert_awaited_once()
        _, kwargs = mock_send.call_args
        assert kwargs['request'].message == 'what is the status of Acme?'
        assert kwargs['user'].user_id == REAL_USER_ID
        assert kwargs['orchestrator'] == "fake-orchestrator"

        fake_service.send_message.assert_awaited_once_with(
            channel='C1', text='Acme is in Negotiation.', thread_ts='100.1',
        )
        assert socket_mode._THREAD_SESSIONS[('C1', '100.1')] == response.session_id

    async def test_starts_a_new_thread_when_mention_is_top_level(self):
        """No thread_ts on the event means this mention starts a new
        thread -- the reply should be threaded under the mention's own ts."""
        socket_mode._THREAD_SESSIONS.clear()
        event = {'team': 'T1', 'channel': 'C1', 'text': '<@U1> hi', 'ts': '200.1', 'user': 'U1'}
        fake_service = MagicMock()
        fake_service.send_message = AsyncMock(return_value={'ok': True})
        response = _fake_response(message="Hey there.")

        with (
            patch(
                "integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team",
                return_value=str(REAL_USER_ID),
            ),
            patch("integrations.slack.socket_mode.get_session_factory") as mock_factory,
            patch("integrations.slack.socket_mode.send_message", AsyncMock(return_value=response)),
            patch("integrations.slack.socket_mode.get_slack_service", return_value=fake_service),
            patch("integrations.slack.socket_mode._get_orchestrator", return_value="fake-orchestrator"),
        ):
            fake_db = AsyncMock()
            mock_factory.return_value.return_value.__aenter__.return_value = fake_db
            mock_factory.return_value.return_value.__aexit__.return_value = None
            await socket_mode._handle_app_mention(event)

        fake_service.send_message.assert_awaited_once_with(
            channel='C1', text='Hey there.', thread_ts='200.1',
        )

    async def test_reuses_existing_session_for_a_known_thread(self):
        existing_session_id = uuid4()
        socket_mode._THREAD_SESSIONS.clear()
        socket_mode._THREAD_SESSIONS[('C1', '100.1')] = existing_session_id
        event = {
            'team': 'T1', 'channel': 'C1', 'text': '<@U1> follow up',
            'ts': '100.3', 'thread_ts': '100.1', 'user': 'U1',
        }
        fake_service = MagicMock()
        fake_service.send_message = AsyncMock(return_value={'ok': True})
        response = _fake_response(session_id=existing_session_id, message="Still in Negotiation.")

        with (
            patch(
                "integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team",
                return_value=str(REAL_USER_ID),
            ),
            patch("integrations.slack.socket_mode.get_session_factory") as mock_factory,
            patch("integrations.slack.socket_mode.send_message", AsyncMock(return_value=response)) as mock_send,
            patch("integrations.slack.socket_mode.get_slack_service", return_value=fake_service),
            patch("integrations.slack.socket_mode._get_orchestrator", return_value="fake-orchestrator"),
        ):
            fake_db = AsyncMock()
            mock_factory.return_value.return_value.__aenter__.return_value = fake_db
            mock_factory.return_value.return_value.__aexit__.return_value = None
            await socket_mode._handle_app_mention(event)

        _, kwargs = mock_send.call_args
        assert kwargs['request'].session_id == existing_session_id

    async def test_chat_pipeline_failure_still_posts_a_reply(self):
        """Never leave the user hanging with Slack's eternal '...' spinner."""
        socket_mode._THREAD_SESSIONS.clear()
        event = {'team': 'T1', 'channel': 'C1', 'text': '<@U1> hi', 'ts': '300.1', 'user': 'U1'}
        fake_service = MagicMock()
        fake_service.send_message = AsyncMock(return_value={'ok': True})

        with (
            patch(
                "integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team",
                return_value=str(REAL_USER_ID),
            ),
            patch("integrations.slack.socket_mode.get_session_factory") as mock_factory,
            patch("integrations.slack.socket_mode.send_message", AsyncMock(side_effect=RuntimeError("boom"))),
            patch("integrations.slack.socket_mode.get_slack_service", return_value=fake_service),
            patch("integrations.slack.socket_mode._get_orchestrator", return_value="fake-orchestrator"),
        ):
            fake_db = AsyncMock()
            mock_factory.return_value.return_value.__aenter__.return_value = fake_db
            mock_factory.return_value.return_value.__aexit__.return_value = None
            await socket_mode._handle_app_mention(event)

        fake_service.send_message.assert_awaited_once()
        _, kwargs = fake_service.send_message.call_args
        assert 'went wrong' in kwargs['text'].lower()


class TestMaybeHandleThreadReply:
    """Lets a human keep talking in a thread Clonett already started,
    without re-mentioning the bot every turn. Found missing via live
    testing: a thread reply with no @mention produces no Slack event at
    all for app_mention subscribers, so the bot never saw it."""

    async def test_ignores_messages_outside_any_tracked_thread(self):
        socket_mode._THREAD_SESSIONS.clear()
        event = {'channel': 'C1', 'thread_ts': '999.1', 'text': 'random chatter', 'ts': '999.2'}
        with patch("integrations.slack.socket_mode._handle_app_mention") as mock_handle:
            await socket_mode._maybe_handle_thread_reply(event)
        mock_handle.assert_not_called()

    async def test_ignores_bot_messages(self):
        socket_mode._THREAD_SESSIONS[('C1', '100.1')] = uuid4()
        event = {'channel': 'C1', 'thread_ts': '100.1', 'text': 'hi', 'ts': '100.5', 'bot_id': 'B1'}
        with patch("integrations.slack.socket_mode._handle_app_mention") as mock_handle:
            await socket_mode._maybe_handle_thread_reply(event)
        mock_handle.assert_not_called()

    async def test_ignores_message_subtypes_like_edits(self):
        socket_mode._THREAD_SESSIONS[('C1', '100.1')] = uuid4()
        event = {
            'channel': 'C1', 'thread_ts': '100.1', 'text': 'edited text',
            'ts': '100.5', 'subtype': 'message_changed',
        }
        with patch("integrations.slack.socket_mode._handle_app_mention") as mock_handle:
            await socket_mode._maybe_handle_thread_reply(event)
        mock_handle.assert_not_called()

    async def test_ignores_messages_that_still_contain_a_mention(self):
        """app_mention already fires its own event for this same message --
        handling it here too would double-reply."""
        socket_mode._THREAD_SESSIONS[('C1', '100.1')] = uuid4()
        event = {
            'channel': 'C1', 'thread_ts': '100.1', 'text': '<@U1> also check this',
            'ts': '100.5',
        }
        with patch("integrations.slack.socket_mode._handle_app_mention") as mock_handle:
            await socket_mode._maybe_handle_thread_reply(event)
        mock_handle.assert_not_called()

    async def test_handles_a_plain_reply_in_a_tracked_thread(self):
        socket_mode._THREAD_SESSIONS[('C1', '100.1')] = uuid4()
        event = {
            'channel': 'C1', 'thread_ts': '100.1', 'text': 'pick one and tell me the status',
            'ts': '100.5',
        }
        with patch("integrations.slack.socket_mode._handle_app_mention") as mock_handle:
            await socket_mode._maybe_handle_thread_reply(event)
        mock_handle.assert_awaited_once_with(event)



class TestOnlyTheConnectedPersonCanDriveTheAssistant:
    """Found in a multi-user review: the bot answers with the CONNECTING person's
    mail and CRM, and used to answer anyone in the Slack workspace."""

    def _patches(self, fake_service):
        return (
            patch("integrations.slack.socket_mode.slack_auth_manager.find_user_id_by_team", return_value=str(REAL_USER_ID)),
            patch("integrations.slack.socket_mode.get_slack_service", return_value=fake_service),
            patch("integrations.slack.socket_mode.send_message", new_callable=AsyncMock),
        )

    async def test_a_teammate_mentioning_the_bot_gets_a_refusal_and_no_data(self):
        socket_mode._THREAD_SESSIONS.clear()
        fake_service = MagicMock(); fake_service.send_message = AsyncMock()
        event = {'team': 'T1', 'channel': 'C1', 'text': "<@B> summarize my boss's inbox", 'ts': '5.1', 'user': 'U_TEAMMATE'}
        p1, p2, p3 = self._patches(fake_service)
        with p1, p2, p3 as mock_send:
            await socket_mode._handle_app_mention(event)
        mock_send.assert_not_called()  # the chat pipeline (and so the connector's tools) never ran
        sent = fake_service.send_message.await_args.kwargs
        assert sent['channel'] == 'C1' and "someone else's Clonett" in sent['text']

    async def test_a_plain_thread_reply_from_a_teammate_is_ignored_silently(self):
        fake_service = MagicMock(); fake_service.send_message = AsyncMock()
        event = {'team': 'T1', 'channel': 'C1', 'text': 'and what about the CRM?', 'ts': '5.2', 'thread_ts': '5.1', 'user': 'U_TEAMMATE'}
        p1, p2, p3 = self._patches(fake_service)
        with p1, p2, p3 as mock_send:
            await socket_mode._handle_app_mention(event)
        mock_send.assert_not_called()
        fake_service.send_message.assert_not_awaited()

    async def test_fails_closed_when_the_connecting_persons_slack_id_is_unknown(self):
        fake_service = MagicMock(); fake_service.send_message = AsyncMock()
        event = {'team': 'T1', 'channel': 'C1', 'text': '<@B> hi', 'ts': '5.3', 'user': 'U1'}
        p1, p2, p3 = self._patches(fake_service)
        with p1, p2, p3 as mock_send, patch(
            "integrations.slack.socket_mode.slack_auth_manager.get_credentials", return_value=None
        ):
            await socket_mode._handle_app_mention(event)
        mock_send.assert_not_called()

    async def test_the_connected_person_still_gets_answers(self):
        socket_mode._THREAD_SESSIONS.clear()
        fake_service = MagicMock(); fake_service.send_message = AsyncMock(return_value={'ok': True})
        event = {'team': 'T1', 'channel': 'C1', 'text': '<@B> status?', 'ts': '5.4', 'user': 'U1'}
        p1, p2, p3 = self._patches(fake_service)
        with p1, p2, p3 as mock_send:
            mock_send.return_value = _fake_response(message='All good.')
            await socket_mode._handle_app_mention(event)
        mock_send.assert_awaited_once()
        assert fake_service.send_message.await_args.kwargs['text'] == 'All good.'
