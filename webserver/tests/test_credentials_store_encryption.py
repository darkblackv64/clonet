"""`credentials_store.save` must write ciphertext and `load` must return plaintext.

Reads the raw column with a separate connection to prove what is actually at rest.
Needs the throwaway test Postgres (skipped otherwise, like the other DB tests).
"""

import os
import uuid

import asyncpg
import pytest
from cryptography.fernet import Fernet

from integrations import credentials_store

pytestmark = pytest.mark.skipif(
    not os.getenv('TEST_DATABASE_URL'), reason='TEST_DATABASE_URL not set'
)


async def test_database_holds_ciphertext_but_load_returns_plaintext(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', Fernet.generate_key().decode())
    user_id = uuid.uuid4()
    raw_url = credentials_store._raw_database_url()
    conn = await asyncpg.connect(raw_url)
    try:
        await conn.execute("INSERT INTO auth.users (id, email) VALUES ($1, 'enc@example.com')", user_id)
        await credentials_store.save(
            user_id=user_id, provider='hubspot', access_token='AT-secret',
            refresh_token='RT-secret', extra={'client_secret': 'CS-secret'},
        )
        raw = await conn.fetchrow(
            'SELECT access_token, refresh_token, extra::text AS extra '
            'FROM integration_credentials WHERE user_id = $1', user_id,
        )
        for stored in (raw['access_token'], raw['refresh_token'], raw['extra']):
            assert 'secret' not in stored
        assert raw['access_token'].startswith('enc:v1:')

        loaded = await credentials_store.load(user_id, 'hubspot')
        assert (loaded.access_token, loaded.refresh_token) == ('AT-secret', 'RT-secret')
        assert loaded.extra == {'client_secret': 'CS-secret'}
    finally:
        await conn.execute('DELETE FROM auth.users WHERE id = $1', user_id)
        await conn.close()
