"""Tests for Salesforce Opportunity IsClosed/IsWon propagation.

Unlike HubSpot's customizable dealstage, Salesforce's `IsClosed`/`IsWon` are
platform-computed booleans tied to each stage's "Closed"/"Won" checkboxes
(set in Setup, including for custom stages) -- a reliable, universal
"is this opportunity already closed" signal that search_opportunities and
get_opportunity previously discarded by never selecting the fields at all.
Built to answer "is a deal we wanted to close already closed in Salesforce".
"""

from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.salesforce.service import SalesforceService


def _query_response(records: list[dict]) -> dict:
    return {'totalSize': len(records), 'done': True, 'records': records}


class TestSearchOpportunitiesIncludesClosedFields:
    async def test_closed_won_opportunity_is_flagged(self):
        service = SalesforceService(user_id='u1')
        response = _query_response([{
            'Id': '006000000000001', 'Name': 'Big Deal', 'StageName': 'Closed Won',
            'IsClosed': True, 'IsWon': True,
        }])
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            opps, _ = await service.search_opportunities('', '', max_results=10)
        assert opps[0].is_closed is True
        assert opps[0].is_won is True

    async def test_closed_lost_opportunity_is_flagged_as_closed_not_won(self):
        service = SalesforceService(user_id='u1')
        response = _query_response([{
            'Id': '006000000000002', 'Name': 'Dead Deal', 'StageName': 'Closed Lost',
            'IsClosed': True, 'IsWon': False,
        }])
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            opps, _ = await service.search_opportunities('', '', max_results=10)
        assert opps[0].is_closed is True
        assert opps[0].is_won is False

    async def test_open_opportunity_is_not_closed(self):
        service = SalesforceService(user_id='u1')
        response = _query_response([{
            'Id': '006000000000003', 'Name': 'Open Deal', 'StageName': 'Prospecting',
            'IsClosed': False, 'IsWon': False,
        }])
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            opps, _ = await service.search_opportunities('', '', max_results=10)
        assert opps[0].is_closed is False

    async def test_select_clause_requests_the_closed_fields(self):
        service = SalesforceService(user_id='u1')
        response = _query_response([])
        with patch.object(service, '_make_request', AsyncMock(return_value=response)) as mock_request:
            await service.search_opportunities('', '', max_results=10)
        _, kwargs = mock_request.call_args
        soql = kwargs['params']['q']
        assert 'IsClosed' in soql
        assert 'IsWon' in soql


class TestGetOpportunityIncludesClosedFields:
    async def test_single_opportunity_fetch_includes_closed_fields(self):
        service = SalesforceService(user_id='u1')
        record = {
            'Id': '006000000000004', 'Name': 'Big Deal', 'StageName': 'Closed Won',
            'IsClosed': True, 'IsWon': True,
        }
        with patch.object(service, '_make_request', AsyncMock(return_value=record)):
            opp = await service.get_opportunity('006000000000004')
        assert opp.is_closed is True
        assert opp.is_won is True
