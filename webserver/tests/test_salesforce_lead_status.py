"""Regression tests for two Salesforce lead-status bugs found via live QA
against a real org:

1. create_lead hardcoded a default Status ('Open - Not Contacted') that
   isn't a valid value in a customized picklist. Salesforce accepted it
   as free text instead of rejecting it, so leads created without an
   explicit status became invisible to any view/report filtered on the
   org's real picklist values. Fixed by omitting Status from the create
   payload entirely when not provided, letting Salesforce apply this
   org's own configured default.
2. search_leads had no status filter at all (asymmetric with
   search_opportunities's stage filter), so "how many leads are New"
   was unanswerable without fetching everything. Added a status param.
"""

import json
from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.salesforce.service import SalesforceService
from integrations.salesforce.tools import salesforce_create_lead
from integrations.salesforce.tools import salesforce_search_leads


class TestCreateLeadOmitsStatusWhenNotProvided:
    async def test_status_not_sent_when_omitted(self):
        service = SalesforceService(user_id='u1')
        sent_data = {}

        async def fake_make_request(method, endpoint, data=None, params=None):
            if method == 'POST':
                sent_data.update(data)
                return {'id': '00Q000000000001AAA'}
            return {'Id': '00Q000000000001AAA', 'FirstName': 'A', 'LastName': 'B'}

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.create_lead(first_name='A', last_name='B', company='Acme')

        assert 'Status' not in sent_data

    async def test_status_sent_when_explicitly_provided(self):
        service = SalesforceService(user_id='u1')
        sent_data = {}

        async def fake_make_request(method, endpoint, data=None, params=None):
            if method == 'POST':
                sent_data.update(data)
                return {'id': '00Q000000000001AAA'}
            return {'Id': '00Q000000000001AAA', 'FirstName': 'A', 'LastName': 'B', 'Status': 'Qualified'}

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.create_lead(first_name='A', last_name='B', company='Acme', status='Qualified')

        assert sent_data['Status'] == 'Qualified'

    def test_tool_passes_status_through_when_given(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = SalesforceService(user_id='u1')
            captured = {}

            async def fake_create_lead(**kwargs):
                captured.update(kwargs)
                from integrations.salesforce.service import LeadResponse
                return LeadResponse(id='00Q1', first_name='A', last_name='B', status=kwargs.get('status'))

            fake_service.create_lead = fake_create_lead
            with patch("integrations.salesforce.tools._get_service", return_value=fake_service):
                salesforce_create_lead.func(
                    first_name="A", last_name="B", company="Acme", status="Qualified",
                )
        assert captured["status"] == "Qualified"

    def test_tool_omits_status_when_not_given(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = SalesforceService(user_id='u1')
            captured = {}

            async def fake_create_lead(**kwargs):
                captured.update(kwargs)
                from integrations.salesforce.service import LeadResponse
                return LeadResponse(id='00Q1', first_name='A', last_name='B', status=None)

            fake_service.create_lead = fake_create_lead
            with patch("integrations.salesforce.tools._get_service", return_value=fake_service):
                salesforce_create_lead.func(first_name="A", last_name="B", company="Acme")
        assert captured["status"] is None


class TestSearchLeadsStatusFilter:
    async def test_service_adds_status_condition_to_soql(self):
        service = SalesforceService(user_id='u1')
        mock_request = AsyncMock(return_value={'totalSize': 0, 'records': []})
        with patch.object(service, '_make_request', mock_request):
            await service.search_leads('', max_results=10, status='New')
        soql = mock_request.call_args.kwargs['params']['q']
        assert "Status = 'New'" in soql

    async def test_service_omits_status_condition_when_not_given(self):
        service = SalesforceService(user_id='u1')
        mock_request = AsyncMock(return_value={'totalSize': 0, 'records': []})
        with patch.object(service, '_make_request', mock_request):
            await service.search_leads('', max_results=10)
        soql = mock_request.call_args.kwargs['params']['q']
        assert 'Status' not in soql.split('WHERE')[-1]

    def test_tool_reports_status_filter_in_output(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = SalesforceService(user_id='u1')

            async def fake_search_leads(query, max_results, status=None):
                from integrations.salesforce.service import LeadResponse
                assert status == 'New'
                return [LeadResponse(id='00Q1', first_name='A', last_name='B', status='New')], 4

            fake_service.search_leads = fake_search_leads
            with patch("integrations.salesforce.tools._get_service", return_value=fake_service):
                raw = salesforce_search_leads.func(query="", max_results=10, status="New")
        parsed = json.loads(raw)
        assert parsed["status_filter"] == "New"
        assert parsed["total_matches_in_salesforce"] == 4
