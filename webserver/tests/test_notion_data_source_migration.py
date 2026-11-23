"""Regression tests for Notion's 2025-09-03 API "data source" migration.

As of that API version, a database's property schema and rows live on
its data source(s), not the database object itself:
- GET /databases/{id} always returns an empty `properties` dict now.
- POST /databases/{id}/query was removed outright -- confirmed live
  against a real workspace: "Invalid request URL", not a graceful
  deprecation. Rows must be queried via
  POST /data_sources/{data_source_id}/query instead.
- Search results can include a new "data_source" object type alongside
  "page" and "database", with its own `title` field (same shape as a
  database's).
- A page that is a row inside a database has its title-type property
  under a KEY THAT VARIES per database (often "Name", not literally
  "title") -- only a page outside any database has a property actually
  called "title".

Page creation under the old `{"database_id": ...}` parent shape was
confirmed still backward-compatible live, so create_page/
create_database_item/update_page/update_database_item needed no changes.
"""

import json
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

from integrations.notion.service import NotionAPIError
from integrations.notion.service import NotionService
from integrations.notion.tools import notion_search


def _fake_credentials():
    creds = MagicMock()
    creds.access_token = 'secret'
    return creds


class TestGetDatabasePopulatesPropertiesFromDataSource:
    async def test_falls_back_to_data_source_when_properties_empty(self):
        service = NotionService(_fake_credentials())
        database_response = {
            'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
            'title': [], 'description': [], 'parent': {}, 'url': 'u',
            'properties': {},
            'data_sources': [{'id': 'ds1', 'name': 'Primary'}],
        }
        data_source_response = {'properties': {'Name': {'type': 'title'}, 'Status': {'type': 'select'}}}

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            if endpoint == '/databases/db1':
                return database_response
            if endpoint == '/data_sources/ds1':
                return data_source_response
            raise AssertionError(f'unexpected endpoint {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            db = await service.get_database('db1')

        assert set(db.properties.keys()) == {'Name', 'Status'}

    async def test_no_extra_call_when_properties_already_present(self):
        service = NotionService(_fake_credentials())
        database_response = {
            'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
            'title': [], 'description': [], 'parent': {}, 'url': 'u',
            'properties': {'Already': {'type': 'rich_text'}},
        }
        mock_request = AsyncMock(return_value=database_response)
        with patch.object(service, '_make_request', mock_request):
            db = await service.get_database('db1')

        assert list(db.properties.keys()) == ['Already']
        mock_request.assert_called_once()


class TestQueryDatabaseUsesDataSourceEndpoint:
    async def test_queries_data_sources_endpoint_not_databases_endpoint(self):
        service = NotionService(_fake_credentials())
        database_response = {'id': 'db1', 'data_sources': [{'id': 'ds1', 'name': 'Primary'}]}
        query_response = {'results': [{'id': 'row1'}]}
        calls = []

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            calls.append((method, endpoint))
            if endpoint == '/databases/db1':
                return database_response
            if endpoint == '/data_sources/ds1/query':
                return query_response
            raise AssertionError(f'unexpected endpoint {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            results, has_more = await service.query_database('db1', page_size=5)

        assert results == [{'id': 'row1'}]
        assert has_more is False
        assert ('POST', '/data_sources/ds1/query') in calls
        assert ('POST', '/databases/db1/query') not in calls

    async def test_raises_clear_error_when_database_has_no_data_sources(self):
        service = NotionService(_fake_credentials())
        with patch.object(service, '_make_request', AsyncMock(return_value={'id': 'db1', 'data_sources': []})):
            try:
                await service.query_database('db1')
                assert False, 'expected NotionAPIError'
            except NotionAPIError:
                pass


class TestDatabaseToolsAcceptEitherIdKind:
    """notion_search now returns a data_source id for what looks like a
    "database" result -- an agent naturally passes that straight into
    notion_read_database / notion_create_database_item, which historically
    only accepted a database id. Found via live QA: this produced "Could
    not find database with ID: X", which the agent then misdiagnosed as a
    permissions/sharing problem instead of the real cause (wrong ID kind).
    """

    async def test_get_database_falls_back_to_treating_id_as_a_data_source(self):
        service = NotionService(_fake_credentials())
        data_source_response = {
            'id': 'ds1', 'parent': {'type': 'database_id', 'database_id': 'db1'},
            'properties': {'Name': {'type': 'title'}},
        }
        database_response = {
            'id': 'db1', 'created_time': 't', 'last_edited_time': 't',
            'title': [], 'description': [], 'parent': {}, 'url': 'u',
            'properties': {},
            'data_sources': [{'id': 'ds1', 'name': 'Primary'}],
        }

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            if endpoint == '/databases/ds1':
                raise NotionAPIError('Could not find database with ID: ds1')
            if endpoint == '/data_sources/ds1':
                return data_source_response
            if endpoint == '/databases/db1':
                return database_response
            raise AssertionError(f'unexpected endpoint {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            db = await service.get_database('ds1')

        assert db.id == 'db1'

    async def test_query_database_falls_back_to_treating_id_as_a_data_source(self):
        service = NotionService(_fake_credentials())

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            if endpoint == '/databases/ds1':
                raise NotionAPIError('Could not find database with ID: ds1')
            if endpoint == '/data_sources/ds1':
                return {'id': 'ds1', 'parent': {'type': 'database_id', 'database_id': 'db1'}}
            if endpoint == '/databases/db1':
                return {'id': 'db1', 'data_sources': [{'id': 'ds1', 'name': 'X'}]}
            if endpoint == '/data_sources/ds1/query':
                return {'results': [{'id': 'row1'}]}
            raise AssertionError(f'unexpected endpoint {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            results, _ = await service.query_database('ds1')

        assert results == [{'id': 'row1'}]

    async def test_resolve_database_id_used_before_creating_an_item(self):
        service = NotionService(_fake_credentials())

        async def fake_make_request(method, endpoint, params=None, json_data=None):
            if endpoint == '/databases/ds1':
                raise NotionAPIError('Could not find database with ID: ds1')
            if endpoint == '/data_sources/ds1':
                return {'id': 'ds1', 'parent': {'type': 'database_id', 'database_id': 'db1'}}
            if endpoint == '/databases/db1':
                return {'id': 'db1'}
            raise AssertionError(f'unexpected endpoint {endpoint}')

        with patch.object(service, '_make_request', side_effect=fake_make_request):
            resolved = await service.resolve_database_id('ds1')

        assert resolved == 'db1'

    def test_create_database_item_tool_resolves_data_source_id_first(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.resolve_database_id = AsyncMock(return_value='db1')
            created_page = MagicMock(id='page1', url='u', created_time='t')
            fake_service.create_page = AsyncMock(return_value=created_page)
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                from integrations.notion.tools import notion_create_database_item
                raw = notion_create_database_item.func(
                    database_id="ds1", properties=json.dumps({"Name": {"title": []}}),
                )
        parsed = json.loads(raw)
        assert parsed["status"] == "success"
        # The resolved database id (not the raw data-source id) must be
        # what create_page actually receives as the parent.
        fake_service.create_page.assert_awaited_once()
        _, kwargs = fake_service.create_page.call_args
        assert kwargs["parent"] == {"database_id": "db1"}


class TestNotionSearchFilterTypeTranslation:
    """Notion's search API renamed the "database" filter value to
    "data_source" under API version 2025-09-03 -- "database" is rejected
    outright now. Found via live QA."""

    def test_database_filter_is_translated_to_data_source(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.search = AsyncMock(return_value=MagicMock(results=[], has_more=False))
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                notion_search.func(query="", filter_type="database")
        fake_service.search.assert_awaited_once()
        _, kwargs = fake_service.search.call_args
        assert kwargs["filter_type"] == "data_source"

    def test_page_filter_passes_through_unchanged(self):
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.search = AsyncMock(return_value=MagicMock(results=[], has_more=False))
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                notion_search.func(query="", filter_type="page")
        _, kwargs = fake_service.search.call_args
        assert kwargs["filter_type"] == "page"


class TestNotionSearchTitleExtraction:
    """Before the fix, every database-row page showed as "Untitled" (title
    key varies per database, e.g. "Name") and every data_source showed as
    "Unknown" -- confirmed live against a real workspace."""

    def _run_search(self, results, has_more=False):
        fake_result = MagicMock(results=results, has_more=has_more)
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            with patch("integrations.notion.tools.get_notion_service") as mock_get_service:
                fake_service = MagicMock()
                fake_service.search = AsyncMock(return_value=fake_result)
                mock_get_service.return_value = fake_service
                raw = notion_search.func(query="")
        return json.loads(raw)

    def test_database_row_page_title_found_by_scanning_property_types(self):
        page = {
            'object': 'page',
            'id': 'p1',
            'properties': {
                'Tags': {'type': 'multi_select'},
                'Name': {'type': 'title', 'title': [{'plain_text': 'Hawaii Vacation'}]},
            },
        }
        parsed = self._run_search([page])
        assert parsed['results'][0]['title'] == 'Hawaii Vacation'

    def test_top_level_page_still_works_with_literal_title_key(self):
        page = {
            'object': 'page',
            'id': 'p2',
            'properties': {'title': {'type': 'title', 'title': [{'plain_text': 'Quick Note'}]}},
        }
        parsed = self._run_search([page])
        assert parsed['results'][0]['title'] == 'Quick Note'

    def test_genuinely_untitled_page_falls_back_to_untitled(self):
        page = {'object': 'page', 'id': 'p3', 'properties': {'title': {'type': 'title', 'title': []}}}
        parsed = self._run_search([page])
        assert parsed['results'][0]['title'] == 'Untitled'

    def test_data_source_object_gets_a_real_title_not_unknown(self):
        data_source = {
            'object': 'data_source', 'id': 'ds1',
            'title': [{'plain_text': 'Task List'}],
        }
        parsed = self._run_search([data_source])
        assert parsed['results'][0]['title'] == 'Task List'

    def test_database_object_still_works(self):
        database = {'object': 'database', 'id': 'db1', 'title': [{'plain_text': 'CRM'}]}
        parsed = self._run_search([database])
        assert parsed['results'][0]['title'] == 'CRM'


class TestReadDatabaseHonestAboutTruncation:
    """Notion's query API exposes no real total count (unlike HubSpot's
    `total` / Salesforce's `totalSize`) -- only has_more/next_cursor.
    notion_read_database used to label the returned page's length as
    `total_items`, so a 23-item database with the old default max_results
    (10) silently reported a wrong total (10) and a wrong summed value.
    Found via live QA against a real workspace."""

    def _fake_database(self):
        from integrations.notion.service import NotionDatabase
        return NotionDatabase(
            id='db1', created_time='t', last_edited_time='t', title=[{'plain_text': 'Sales'}],
            description=[], properties={'Name': {'type': 'title'}}, parent={}, url='u', archived=False,
        )

    def test_truncated_true_when_more_items_exist(self):
        from integrations.notion.tools import notion_read_database
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.get_database = AsyncMock(return_value=self._fake_database())
            fake_service.query_database = AsyncMock(return_value=([{'id': 'p1', 'properties': {}}], True))
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                raw = notion_read_database.func(database_id="db1", max_results=1)
        parsed = json.loads(raw)
        assert parsed["returned_count"] == 1
        assert parsed["truncated"] is True
        assert "total_items" not in parsed

    def test_truncated_false_when_all_items_fit(self):
        from integrations.notion.tools import notion_read_database
        with patch(
            "integrations.notion.tools.notion_auth_manager.is_authenticated",
            return_value=True,
        ):
            fake_service = MagicMock()
            fake_service.get_database = AsyncMock(return_value=self._fake_database())
            fake_service.query_database = AsyncMock(return_value=([{'id': 'p1', 'properties': {}}], False))
            with patch("integrations.notion.tools.get_notion_service", return_value=fake_service):
                raw = notion_read_database.func(database_id="db1", max_results=50)
        parsed = json.loads(raw)
        assert parsed["truncated"] is False
