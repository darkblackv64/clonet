"""Chat stream: the connect popup must not depend on the model asking for it, and a
crashed agent must end with a readable error instead of a dropped connection.

Reported failure: "check my gmail" -> every Gmail tool answered "not connected", then
the model call hit a provider rate limit (429). No popup ever opened, because it waited
for the model to call `request_integration_connect`, and the browser only showed
"network error" because the exception killed the SSE stream.
"""

import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine

from models import ChatRequest
from routers.chat import _create_stream_generator
from routers.chat import _friendly_stream_error
from routers.chat import _stream_agent_events
from tests.test_admin_overview import _user

TEST_DATABASE_URL = os.getenv('TEST_DATABASE_URL')


def _tool_end(name: str, output: str) -> dict:
    return {'event': 'on_tool_end', 'name': name, 'data': {'name': name, 'output': output}}


class FakeOrchestrator:
    """Yields scripted events, then optionally raises like a failing LLM call."""

    def __init__(self, events, then_raise=None):
        self.events, self.then_raise = events, then_raise

    async def astream_events(self, payload, version='v2'):
        for event in self.events:
            yield event
        if self.then_raise is not None:
            raise self.then_raise


async def _collect(gen):
    return [event async for event in gen]


class TestFriendlyStreamError:
    def test_rate_limit_says_so_and_names_the_fix(self):
        msg = _friendly_stream_error(RuntimeError('Error code: 429 - rate-limited upstream'))
        assert 'rate-limited' in msg and 'OPENROUTER_MODEL' in msg

    def test_daily_free_limit_is_named_with_the_reset(self):
        msg = _friendly_stream_error(
            RuntimeError('Error code: 429 - Rate limit exceeded: free-models-per-day')
        )
        assert 'daily' in msg and 'midnight UTC' in msg

    def test_out_of_credit(self):
        assert 'credit' in _friendly_stream_error(RuntimeError('Error code: 402'))

    def test_unknown_errors_stay_generic(self):
        assert 'try again' in _friendly_stream_error(ValueError('boom')).lower()


class TestStreamAgentEvents:
    async def test_events_pass_through_and_a_crash_becomes_an_error_event(self):
        orchestrator = FakeOrchestrator([{'event': 'a'}], then_raise=RuntimeError('429'))
        events = await _collect(_stream_agent_events(orchestrator, {}))
        assert events[0] == {'event': 'a'}
        assert events[-1]['event'] == '_stream_error'
        assert 'rate-limited' in events[-1]['data']['message']


pytestmark_db = pytest.mark.skipif(not TEST_DATABASE_URL, reason='TEST_DATABASE_URL not set')


@pytest_asyncio.fixture
async def db_env():
    engine = create_async_engine(TEST_DATABASE_URL)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield SimpleNamespace(db=session, factory=factory)
    await engine.dispose()


@pytestmark_db
class TestStreamOpensPopupWithoutTheModel:
    async def _run(self, env, message, orchestrator):
        user = await _user(env.db)
        request = ChatRequest(message=message)
        with patch('routers.chat.get_session_factory', return_value=env.factory):
            events = await _collect(_create_stream_generator(request, user, orchestrator))
        return [(e['event'], json.loads(e['data'])) for e in events]

    async def test_gmail_not_connected_opens_the_popup_even_if_the_model_then_crashes(self, db_env):
        orchestrator = FakeOrchestrator(
            [_tool_end('gmail_get_unread_count', 'Error: Gmail not connected. Please connect your Gmail account first.')],
            then_raise=RuntimeError('Error code: 429'),
        )
        events = await self._run(db_env, 'check my gmail', orchestrator)
        names = [name for name, _ in events]
        assert ('integration_connect_requested', {'provider': 'gmail'}) in events
        assert 'error' in names, 'a crash must surface as an error event'
        assert names[-1] == 'complete'

    async def test_popup_is_not_repeated_when_the_model_also_asks(self, db_env):
        asked = json.dumps({'status': 'integration_connect_requested', 'provider': 'gmail'})
        orchestrator = FakeOrchestrator([
            _tool_end('gmail_get_unread_count', 'Error: Gmail not connected.'),
            _tool_end('request_integration_connect', asked),
        ])
        events = await self._run(db_env, 'check my gmail', orchestrator)
        assert [n for n, _ in events].count('integration_connect_requested') == 1

    async def test_every_not_connected_tool_the_user_named_gets_its_popup(self, db_env):
        orchestrator = FakeOrchestrator([
            _tool_end('slack_search_messages', 'Slack not connected'),
            _tool_end('gmail_get_unread_count', 'Error: Gmail not connected.'),
        ])
        events = await self._run(db_env, 'check slack and gmail', orchestrator)
        providers = [d['provider'] for n, d in events if n == 'integration_connect_requested']
        assert sorted(providers) == ['gmail', 'slack']

    async def test_a_tool_the_agent_tried_on_its_own_does_not_open_a_popup(self, db_env):
        orchestrator = FakeOrchestrator([
            _tool_end('hubspot_search_contacts', 'No contacts found'),
            _tool_end('salesforce_search_leads', 'Error: Salesforce not connected.'),
        ])
        events = await self._run(db_env, 'find Acme in hubspot', orchestrator)
        assert 'integration_connect_requested' not in [n for n, _ in events]

    async def test_a_connected_tool_result_opens_no_popup(self, db_env):
        orchestrator = FakeOrchestrator([_tool_end('gmail_get_unread_count', 'You have 3 unread emails.')])
        events = await self._run(db_env, 'check my gmail', orchestrator)
        assert 'integration_connect_requested' not in [n for n, _ in events]


class TestImplicitConnectProvidersNonStreaming:
    def test_first_failure_and_user_named_later_failures_count(self):
        from routers.chat import _implicit_connect_providers

        msgs = [
            SimpleNamespace(name='slack_search_messages', content='Slack not connected'),
            SimpleNamespace(name='gmail_get_unread_count', content='Error: Gmail not connected.'),
            SimpleNamespace(name='notion_search', content='Error: Notion not connected.'),
        ]
        assert _implicit_connect_providers(msgs, user_message='check slack and gmail') == ['gmail', 'slack']
