"""Canary: the test process must never see the developer's real database or API keys."""

import os


def test_database_url_is_never_a_real_host():
    url = os.environ['DATABASE_URL']
    assert 'supabase' not in url and 'amazonaws' not in url
    assert '127.0.0.1' in url or 'localhost' in url


def test_paid_service_keys_are_blank():
    for name in ('ZEROBOUNCE_API_KEY', 'ELEVENLABS_API_KEY', 'TAVILY_API_KEY', 'OPENROUTER_API_KEY'):
        assert os.environ.get(name) == '', name
