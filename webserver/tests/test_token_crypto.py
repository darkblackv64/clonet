"""Stored OAuth tokens must not be readable from the database alone.

Before this, `integration_credentials` held refresh tokens (and client secrets in
`extra`) in plain text, so a leaked backup or read-only SQL role meant account
takeover of every connected Gmail/CRM/Slack. These tests pin the contract:
ciphertext at rest, legacy plaintext still readable, key rotation, loud failure on a
wrong or missing key, and the opt-in "refuse to store plain text" switch.
"""

import pytest
from cryptography.fernet import Fernet

from integrations import token_crypto
from integrations.token_crypto import CredentialEncryptionError

KEY_A = Fernet.generate_key().decode()
KEY_B = Fernet.generate_key().decode()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv('CREDENTIALS_ENCRYPTION_KEY', raising=False)
    monkeypatch.delenv('REQUIRE_CREDENTIALS_ENCRYPTION', raising=False)


def test_round_trip_and_ciphertext_hides_the_token(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    stored = token_crypto.encrypt('1//refresh-token-value')
    assert stored.startswith(token_crypto.PREFIX)
    assert 'refresh-token-value' not in stored
    assert token_crypto.decrypt(stored) == '1//refresh-token-value'


def test_none_passes_through_and_encrypt_is_idempotent(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    assert token_crypto.encrypt(None) is None
    once = token_crypto.encrypt('abc')
    assert token_crypto.encrypt(once) == once  # never double-encrypts


def test_legacy_plaintext_rows_still_read(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    assert token_crypto.decrypt('xoxp-old-plaintext') == 'xoxp-old-plaintext'


def test_extra_is_encrypted_as_a_whole(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    extra = {'client_secret': 'shh', 'instance_url': 'https://x.example.com'}
    stored = token_crypto.encrypt_extra(extra)
    assert list(stored) == ['_enc'] and 'shh' not in stored['_enc']
    assert token_crypto.decrypt_extra(stored) == extra
    assert token_crypto.decrypt_extra(extra) == extra  # legacy plaintext dict
    assert token_crypto.decrypt_extra(None) == {}
    assert token_crypto.encrypt_extra({}) is None


def test_no_key_stores_plaintext_by_default(monkeypatch):
    assert token_crypto.encrypt('abc') == 'abc'
    assert token_crypto.encrypt_extra({'a': 1}) == {'a': 1}


def test_require_flag_refuses_plaintext(monkeypatch):
    monkeypatch.setenv('REQUIRE_CREDENTIALS_ENCRYPTION', 'true')
    with pytest.raises(CredentialEncryptionError):
        token_crypto.encrypt('abc')
    with pytest.raises(CredentialEncryptionError):
        token_crypto.encrypt_extra({'a': 1})


def test_reading_ciphertext_without_a_key_fails_loudly(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    stored = token_crypto.encrypt('abc')
    monkeypatch.delenv('CREDENTIALS_ENCRYPTION_KEY')
    with pytest.raises(CredentialEncryptionError):
        token_crypto.decrypt(stored)


def test_wrong_key_fails_loudly(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    stored = token_crypto.encrypt('abc')
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_B)
    with pytest.raises(CredentialEncryptionError):
        token_crypto.decrypt(stored)


def test_rotation_new_key_first_old_key_still_decrypts(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_A)
    old = token_crypto.encrypt('abc')
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', f'{KEY_B},{KEY_A}')
    assert token_crypto.decrypt(old) == 'abc'
    fresh = token_crypto.encrypt(token_crypto.decrypt(old))
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', KEY_B)  # old key dropped
    assert token_crypto.decrypt(fresh) == 'abc'


def test_malformed_key_is_a_clear_error(monkeypatch):
    monkeypatch.setenv('CREDENTIALS_ENCRYPTION_KEY', 'not-a-fernet-key')
    with pytest.raises(CredentialEncryptionError):
        token_crypto.encrypt('abc')
