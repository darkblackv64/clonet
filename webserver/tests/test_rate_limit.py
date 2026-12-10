"""Spend-heavy and token-guessable endpoints are rate limited per user.

Without this, one buggy client loop or leaked bearer token could burn the whole LLM
budget, and invite tokens could be guessed at full speed.
"""

from uuid import uuid4

import pytest
from fastapi import Depends
from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth.supabase import CurrentUser
from auth.supabase import get_current_user
from main import app as real_app
from services import rate_limit as rl
from tests.route_walk import iter_routes


@pytest.fixture(autouse=True)
def _fresh_limiter(monkeypatch):
    monkeypatch.delenv('RATE_LIMIT_DISABLED', raising=False)
    rl.limiter.reset()
    yield
    rl.limiter.reset()


class TestSlidingWindow:
    def test_allows_up_to_the_limit_then_blocks_with_a_wait_time(self):
        now = [0.0]
        lim = rl.SlidingWindowLimiter(clock=lambda: now[0])
        assert [lim.check('k', 3, 60) for _ in range(3)] == [0.0, 0.0, 0.0]
        wait = lim.check('k', 3, 60)
        assert 59 < wait <= 60

    def test_slot_frees_after_the_window(self):
        now = [0.0]
        lim = rl.SlidingWindowLimiter(clock=lambda: now[0])
        for _ in range(2):
            lim.check('k', 2, 10)
        assert lim.check('k', 2, 10) > 0
        now[0] = 10.5
        assert lim.check('k', 2, 10) == 0.0

    def test_keys_are_independent(self):
        lim = rl.SlidingWindowLimiter(clock=lambda: 0.0)
        lim.check('a', 1, 60)
        assert lim.check('a', 1, 60) > 0
        assert lim.check('b', 1, 60) == 0.0


def _app_with_limit(user_id):
    app = FastAPI()

    @app.get('/x', dependencies=[Depends(rl.rate_limit('t', 2, 60))])
    async def x():
        return {'ok': True}

    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=user_id)
    return app


def test_endpoint_returns_429_with_retry_after_and_limits_per_user():
    user = uuid4()
    client = TestClient(_app_with_limit(user))
    assert client.get('/x').status_code == 200
    assert client.get('/x').status_code == 200
    blocked = client.get('/x')
    assert blocked.status_code == 429
    assert int(blocked.headers['retry-after']) >= 1
    # a different user is unaffected
    assert TestClient(_app_with_limit(uuid4())).get('/x').status_code == 200


def test_disable_switch(monkeypatch):
    monkeypatch.setenv('RATE_LIMIT_DISABLED', 'true')
    client = TestClient(_app_with_limit(uuid4()))
    assert all(client.get('/x').status_code == 200 for _ in range(10))


@pytest.mark.parametrize('method,path', [
    ('POST', '/api/v1/chat/message'),
    ('POST', '/api/v1/chat/stream'),
    ('POST', '/api/v1/leads/import'),
    ('POST', '/api/v1/leads/verify'),
    ('POST', '/api/v1/leads/{lead_id}/enrich'),
    ('POST', '/api/v1/leads/{lead_id}/draft'),
    ('POST', '/api/v1/org/invites'),
    ('POST', '/api/v1/org/invites/accept'),
    ('POST', '/api/v1/voice/speech-to-text'),
])
def test_real_routes_are_wired_to_the_limiter(method, path):
    """Guards against someone re-declaring a route and silently dropping the limit."""
    route = next(
        r for full, r in iter_routes(real_app.routes)
        if full == path and method in getattr(r, 'methods', set())
    )
    names = {d.call.__qualname__ for d in route.dependant.dependencies}
    assert any('rate_limit' in n for n in names), f'{method} {path} has no rate limit'
