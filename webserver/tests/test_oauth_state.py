"""Tests for services.oauth_state, and the CSRF/account-hijack fix it
enables across every OAuth integration.

Found via code review: every integration (HubSpot, Salesforce, Notion,
Slack, and Google's shared module for Gmail/Calendar/Drive) built its
OAuth `state` parameter as a plain, unsigned `f'{user_id}:{provider}'`
string and trusted it verbatim on the callback (`state.split(':')[0]`).
`state` is round-tripped through the provider unmodified -- the provider
enforces nothing about its contents. That meant anyone could start their
OWN OAuth consent with their OWN account, hand-craft
`state=<victim_user_id>:hubspot` directly in the provider's authorize
URL (no need to go through our own `/auth/.../initiate` endpoint at
all), and our callback would bind the ATTACKER's connected account to
the VICTIM's Clonett user -- no victim interaction needed, since the
attacker's own browser completes the entire flow by itself.
"""

from unittest.mock import AsyncMock
from unittest.mock import patch

from services import oauth_state


class TestCreateAndConsumeState:
    def test_round_trip_returns_the_original_user_id(self):
        token = oauth_state.create_state("user-123", "hubspot")
        assert oauth_state.consume_state(token, provider="hubspot") == "user-123"

    def test_each_call_gets_a_unique_unguessable_token(self):
        token1 = oauth_state.create_state("user-123", "hubspot")
        token2 = oauth_state.create_state("user-123", "hubspot")
        assert token1 != token2
        # Long enough to not be brute-forceable within a 10-minute TTL.
        assert len(token1) > 30

    def test_consuming_is_one_time_use(self):
        token = oauth_state.create_state("user-123", "slack")
        assert oauth_state.consume_state(token, provider="slack") == "user-123"
        assert oauth_state.consume_state(token, provider="slack") is None

    def test_wrong_provider_is_rejected(self):
        """A state issued for one integration must not work on another's
        callback -- otherwise a token meant for 'gmail' could be replayed
        against 'calendar' or 'drive'."""
        token = oauth_state.create_state("user-123", "gmail")
        assert oauth_state.consume_state(token, provider="calendar") is None

    def test_an_unknown_forged_token_is_rejected(self):
        """The core fix: a state value nobody actually issued -- e.g. an
        attacker's hand-crafted '<victim_user_id>:hubspot' -- must be
        rejected outright, never fall back to being treated as a literal
        user_id."""
        forged = "some-victim-user-id:hubspot"
        assert oauth_state.consume_state(forged, provider="hubspot") is None

    def test_expired_state_is_rejected(self):
        with patch("services.oauth_state.time.monotonic", return_value=1000.0):
            token = oauth_state.create_state("user-123", "notion")
        with patch("services.oauth_state.time.monotonic", return_value=1000.0 + 601):
            assert oauth_state.consume_state(token, provider="notion") is None


class TestHubspotCallbackRejectsAForgedState:
    """End-to-end check on one representative integration: a state value
    that was never issued by create_authorization_url must make
    exchange_code_for_credentials fail before ever calling HubSpot's
    token endpoint (confirmed by the fake httpx client never being hit)."""

    async def test_forged_state_never_reaches_the_token_exchange(self):
        from integrations.hubspot.auth import HubSpotAuthManager

        manager = HubSpotAuthManager()
        httpx_post = AsyncMock()

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client_cls.return_value.__aenter__.return_value.post = httpx_post
            try:
                await manager.exchange_code_for_credentials(
                    "some-code", "victim-user-id:hubspot"
                )
                raised = False
            except ValueError:
                raised = True

        assert raised, "forged state must raise, not silently resolve a user_id"
        httpx_post.assert_not_called()

    async def test_legitimate_round_trip_still_works(self):
        from integrations.hubspot.auth import HubSpotAuthManager

        with patch("integrations.hubspot.auth._get_client_id", return_value="id123"):
            manager = HubSpotAuthManager()
            _, state = manager.create_authorization_url("real-user-456")

        class _FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "access_token": "tok", "refresh_token": "ref", "expires_in": 3600,
                }

        fake_post = AsyncMock(return_value=_FakeResponse())
        with (
            patch("integrations.hubspot.auth._get_client_id", return_value="id123"),
            patch("integrations.hubspot.auth._get_client_secret", return_value="secret"),
            patch("httpx.AsyncClient") as mock_client_cls,
        ):
            mock_client_cls.return_value.__aenter__.return_value.post = fake_post
            user_id, credentials = await manager.exchange_code_for_credentials(
                "some-code", state
            )

        assert user_id == "real-user-456"
        assert credentials.access_token == "tok"
