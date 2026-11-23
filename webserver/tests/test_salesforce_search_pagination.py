"""Regression tests for the Salesforce search "total" pagination bug.

Same bug class as the HubSpot one: search_leads/search_opportunities/
search_accounts baked `LIMIT {max_results}` directly into the SOQL text,
which caps Salesforce's own `totalSize` along with `records` -- a LIMIT
clause is a query-level restriction applied before totalSize is computed,
not just a page-size hint. Asking "how many leads do I have" with the
default max_results (10) against more real records silently undercounted.
Fixed by dropping the embedded LIMIT and slicing to max_results client-side,
reading the real totalSize instead.
"""

import json
from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.salesforce.service import SalesforceService
from integrations.salesforce.tools import salesforce_search_accounts
from integrations.salesforce.tools import salesforce_search_leads
from integrations.salesforce.tools import salesforce_search_opportunities


def _query_response(total_size: int, result_count: int, fields: dict) -> dict:
    return {
        'totalSize': total_size,
        'done': True,
        'records': [
            {'Id': f'00Q{i:06d}', **fields}
            for i in range(result_count)
        ],
    }


class TestSalesforceServiceSearchLeads:
    async def test_returns_real_total_separately_from_page_size(self):
        service = SalesforceService(user_id='u1')
        response = _query_response(
            56, 10, {'FirstName': 'A', 'LastName': 'B', 'Email': 'a@acme.com', 'Company': 'Acme'},
        )
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            leads, total = await service.search_leads('', max_results=10)
        assert len(leads) == 10
        assert total == 56

    async def test_no_limit_clause_is_sent_in_soql(self):
        service = SalesforceService(user_id='u1')
        response = _query_response(1, 1, {'FirstName': 'A', 'LastName': 'B', 'Company': 'Acme'})
        mock_request = AsyncMock(return_value=response)
        with patch.object(service, '_make_request', mock_request):
            await service.search_leads('', max_results=10)
        soql = mock_request.call_args.kwargs['params']['q']
        assert 'LIMIT' not in soql.upper()

    async def test_falls_back_to_result_count_when_api_omits_total_size(self):
        service = SalesforceService(user_id='u1')
        response = {'records': [{'Id': '1', 'FirstName': 'A', 'LastName': 'B', 'Company': 'Acme'}]}
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            leads, total = await service.search_leads('', max_results=10)
        assert total == 1


class TestSalesforceServiceSearchOpportunitiesAndAccounts:
    async def test_search_opportunities_returns_real_total(self):
        service = SalesforceService(user_id='u1')
        response = _query_response(32, 10, {'Name': 'Big Deal', 'StageName': 'Prospecting'})
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            opps, total = await service.search_opportunities('', '', max_results=10)
        assert len(opps) == 10
        assert total == 32

    async def test_unfiltered_search_omits_where_clause_entirely(self):
        """SOQL (unlike SQL) has no literal boolean condition -- a
        "WHERE 1=1" placeholder for "no filters" raises
        "unexpected token: '1'" against a real org. Pre-existing bug,
        found via a live unfiltered search."""
        service = SalesforceService(user_id='u1')
        response = _query_response(1, 1, {'Name': 'Deal', 'StageName': 'Prospecting'})
        mock_request = AsyncMock(return_value=response)
        with patch.object(service, '_make_request', mock_request):
            await service.search_opportunities('', '', max_results=10)
        soql = mock_request.call_args.kwargs['params']['q']
        assert '1=1' not in soql
        assert 'WHERE' not in soql.upper()

    async def test_filtered_search_still_applies_conditions(self):
        service = SalesforceService(user_id='u1')
        response = _query_response(1, 1, {'Name': 'Deal', 'StageName': 'Closed Won'})
        mock_request = AsyncMock(return_value=response)
        with patch.object(service, '_make_request', mock_request):
            await service.search_opportunities('Acme', 'Closed Won', max_results=10)
        soql = mock_request.call_args.kwargs['params']['q']
        assert "Name LIKE '%Acme%'" in soql
        assert "StageName = 'Closed Won'" in soql

    async def test_search_accounts_returns_real_total(self):
        service = SalesforceService(user_id='u1')
        response = _query_response(17, 5, {'Name': 'Acme'})
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            accounts, total = await service.search_accounts('', max_results=5)
        assert len(accounts) == 5
        assert total == 17


class TestToolsReportRealTotal:
    """The exact bug: asking "how many" with the tool's default max_results
    (10) against more real records used to silently undercount."""

    def test_salesforce_search_leads_reports_truncation(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch(
                "integrations.salesforce.tools._get_service",
                return_value=_fake_service_for(
                    "search_leads",
                    _query_response(56, 10, {'FirstName': 'A', 'LastName': 'B', 'Company': 'Acme'}),
                ),
            ):
                raw = salesforce_search_leads.func(query="", max_results=10)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_salesforce"] == 56
        assert parsed["returned_count"] == 10
        assert parsed["truncated"] is True

    def test_salesforce_search_opportunities_reports_truncation(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch(
                "integrations.salesforce.tools._get_service",
                return_value=_fake_service_for(
                    "search_opportunities",
                    _query_response(32, 10, {'Name': 'Deal', 'StageName': 'Prospecting'}),
                ),
            ):
                raw = salesforce_search_opportunities.func(query="", max_results=10)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_salesforce"] == 32
        assert parsed["truncated"] is True

    def test_salesforce_search_accounts_not_truncated_when_all_fit(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch(
                "integrations.salesforce.tools._get_service",
                return_value=_fake_service_for(
                    "search_accounts",
                    _query_response(3, 3, {'Name': 'Acme'}),
                ),
            ):
                raw = salesforce_search_accounts.func(query="acme", max_results=10)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_salesforce"] == 3
        assert parsed["returned_count"] == 3
        assert parsed["truncated"] is False


def _fake_service_for(method_name: str, response: dict):
    """A SalesforceService whose `_make_request` is mocked so the real
    `search_*` method (unmocked) runs its real parsing/total logic."""
    service = SalesforceService(user_id="u1")
    service._make_request = AsyncMock(return_value=response)
    return service
