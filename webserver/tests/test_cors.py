"""The browser asks permission (a CORS "preflight") before any PUT/PATCH/DELETE.

PATCH was once missing from the allowed list, so every edit that used it (saving a
draft, renaming a chat) failed in the browser as "Failed to fetch" while curl and
the unit tests, which skip the browser's preflight, passed.
"""

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.route_walk import iter_routes


@pytest.mark.parametrize('method', ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
def test_preflight_allows_every_method_the_api_uses(method):
    client = TestClient(app)  # no `with`: skips startup jobs
    response = client.options(
        '/api/v1/leads',
        headers={'Origin': 'http://localhost:3000', 'Access-Control-Request-Method': method},
    )
    assert response.status_code == 200
    assert method in response.headers['access-control-allow-methods']


def test_every_method_used_by_a_route_is_allowed_by_cors():
    from config import CORS_CONFIG

    routes = [r for path, r in iter_routes(app.routes) if path.startswith('/api/')]
    assert routes, 'found no API routes: the walk is broken, so this check would pass vacuously'
    used = {m for route in routes for m in getattr(route, 'methods', set())} - {'HEAD'}
    missing = used - set(CORS_CONFIG['allow_methods'])
    assert not missing, f'routes use methods CORS would block: {missing}'


def test_preflight_from_an_unlisted_origin_is_refused():
    """Any-origin CORS let a malicious page call the API with a user's bearer token."""
    client = TestClient(app)
    response = client.options(
        '/api/v1/leads',
        headers={'Origin': 'https://evil.example.com', 'Access-Control-Request-Method': 'GET'},
    )
    assert response.status_code == 400
    assert 'access-control-allow-origin' not in response.headers


def test_default_origins_are_the_frontend_and_local_dev(monkeypatch):
    import config

    monkeypatch.delenv('CORS_ALLOW_ORIGINS', raising=False)
    monkeypatch.setattr(config, 'FRONTEND_URL', 'https://app.example.com/')
    origins = config._cors_origins()
    assert 'https://app.example.com' in origins and 'http://localhost:3000' in origins
    assert '*' not in origins


def test_cors_allow_origins_env_overrides(monkeypatch):
    import config

    monkeypatch.setenv('CORS_ALLOW_ORIGINS', 'https://a.example.com, https://b.example.com/')
    assert config._cors_origins() == ['https://a.example.com', 'https://b.example.com']
