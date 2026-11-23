"""Regression tests for Salesforce PKCE support.

This org's Connected App has "Require Proof Key for Code Exchange (PKCE)"
locked on -- a Salesforce-side default that can't be disabled in the app
config. Without sending a code_challenge on the authorize request and a
matching code_verifier on the token exchange, Salesforce rejects the
authorization request outright.
"""

import base64
import hashlib
from unittest.mock import AsyncMock
from unittest.mock import patch
from urllib.parse import parse_qs
from urllib.parse import urlparse

from integrations.salesforce.auth import SalesforceAuthManager


def _make_manager():
    with patch("integrations.salesforce.auth._get_client_id", return_value="client123"):
        manager = SalesforceAuthManager()
        url, state = manager.create_authorization_url("user1")
    return manager, url, state


class TestAuthorizationUrlIncludesPkceChallenge:
    def test_includes_code_challenge_and_s256_method(self):
        _, url, _ = _make_manager()
        params = parse_qs(urlparse(url).query)
        assert params["code_challenge_method"] == ["S256"]
        assert "code_challenge" in params
        assert len(params["code_challenge"][0]) > 0

    def test_challenge_matches_sha256_of_stored_verifier(self):
        manager, url, state = _make_manager()
        params = parse_qs(urlparse(url).query)
        verifier = manager._pending_pkce[state]
        expected_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode()).digest()
        ).rstrip(b"=").decode()
        assert params["code_challenge"][0] == expected_challenge

    def test_each_call_gets_a_fresh_unique_verifier(self):
        manager, _, state1 = _make_manager()
        with patch("integrations.salesforce.auth._get_client_id", return_value="client123"):
            _, state2 = manager.create_authorization_url("user2")
        assert manager._pending_pkce[state1] != manager._pending_pkce[state2]


class TestTokenExchangeSendsStoredVerifier:
    async def test_includes_code_verifier_from_matching_authorize_call(self):
        manager, _, state = _make_manager()
        expected_verifier = manager._pending_pkce[state]
        sent_data = {}

        class _FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "access_token": "tok",
                    "refresh_token": "ref",
                    "instance_url": "https://example.my.salesforce.com",
                }

        async def fake_post(url, data=None, headers=None):
            sent_data.update(data)
            return _FakeResponse()

        with patch("integrations.salesforce.auth._get_client_id", return_value="client123"), \
             patch("integrations.salesforce.auth._get_client_secret", return_value="secret123"), \
             patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post = fake_post
            mock_client_cls.return_value.__aenter__.return_value = mock_client
            await manager.exchange_code_for_credentials("authcode", state)

        assert sent_data["code_verifier"] == expected_verifier

    async def test_verifier_is_single_use_and_removed_after_exchange(self):
        manager, _, state = _make_manager()

        class _FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "access_token": "tok",
                    "refresh_token": "ref",
                    "instance_url": "https://example.my.salesforce.com",
                }

        async def fake_post(url, data=None, headers=None):
            return _FakeResponse()

        with patch("integrations.salesforce.auth._get_client_id", return_value="client123"), \
             patch("integrations.salesforce.auth._get_client_secret", return_value="secret123"), \
             patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post = fake_post
            mock_client_cls.return_value.__aenter__.return_value = mock_client
            await manager.exchange_code_for_credentials("authcode", state)

        assert state not in manager._pending_pkce
