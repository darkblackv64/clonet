"""End-to-end check of the SSE wire format on the real /chat/stream route.

No test exercised `EventSourceResponse` itself, so a major upgrade of
sse-starlette (2 -> 3) and Starlette (0.x -> 1.x) could change the bytes the
browser parses (`lib/chat/stream-parser.ts`) without any test failing. The
agent and database are replaced with a fake generator; everything from the
route to the bytes on the wire is the real code.
"""

import json
from uuid import uuid4

from fastapi.testclient import TestClient

import routers.chat as chat_router
from auth.supabase import CurrentUser
from auth.supabase import get_current_user
from deps import get_orchestrator
from main import app


def _parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.replace('\r\n', '\n').split('\n\n'):
        fields = dict(line.split(': ', 1) for line in block.splitlines() if ': ' in line)
        if 'event' in fields:
            events.append((fields['event'], json.loads(fields['data'])))
    return events


def test_stream_sends_named_events_with_json_data(monkeypatch):
    monkeypatch.setenv('RATE_LIMIT_DISABLED', 'true')

    async def fake_generator(request, user, orchestrator):
        yield chat_router._create_sse_event('token', {'content': 'Hel'})
        yield chat_router._create_sse_event('token', {'content': 'lo'})
        yield chat_router._create_sse_event('done', {'session_id': 's-1'})

    monkeypatch.setattr(chat_router, '_create_stream_generator', fake_generator)
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=uuid4())
    app.dependency_overrides[get_orchestrator] = lambda: object()
    try:
        client = TestClient(app)  # no `with`: skips startup jobs
        with client.stream('POST', '/api/v1/chat/stream', json={'message': 'hi'}) as response:
            assert response.status_code == 200
            assert response.headers['content-type'].startswith('text/event-stream')
            body = ''.join(response.iter_text())
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_orchestrator, None)

    assert _parse_sse(body) == [
        ('token', {'content': 'Hel'}),
        ('token', {'content': 'lo'}),
        ('done', {'session_id': 's-1'}),
    ]
