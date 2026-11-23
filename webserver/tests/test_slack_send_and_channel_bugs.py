"""Tests for the Slack write capability (added on request) and a bug
found alongside it: search_messages_in_channel always prepended '#' to
channel_name, so a model-natural '#marketing' produced the query
'in:##marketing', which matches nothing -- a silent false-negative, not
a crash, confirmed live against a real connected workspace.
"""

import json
from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.slack.service import SlackAPIError
from integrations.slack.service import SlackService
from integrations.slack.tools import slack_search_in_channel
from integrations.slack.tools import slack_send_message
from services import crm_executors


def _fake_credentials():
    creds = AsyncMock()
    creds.user_token = 'xoxp-fake'
    creds.bot_token = 'xoxb-fake'
    return creds


class TestChannelNameDoubleHashBug:
    async def test_leading_hash_is_stripped_before_building_the_query(self):
        service = SlackService(user_id='u1')
        with patch.object(service, '_get_credentials', return_value=_fake_credentials()):
            with patch.object(
                service, '_make_request',
                AsyncMock(return_value={'messages': {'matches': [], 'total': 0}}),
            ) as mock_request:
                await service.search_messages_in_channel(query='hi', channel_name='#marketing')
        _, kwargs = mock_request.call_args
        query = kwargs['params']['query']
        assert 'in:#marketing' in query
        assert 'in:##marketing' not in query

    async def test_no_leading_hash_still_works(self):
        service = SlackService(user_id='u1')
        with patch.object(service, '_get_credentials', return_value=_fake_credentials()):
            with patch.object(
                service, '_make_request',
                AsyncMock(return_value={'messages': {'matches': [], 'total': 0}}),
            ) as mock_request:
                await service.search_messages_in_channel(query='hi', channel_name='marketing')
        _, kwargs = mock_request.call_args
        assert 'in:#marketing' in kwargs['params']['query']

    def test_tool_normalizes_channel_name_in_its_own_display_text(self):
        with patch(
            "integrations.slack.tools.slack_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = AsyncMock()
            fake_result = AsyncMock(messages=[])
            fake_service.search_messages_in_channel = AsyncMock(return_value=fake_result)
            with patch("integrations.slack.tools.get_slack_service", return_value=fake_service):
                raw = slack_search_in_channel.func(query="hi", channel_name="#marketing", user_id="u1")
        assert '##marketing' not in raw
        assert '#marketing' in raw


class TestResolveChannelId:
    async def test_raw_channel_id_passes_through_unchanged(self):
        service = SlackService(user_id='u1')
        channel_id = await service.resolve_channel_id('C0ATX60939S')
        assert channel_id == 'C0ATX60939S'

    async def test_name_with_hash_is_looked_up(self):
        service = SlackService(user_id='u1')
        with patch.object(service, '_get_credentials', return_value=_fake_credentials()):
            with patch.object(
                service, '_make_request',
                AsyncMock(return_value={'channels': [{'name': 'marketing', 'id': 'C123'}]}),
            ):
                channel_id = await service.resolve_channel_id('#marketing')
        assert channel_id == 'C123'

    async def test_unknown_name_raises_clear_error(self):
        service = SlackService(user_id='u1')
        with patch.object(service, '_get_credentials', return_value=_fake_credentials()):
            with patch.object(
                service, '_make_request',
                AsyncMock(return_value={'channels': []}),
            ):
                try:
                    await service.resolve_channel_id('nonexistent')
                    assert False, 'expected SlackAPIError'
                except SlackAPIError as e:
                    assert 'nonexistent' in e.message

    async def test_raw_user_id_passes_through_unchanged(self):
        """A Slack user id (U-prefixed) in `channel` opens/reuses a DM with
        that user -- needed for proactive notifications sent directly to
        the connected user, not an external channel."""
        service = SlackService(user_id='u1')
        channel_id = await service.resolve_channel_id('U0ABE6P4ZK4')
        assert channel_id == 'U0ABE6P4ZK4'


class TestSendMessageJoinsIfNeeded:
    async def test_retries_after_joining_when_not_in_channel(self):
        service = SlackService(user_id='u1')
        calls = []

        async def fake_make_request(method, endpoint, data=None, params=None, use_user_token=True):
            calls.append(endpoint)
            if endpoint == 'chat.postMessage' and calls.count('chat.postMessage') == 1:
                raise SlackAPIError('Slack API error: not_in_channel')
            if endpoint == 'conversations.join':
                return {'ok': True}
            if endpoint == 'chat.postMessage':
                return {'ok': True, 'ts': '123.456', 'channel': 'C123'}
            raise AssertionError(f'unexpected endpoint {endpoint}')

        with patch.object(service, 'resolve_channel_id', AsyncMock(return_value='C123')):
            with patch.object(service, '_make_request', side_effect=fake_make_request):
                result = await service.send_message(channel='marketing', text='hi')

        assert result['ts'] == '123.456'
        assert calls == ['chat.postMessage', 'conversations.join', 'chat.postMessage']

    async def test_other_errors_are_not_retried(self):
        service = SlackService(user_id='u1')

        async def fake_make_request(method, endpoint, data=None, params=None, use_user_token=True):
            raise SlackAPIError('Slack API error: missing_scope')

        with patch.object(service, 'resolve_channel_id', AsyncMock(return_value='C123')):
            with patch.object(service, '_make_request', side_effect=fake_make_request):
                try:
                    await service.send_message(channel='marketing', text='hi')
                    assert False, 'expected SlackAPIError'
                except SlackAPIError as e:
                    assert 'missing_scope' in e.message


class TestSendMessageToolAndExecutorRegistration:
    def test_tool_returns_success_with_ts(self):
        with patch(
            "integrations.slack.tools.slack_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = AsyncMock()
            fake_service.send_message = AsyncMock(return_value={'ts': '1.1', 'channel': 'C123'})
            with patch("integrations.slack.tools.get_slack_service", return_value=fake_service):
                raw = slack_send_message.func(channel="marketing", text="hello team", user_id="u1")
        parsed = json.loads(raw)
        assert parsed['status'] == 'success'
        assert parsed['ts'] == '1.1'

    def test_registered_as_a_confirmable_write(self):
        assert crm_executors.is_supported('slack', 'send_message')

    def test_not_directly_exposed_to_the_agent(self):
        """The raw write tool must never reach the agent directly -- it's
        reachable only through the propose-wrapped version in
        agents/proposal_tools.py, which crm_executors confirms/executes."""
        from integrations.slack import SLACK_TOOLS
        assert 'slack_send_message' not in [t.name for t in SLACK_TOOLS]


class TestFindUserIdByTeam:
    """Used by the Socket Mode @mention listener to resolve which Clonett
    user owns an incoming event's Slack workspace."""

    def test_finds_the_user_id_for_a_matching_team(self):
        from integrations.slack.auth import SlackAuthManager, SlackCredentials
        manager = SlackAuthManager()
        manager._credentials['user-1'] = SlackCredentials(
            bot_token='xoxb-1', user_token='xoxp-1', team_id='T123', team_name='Acme',
        )
        assert manager.find_user_id_by_team('T123') == 'user-1'

    def test_returns_none_for_an_unknown_team(self):
        from integrations.slack.auth import SlackAuthManager, SlackCredentials
        manager = SlackAuthManager()
        manager._credentials['user-1'] = SlackCredentials(
            bot_token='xoxb-1', user_token='xoxp-1', team_id='T123', team_name='Acme',
        )
        assert manager.find_user_id_by_team('T999') is None
