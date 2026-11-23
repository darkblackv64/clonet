"""A revoked/expired token must surface as "<Provider> not connected" on every integration.

The chat opens the connect popup (and resumes the request afterwards) only
when a tool result contains "not connected" -- see
`routers/chat.py::_detect_not_connected_providers`. Each integration used to
leak its own opaque error for a dead token instead.
"""

import asyncio
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import httpx
import pytest

from integrations.hubspot.service import HubSpotAPIError
from integrations.hubspot.service import HubSpotService
from integrations.notion.service import NotionAPIError
from integrations.notion.service import NotionService
from integrations.salesforce.service import SalesforceAPIError
from integrations.salesforce.service import SalesforceService
from integrations.slack.service import SlackAPIError
from integrations.slack.service import SlackService


def _response(status, body=None):
    request = httpx.Request("GET", "https://example.test")
    return httpx.Response(status, json=body or {}, request=request)


def _client_returning(response):
    client = MagicMock()
    client.request = AsyncMock(return_value=response)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


@pytest.mark.parametrize("module,service_cls,error_cls,label", [
    ("hubspot", HubSpotService, HubSpotAPIError, "HubSpot"),
    ("salesforce", SalesforceService, SalesforceAPIError, "Salesforce"),
])
def test_crm_401_with_dead_refresh_token_reads_as_not_connected(module, service_cls, error_cls, label):
    creds = MagicMock(access_token="a", token_type="Bearer", instance_url="https://x.test")
    state = {"refreshed": False}

    async def dead_refresh(_user_id):
        state["refreshed"] = True  # the failed refresh revokes the stored creds
        return None

    manager = MagicMock()
    manager.refresh_credentials = dead_refresh
    service = service_cls("u1")
    with (
        patch.object(service, "_get_credentials", side_effect=lambda: None if state["refreshed"] else creds),
        patch(f"integrations.{module}.service.{module}_auth_manager", manager),
        patch("httpx.AsyncClient", return_value=_client_returning(_response(401))),
    ):
        with pytest.raises(error_cls) as exc:
            asyncio.run(service._make_request("GET", "/x"))
    assert f"{label} not connected" in exc.value.message


def test_slack_revoked_token_reads_as_not_connected():
    service = SlackService("u1")
    creds = MagicMock(user_token="xoxp", bot_token="xoxb")
    manager = MagicMock()
    manager.get_credentials.return_value = creds
    with (
        patch("integrations.slack.service.slack_auth_manager", manager),
        patch("httpx.AsyncClient", return_value=_client_returning(_response(200, {"ok": False, "error": "token_revoked"}))),
    ):
        with pytest.raises(SlackAPIError) as exc:
            asyncio.run(service._make_request("GET", "auth.test"))
    assert "Slack not connected" in exc.value.message
    manager.revoke_credentials.assert_called_once_with("u1")


def test_slack_ordinary_error_is_not_treated_as_disconnect():
    service = SlackService("u1")
    manager = MagicMock()
    manager.get_credentials.return_value = MagicMock(user_token="xoxp")
    with (
        patch("integrations.slack.service.slack_auth_manager", manager),
        patch("httpx.AsyncClient", return_value=_client_returning(_response(200, {"ok": False, "error": "channel_not_found"}))),
    ):
        with pytest.raises(SlackAPIError) as exc:
            asyncio.run(service._make_request("GET", "conversations.info"))
    assert "not connected" not in exc.value.message
    manager.revoke_credentials.assert_not_called()


def test_notion_401_reads_as_not_connected():
    service = NotionService(MagicMock(access_token="t"), "u1")
    service._client = MagicMock()
    service._client.request = AsyncMock(return_value=_response(401, {"message": "API token is invalid."}))
    with patch("integrations.notion.service.notion_auth_manager") as manager:
        with pytest.raises(NotionAPIError) as exc:
            asyncio.run(service._make_request("GET", "/search"))
    assert "Notion not connected" in str(exc.value)
    manager.revoke_credentials.assert_called_once_with("u1")
