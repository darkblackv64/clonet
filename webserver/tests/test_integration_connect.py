"""Tests for the agent-triggered integration-connect popup signal."""

import json
from types import SimpleNamespace

from agents.integration_connect_tool import request_integration_connect
from routers.chat import _collect_integration_connect_requests
from routers.chat import _parse_integration_connect_payload


class TestRequestIntegrationConnectTool:
    def test_valid_provider_returns_requested_status(self):
        raw = request_integration_connect.func("gmail")
        assert json.loads(raw) == {"status": "integration_connect_requested", "provider": "gmail"}

    def test_normalizes_case_and_whitespace(self):
        raw = request_integration_connect.func("  HubSpot  ")
        assert json.loads(raw)["provider"] == "hubspot"

    def test_unknown_provider_returns_error(self):
        raw = request_integration_connect.func("stripe")
        parsed = json.loads(raw)
        assert parsed["status"] == "error"
        assert "stripe" in parsed["error"]

    def test_garbage_provider_returns_error(self):
        raw = request_integration_connect.func("not_a_real_provider")
        assert json.loads(raw)["status"] == "error"


class TestParseIntegrationConnectPayload:
    def test_parses_valid_json_string(self):
        raw = json.dumps({"status": "integration_connect_requested", "provider": "calendar"})
        assert _parse_integration_connect_payload(raw) == "calendar"

    def test_unwraps_message_like_object_with_content_attribute(self):
        msg = SimpleNamespace(content=json.dumps({
            "status": "integration_connect_requested", "provider": "notion",
        }))
        assert _parse_integration_connect_payload(msg) == "notion"

    def test_wrong_status_returns_none(self):
        raw = json.dumps({"status": "error", "provider": "gmail"})
        assert _parse_integration_connect_payload(raw) is None

    def test_non_json_string_returns_none(self):
        assert _parse_integration_connect_payload("not json at all") is None

    def test_non_string_non_object_returns_none(self):
        assert _parse_integration_connect_payload(12345) is None

    def test_missing_provider_key_returns_none(self):
        raw = json.dumps({"status": "integration_connect_requested"})
        assert _parse_integration_connect_payload(raw) is None


class TestCollectIntegrationConnectRequests:
    """Mechanics (collecting/deduping) only -- see test_integration_connect_gate.py
    for the deterministic legitimacy gate these all rely on (each case below
    passes a user_message that explicitly names the provider, so the gate
    always allows it here)."""

    def _tool_message(self, name: str, content: str):
        return SimpleNamespace(name=name, content=content)

    def test_collects_provider_from_matching_tool_messages(self):
        messages = [
            self._tool_message("gmail_send_email", "irrelevant"),
            self._tool_message(
                "request_integration_connect",
                json.dumps({"status": "integration_connect_requested", "provider": "slack"}),
            ),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(messages, user_message="connect slack please")
        assert legitimate == ["slack"]
        assert suppressed == []

    def test_deduplicates_repeated_providers_preserving_first_order(self):
        payload = json.dumps({"status": "integration_connect_requested", "provider": "gmail"})
        messages = [
            self._tool_message("request_integration_connect", payload),
            self._tool_message("request_integration_connect", payload),
        ]
        legitimate, suppressed = _collect_integration_connect_requests(messages, user_message="connect my gmail")
        assert legitimate == ["gmail"]
        assert suppressed == []

    def test_ignores_non_matching_tool_names(self):
        messages = [self._tool_message("hubspot_search_contacts", "{}")]
        legitimate, suppressed = _collect_integration_connect_requests(messages, user_message="find contacts in hubspot")
        assert legitimate == []
        assert suppressed == []

    def test_empty_messages_returns_empty_list(self):
        assert _collect_integration_connect_requests([], user_message="anything") == ([], [])
