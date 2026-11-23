"""Tests for the Notion create_database/update_database capability gap,
fixed on request after the live QA pass found no database-level write
existed at all (only items inside an already-existing database)."""

import json
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

from integrations.notion.service import NotionDatabase
from integrations.notion.service import NotionService
from integrations.notion.tools import notion_create_database
from integrations.notion.tools import notion_update_database
from services import crm_executors


def _fake_credentials():
    creds = MagicMock()
    creds.access_token = 'secret'
    return creds


def _fake_database(**overrides):
    defaults = dict(
        id='db1', created_time='t', last_edited_time='t', title=[{'plain_text': 'Sales'}],
        description=[], properties={'Name': {'type': 'title'}}, parent={}, url='u', archived=False,
    )
    defaults.update(overrides)
    return NotionDatabase(**defaults)


class TestServiceCreateDatabase:
    async def test_sends_flat_properties_in_create_body(self):
        service = NotionService(_fake_credentials())
        sent = {}

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            if endpoint == '/databases' and method == 'POST':
                sent.update(json_data)
                return {'id': 'db1'}
            if endpoint == '/databases/db1':
                return {
                    'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
                    'title': [{'plain_text': 'Sales'}], 'description': [], 'parent': {},
                    'url': 'u', 'archived': False, 'properties': {'Name': {'type': 'title'}},
                }
            raise AssertionError(f'unexpected {method} {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            db = await service.create_database(
                parent_page_id='page1', title='Sales', properties={'Name': {'title': {}}},
            )

        assert sent['parent'] == {'type': 'page_id', 'page_id': 'page1'}
        assert sent['properties'] == {'Name': {'title': {}}}
        assert db.id == 'db1'

    async def test_non_title_properties_get_a_follow_up_patch_to_the_data_source(self):
        """POST /databases silently keeps only the title-type property and
        drops every other one from the create body -- confirmed live: a
        create request with Name (title) + Status (select) produced a
        database with just Name. Every non-title property needs a
        follow-up patch to the data source regardless of what the create
        body said."""
        service = NotionService(_fake_credentials())
        calls = []

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            calls.append((method, endpoint, json_data))
            if endpoint == '/databases' and method == 'POST':
                return {'id': 'db1', 'data_sources': [{'id': 'ds1', 'name': 'Sales'}]}
            if endpoint == '/data_sources/ds1' and method == 'PATCH':
                return {}
            if endpoint == '/databases/db1' and method == 'GET':
                return {
                    'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
                    'title': [], 'description': [], 'parent': {}, 'url': 'u',
                    'archived': False, 'properties': {},
                    'data_sources': [{'id': 'ds1', 'name': 'Sales'}],
                }
            if endpoint == '/data_sources/ds1' and method == 'GET':
                return {'properties': {'Name': {'type': 'title'}, 'Status': {'type': 'select'}}}
            raise AssertionError(f'unexpected {method} {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            db = await service.create_database(
                parent_page_id='page1', title='Sales',
                properties={'Name': {'title': {}}, 'Status': {'select': {'options': []}}},
            )

        patch_calls = [c for c in calls if c[0] == 'PATCH' and c[1] == '/data_sources/ds1']
        assert len(patch_calls) == 1
        assert patch_calls[0][2] == {'properties': {'Status': {'select': {'options': []}}}}
        assert 'Status' in db.properties

    async def test_title_only_properties_skip_the_follow_up_patch(self):
        service = NotionService(_fake_credentials())
        calls = []

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            calls.append((method, endpoint, json_data))
            if endpoint == '/databases' and method == 'POST':
                return {'id': 'db1', 'data_sources': [{'id': 'ds1', 'name': 'Sales'}]}
            if endpoint == '/databases/db1' and method == 'GET':
                return {
                    'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
                    'title': [], 'description': [], 'parent': {}, 'url': 'u',
                    'archived': False, 'properties': {'Name': {'type': 'title'}},
                }
            raise AssertionError(f'unexpected {method} {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.create_database(
                parent_page_id='page1', title='Sales', properties={'Name': {'title': {}}},
            )

        assert not [c for c in calls if c[0] == 'PATCH']


class TestServiceUpdateDatabase:
    async def test_title_patches_the_database_object(self):
        service = NotionService(_fake_credentials())
        calls = []

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            calls.append((method, endpoint, json_data))
            if endpoint == '/databases/db1' and method == 'GET':
                return {
                    'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
                    'title': [], 'description': [], 'parent': {}, 'url': 'u',
                    'archived': False, 'properties': {'Name': {'type': 'title'}},
                }
            if endpoint == '/databases/db1' and method == 'PATCH':
                return {}
            raise AssertionError(f'unexpected {method} {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            await service.update_database('db1', title='Renamed')

        assert ('PATCH', '/databases/db1', {'title': [{'type': 'text', 'text': {'content': 'Renamed'}}]}) in calls

    async def test_properties_patch_targets_the_data_source_not_the_database(self):
        """PATCHing `properties` on /databases/{id} is a silent no-op under
        the current API version -- schema changes must go to
        /data_sources/{id} instead. Found via live testing."""
        service = NotionService(_fake_credentials())
        calls = []

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            calls.append((method, endpoint, json_data))
            if endpoint == '/databases/db1' and method == 'GET':
                return {
                    'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
                    'title': [], 'description': [], 'parent': {}, 'url': 'u',
                    'archived': False, 'properties': {},
                    'data_sources': [{'id': 'ds1', 'name': 'Sales'}],
                }
            if endpoint == '/data_sources/ds1' and method == 'PATCH':
                return {}
            if endpoint == '/data_sources/ds1' and method == 'GET':
                return {'properties': {'Name': {'type': 'title'}, 'Priority': {'type': 'number'}}}
            raise AssertionError(f'unexpected {method} {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            db = await service.update_database('db1', properties={'Priority': {'number': {}}})

        assert ('PATCH', '/data_sources/ds1', {'properties': {'Priority': {'number': {}}}}) in calls
        assert ('PATCH', '/databases/db1', {'properties': {'Priority': {'number': {}}}}) not in calls
        assert 'Priority' in db.properties


class TestToolsCreateUpdateDatabase:
    def test_create_database_tool_returns_created_database(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.create_database = AsyncMock(return_value=_fake_database())
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                raw = notion_create_database.func(
                    parent_page_id="page1", title="Sales",
                    properties=json.dumps({"Name": {"title": {}}}),
                )
        parsed = json.loads(raw)
        assert parsed["status"] == "success"
        assert parsed["database"]["id"] == "db1"

    def test_create_database_tool_rejects_invalid_json(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            raw = notion_create_database.func(
                parent_page_id="page1", title="Sales", properties="{not json",
            )
        assert raw.startswith("Error:")

    def test_update_database_tool_requires_at_least_one_change(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            raw = notion_update_database.func(database_id="db1")
        assert raw.startswith("Error: No changes provided")

    def test_update_database_tool_returns_updated_database(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.update_database = AsyncMock(return_value=_fake_database(title=[{'plain_text': 'Renamed'}]))
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                raw = notion_update_database.func(database_id="db1", title="Renamed")
        parsed = json.loads(raw)
        assert parsed["status"] == "success"


class TestCrmExecutorsRegistration:
    def test_new_actions_are_registered(self):
        assert crm_executors.is_supported('notion', 'create_database')
        assert crm_executors.is_supported('notion', 'update_database')
