"""Tests for the two Salesforce capability gaps found during live QA and
fixed on request: no create/update for Account, and no Contact object
support at all (only Lead/Opportunity/Account existed before)."""

import json
from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.salesforce.service import AccountResponse
from integrations.salesforce.service import ContactResponse
from integrations.salesforce.service import SalesforceService
from integrations.salesforce.tools import salesforce_create_account
from integrations.salesforce.tools import salesforce_create_contact
from integrations.salesforce.tools import salesforce_search_contacts
from integrations.salesforce.tools import salesforce_update_account
from integrations.salesforce.tools import salesforce_update_contact
from services import crm_executors


class TestServiceCreateAccount:
    async def test_create_account_sends_only_provided_fields(self):
        service = SalesforceService(user_id='u1')
        sent = {}

        async def fake_make_request(method, endpoint, data=None, params=None):
            if method == 'POST':
                sent.update(data)
                return {'id': '001000000000001AAA'}
            return {'Id': '001000000000001AAA', 'Name': 'Acme'}

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.create_account(name='Acme')

        assert sent == {'Name': 'Acme'}

    async def test_update_account_patches_and_refetches(self):
        service = SalesforceService(user_id='u1')
        calls = []

        async def fake_make_request(method, endpoint, data=None, params=None):
            calls.append((method, endpoint, data))
            if method == 'PATCH':
                return {}
            return {'Id': '001000000000001AAA', 'Name': 'Acme Renamed'}

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            account = await service.update_account('001000000000001AAA', {'Name': 'Acme Renamed'})

        assert account.name == 'Acme Renamed'
        assert calls[0] == ('PATCH', '/sobjects/Account/001000000000001AAA', {'Name': 'Acme Renamed'})


class TestServiceContactCrud:
    async def test_search_contacts_returns_real_total(self):
        service = SalesforceService(user_id='u1')
        response = {
            'totalSize': 7,
            'records': [
                {'Id': f'003{i}', 'FirstName': 'A', 'LastName': 'B', 'Email': 'a@acme.com'}
                for i in range(5)
            ],
        }
        with patch.object(service, '_make_request', AsyncMock(return_value=response)):
            contacts, total = await service.search_contacts('', max_results=5)
        assert len(contacts) == 5
        assert total == 7

    async def test_create_contact_requires_only_last_name(self):
        service = SalesforceService(user_id='u1')
        sent = {}

        async def fake_make_request(method, endpoint, data=None, params=None):
            if method == 'POST':
                sent.update(data)
                return {'id': '003000000000001AAA'}
            return {'Id': '003000000000001AAA', 'LastName': 'Doe'}

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.create_contact(last_name='Doe')

        assert sent == {'LastName': 'Doe'}

    async def test_create_contact_includes_optional_fields_when_given(self):
        service = SalesforceService(user_id='u1')
        sent = {}

        async def fake_make_request(method, endpoint, data=None, params=None):
            if method == 'POST':
                sent.update(data)
                return {'id': '003000000000001AAA'}
            return {'Id': '003000000000001AAA', 'LastName': 'Doe', 'AccountId': '001xyz'}

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.create_contact(last_name='Doe', first_name='John', account_id='001xyz')

        assert sent == {'LastName': 'Doe', 'FirstName': 'John', 'AccountId': '001xyz'}


class TestToolsReportRealTotalAndFields:
    def test_search_contacts_tool_reports_total(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = SalesforceService(user_id='u1')

            async def fake_search_contacts(query, max_results):
                return [ContactResponse(id='003x', first_name='A', last_name='B')], 9

            fake_service.search_contacts = fake_search_contacts
            with patch("integrations.salesforce.tools._get_service", return_value=fake_service):
                raw = salesforce_search_contacts.func(query="", max_results=1)
        parsed = json.loads(raw)
        assert parsed["total_matches_in_salesforce"] == 9
        assert parsed["truncated"] is True

    def test_create_account_tool_returns_created_account(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = SalesforceService(user_id='u1')

            async def fake_create_account(**kwargs):
                return AccountResponse(id='001x', name=kwargs['name'])

            fake_service.create_account = fake_create_account
            with patch("integrations.salesforce.tools._get_service", return_value=fake_service):
                raw = salesforce_create_account.func(name="Brightfield Analytics")
        parsed = json.loads(raw)
        assert parsed["status"] == "success"
        assert parsed["account"]["name"] == "Brightfield Analytics"

    def test_update_account_tool_requires_at_least_one_field(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            raw = salesforce_update_account.func(account_id="001x")
        assert raw.startswith("Error: No properties provided")

    def test_update_contact_tool_requires_at_least_one_field(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            raw = salesforce_update_contact.func(contact_id="003x")
        assert raw.startswith("Error: No properties provided")

    def test_create_contact_tool_returns_created_contact(self):
        with patch(
            "integrations.salesforce.tools.salesforce_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = SalesforceService(user_id='u1')

            async def fake_create_contact(**kwargs):
                return ContactResponse(id='003x', last_name=kwargs['last_name'])

            fake_service.create_contact = fake_create_contact
            with patch("integrations.salesforce.tools._get_service", return_value=fake_service):
                raw = salesforce_create_contact.func(last_name="Doe")
        parsed = json.loads(raw)
        assert parsed["status"] == "success"
        assert parsed["contact"]["last_name"] == "Doe"


class TestCrmExecutorsRegistration:
    """The propose/confirm/execute gate only works for actions registered
    in crm_executors -- a propose tool existing without this registration
    would mean 'confirm' silently does nothing useful."""

    def test_new_actions_are_registered(self):
        assert crm_executors.is_supported('salesforce', 'create_account')
        assert crm_executors.is_supported('salesforce', 'update_account')
        assert crm_executors.is_supported('salesforce', 'create_contact')
        assert crm_executors.is_supported('salesforce', 'update_contact')
