"""Regression tests for the HubSpot search "total" pagination bug.

`search_contacts`/`search_deals`/`search_companies` used to report
`len(results)` (how many fit on this page, capped by max_results) as
`total_results` -- a field name that strongly implies the real total match
count. With a default max_results of 10 and 56 real contacts, the agent
would confidently (and wrongly) report "you have 10 contacts" when asked
a "how many" question with no explicit higher limit. Found via live QA
testing; fixed by propagating HubSpot's own `total` from the search
response instead of discarding it.
"""

import json
from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.hubspot.service import HubSpotService
from integrations.hubspot.tools import hubspot_search_companies
from integrations.hubspot.tools import hubspot_search_contacts
from integrations.hubspot.tools import hubspot_search_deals


def _search_response(total: int, result_count: int, properties: dict) -> dict:
    return {
        'total': total,
        'results': [
            {'id': str(1000 + i), 'properties': dict(properties)}
            for i in range(result_count)
        ],
    }


class TestHubSpotServiceSearchContacts:
    async def test_returns_real_total_separately_from_page_size(self):
        service = HubSpotService(user_id='u1')
        response = _search_response(56, 10, {'email': 'a@acme.com', 'firstname': 'A'})
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            contacts, total = await service.search_contacts('', max_results=10)
        assert len(contacts) == 10
        assert total == 56

    async def test_falls_back_to_result_count_when_api_omits_total(self):
        service = HubSpotService(user_id='u1')
        response = {'results': [{'id': '1', 'properties': {'email': 'a@acme.com'}}]}
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            contacts, total = await service.search_contacts('', max_results=10)
        assert total == 1


class TestHubSpotServiceSearchDealsAndCompanies:
    async def test_search_deals_returns_real_total(self):
        service = HubSpotService(user_id='u1')
        response = _search_response(32, 10, {'dealname': 'Big Deal', 'dealstage': 'qualifiedtobuy'})
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            deals, total = await service.search_deals('', '', max_results=10)
        assert len(deals) == 10
        assert total == 32

    async def test_search_companies_returns_real_total(self):
        service = HubSpotService(user_id='u1')
        response = _search_response(17, 5, {'name': 'Acme'})
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            companies, total = await service.search_companies('', max_results=5)
        assert len(companies) == 5
        assert total == 17


class TestToolsReportRealTotal:
    """The exact bug: asking "how many" with the tool's default max_results
    (10) against more real records used to silently undercount."""

    def test_hubspot_search_contacts_reports_truncation(self):
        with patch(
            "integrations.hubspot.tools.hubspot_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch(
                "integrations.hubspot.tools._get_service",
                return_value=_fake_service_for(
                    "search_contacts",
                    _search_response(56, 10, {'email': 'a@acme.com', 'firstname': 'A', 'lastname': 'B'}),
                ),
            ):
                raw = hubspot_search_contacts.func(query="", max_results=10)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_hubspot"] == 56
        assert parsed["returned_count"] == 10
        assert parsed["truncated"] is True

    def test_hubspot_search_deals_reports_truncation(self):
        with patch(
            "integrations.hubspot.tools.hubspot_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch(
                "integrations.hubspot.tools._get_service",
                return_value=_fake_service_for(
                    "search_deals",
                    _search_response(32, 10, {'dealname': 'Deal', 'dealstage': 'qualifiedtobuy'}),
                ),
            ):
                raw = hubspot_search_deals.func(query="", max_results=10)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_hubspot"] == 32
        assert parsed["truncated"] is True

    def test_hubspot_search_companies_not_truncated_when_all_fit(self):
        with patch(
            "integrations.hubspot.tools.hubspot_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch(
                "integrations.hubspot.tools._get_service",
                return_value=_fake_service_for(
                    "search_companies",
                    _search_response(3, 3, {'name': 'Acme'}),
                ),
            ):
                raw = hubspot_search_companies.func(query="acme", max_results=10)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_hubspot"] == 3
        assert parsed["returned_count"] == 3
        assert parsed["truncated"] is False


def _fake_service_for(method_name: str, response: dict):
    """A HubSpotService whose `_make_request` is mocked so the real
    `search_*` method (unmocked) runs its real parsing/total logic."""
    service = HubSpotService(user_id="u1")
    service._make_request = AsyncMock(return_value=response)
    return service
