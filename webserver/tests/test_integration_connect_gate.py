"""Tests for the deterministic backend gate on request_integration_connect.

Live testing found the model's own prompt-following for "never trigger this
speculatively" was unreliable -- identical input produced different
behavior run to run. These tests pin the backend-level gate that makes the
actual outcome (does a popup fire) deterministic regardless of model
variance.
"""

from unittest.mock import MagicMock

from routers.chat import _build_connect_suppression_note
from routers.chat import _collect_integration_connect_requests
from routers.chat import _detect_not_connected_providers
from routers.chat import _is_legitimate_connect_request
from routers.chat import _mentions_provider


def _tool_message(name: str, content: str):
    # MagicMock(name=...) is special-cased (sets the mock's repr, not a
    # `.name` attribute) -- set it explicitly afterward instead.
    msg = MagicMock(content=content)
    msg.name = name
    return msg


class TestMentionsProvider:
    def test_matches_case_insensitively(self):
        assert _mentions_provider("find Hassan in SALESFORCE", "salesforce") is True

    def test_no_match_returns_false(self):
        assert _mentions_provider("what's my pipeline look like", "salesforce") is False

    def test_drive_matches_either_alias(self):
        assert _mentions_provider("find it in my google drive", "drive") is True
        assert _mentions_provider("find it in drive", "drive") is True

    def test_unknown_provider_never_matches(self):
        assert _mentions_provider("anything at all", "not_a_real_provider") is False


class TestDetectNotConnectedProviders:
    """Only the FIRST real tool call of the turn counts -- see the
    docstring on `_detect_not_connected_providers` for the exact live-
    testing failure this guards against (HubSpot answers for real, then
    the agent tries Salesforce on its own and that genuine failure still
    shouldn't license the popup)."""

    def test_detects_provider_when_first_tool_fails(self):
        messages = [_tool_message("hubspot_search_contacts", "Error: HubSpot not connected. Please connect first.")]
        assert _detect_not_connected_providers(messages) == {"hubspot"}

    def test_ignores_a_second_tools_not_connected_error_after_first_tool_succeeded(self):
        """The exact 'Moonbase Alpha' mechanism: HubSpot answers for real
        (even an empty result counts as answered), then the agent tries
        Salesforce on its own initiative and gets a genuine failure --
        that must NOT license the popup, since it wasn't the user's ask."""
        messages = [
            _tool_message("hubspot_search_deals", "No deals found matching criteria."),
            _tool_message("salesforce_search_opportunities", "Error: Salesforce not connected."),
        ]
        assert _detect_not_connected_providers(messages) == set()

    def test_detects_provider_when_first_tool_fails_even_with_more_tools_after(self):
        messages = [
            _tool_message("gmail_search_emails", "Error: Gmail not connected."),
            _tool_message("salesforce_search_leads", "Error: Salesforce not connected."),
        ]
        assert _detect_not_connected_providers(messages) == {"gmail"}

    def test_ignores_messages_without_not_connected_phrase(self):
        messages = [_tool_message("hubspot_search_contacts", "Found 3 contacts.")]
        assert _detect_not_connected_providers(messages) == set()

    def test_skips_leading_ai_messages_with_no_name_to_find_the_first_real_tool(self):
        ai_msg = MagicMock(content="")
        ai_msg.name = None
        messages = [ai_msg, _tool_message("hubspot_search_contacts", "Error: HubSpot not connected.")]
        assert _detect_not_connected_providers(messages) == {"hubspot"}

    def test_unwraps_content_attribute(self):
        msg = MagicMock()
        msg.content = "Error: Notion not connected."
        assert _detect_not_connected_providers([msg]) == {"notion"}


class TestIsLegitimateConnectRequest:
    def test_allowed_when_user_explicitly_names_provider(self):
        assert _is_legitimate_connect_request(
            provider="salesforce", user_message="find Hassan in Salesforce",
            not_connected_providers=set(),
        ) is True

    def test_allowed_when_a_tool_call_reported_not_connected(self):
        assert _is_legitimate_connect_request(
            provider="hubspot", user_message="who's at Acme?",
            not_connected_providers={"hubspot"},
        ) is True

    def test_blocked_when_neither_condition_holds(self):
        """The exact bug found in live testing: 'Moonbase Alpha' doesn't
        exist anywhere, the user never said Salesforce, and no tool call
        reported Salesforce as unconnected -- the popup must not fire."""
        assert _is_legitimate_connect_request(
            provider="salesforce", user_message="what's the status of the 'Moonbase Alpha' deal?",
            not_connected_providers=set(),
        ) is False

    def test_blocked_for_a_different_providers_not_connected_error(self):
        # Gmail reported not connected this turn -- that's not evidence
        # Salesforce needs connecting too.
        assert _is_legitimate_connect_request(
            provider="salesforce", user_message="check my emails",
            not_connected_providers={"gmail"},
        ) is False


class TestCollectIntegrationConnectRequests:
    """Returns (legitimate_providers, suppressed_providers) -- the second
    element is what `_build_connect_suppression_note` corrects the
    response text with, since the model's own text has no idea a
    suppression happened (found via live testing: the model confidently
    claimed it "opened the connection popup" even when this function
    suppressed it)."""

    def test_legitimate_request_passes_through(self):
        messages = [
            _tool_message("salesforce_search_leads", "Error: Salesforce not connected."),
            _tool_message(
                "request_integration_connect",
                '{"status": "integration_connect_requested", "provider": "salesforce"}',
            ),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(messages, user_message="find Hassan")
        assert legitimate == ["salesforce"]
        assert suppressed == []

    def test_speculative_request_is_suppressed(self):
        """No prior not-connected error, no explicit mention -- the exact
        'Moonbase Alpha' failure mode."""
        messages = [
            _tool_message("hubspot_search_deals", "No deals found matching query."),
            _tool_message(
                "request_integration_connect",
                '{"status": "integration_connect_requested", "provider": "salesforce"}',
            ),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(
            messages, user_message="what's the status of the 'Moonbase Alpha' deal?",
        )
        assert legitimate == []
        assert suppressed == ["salesforce"]

    def test_explicit_mention_allows_it_even_without_a_prior_tool_error(self):
        messages = [
            _tool_message(
                "request_integration_connect",
                '{"status": "integration_connect_requested", "provider": "slack"}',
            ),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(messages, user_message="please connect slack")
        assert legitimate == ["slack"]
        assert suppressed == []

    def test_deduplicates_repeated_legitimate_requests(self):
        payload = '{"status": "integration_connect_requested", "provider": "hubspot"}'
        messages = [
            _tool_message("hubspot_search_contacts", "Error: HubSpot not connected."),
            _tool_message("request_integration_connect", payload),
            _tool_message("request_integration_connect", payload),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(messages, user_message="who's at Acme?")
        assert legitimate == ["hubspot"]
        assert suppressed == []

    def test_deduplicates_repeated_suppressed_requests_too(self):
        payload = '{"status": "integration_connect_requested", "provider": "salesforce"}'
        messages = [
            _tool_message("hubspot_search_deals", "No deals found."),
            _tool_message("request_integration_connect", payload),
            _tool_message("request_integration_connect", payload),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(
            messages, user_message="what's the status of the 'Moonbase Alpha' deal?",
        )
        assert legitimate == []
        assert suppressed == ["salesforce"]


class TestBuildConnectSuppressionNote:
    def test_single_provider_uses_singular_pronoun(self):
        note = _build_connect_suppression_note(["salesforce"])
        assert "Salesforce" in note
        assert "reconnect it" in note

    def test_multiple_providers_uses_plural_pronoun_and_lists_both(self):
        note = _build_connect_suppression_note(["salesforce", "hubspot"])
        assert "Salesforce" in note and "Hubspot" in note
        assert "reconnect them" in note
