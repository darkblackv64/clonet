from typing import Any
from typing import Optional

import httpx
from pydantic import BaseModel

from integrations.notion.auth import NOTION_API_VERSION
from integrations.notion.auth import NotionCredentials
from integrations.notion.auth import notion_auth_manager

NOTION_API_BASE = 'https://api.notion.com/v1'


class NotionPage(BaseModel):
    """Response model for a Notion page."""

    id: str
    created_time: str
    last_edited_time: str
    archived: bool
    url: str
    properties: dict[str, Any]
    parent: dict[str, Any]
    icon: Optional[dict[str, Any]] = None
    cover: Optional[dict[str, Any]] = None


class NotionDatabase(BaseModel):
    """Response model for a Notion database."""

    id: str
    created_time: str
    last_edited_time: str
    title: list[dict[str, Any]]
    description: list[dict[str, Any]]
    icon: Optional[dict[str, Any]] = None
    cover: Optional[dict[str, Any]] = None
    properties: dict[str, Any]
    parent: dict[str, Any]
    url: str
    archived: bool


class NotionBlock(BaseModel):
    """Response model for a Notion block."""

    id: str
    type: str
    created_time: str
    last_edited_time: str
    archived: bool
    has_children: bool
    content: dict[str, Any]


class NotionSearchResult(BaseModel):
    """Response model for Notion search."""

    results: list[dict[str, Any]]
    next_cursor: Optional[str] = None
    has_more: bool


class NotionAPIError(Exception):
    """Exception raised when Notion API calls fail."""

    pass


class NotionService:
    """Service for interacting with Notion API."""

    def __init__(self, credentials: NotionCredentials, user_id: str = 'default'):
        self.credentials = credentials
        self.user_id = user_id
        self._client = httpx.AsyncClient(
            base_url=NOTION_API_BASE,
            headers={
                'Authorization': f'Bearer {credentials.access_token}',
                'Notion-Version': NOTION_API_VERSION,
                'Content-Type': 'application/json',
            },
            timeout=30.0,
        )

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict] = None,
        json_data: Optional[dict] = None
    ) -> dict:
        """
        Make authenticated request to Notion API.
        Args:
            method: HTTP method
            endpoint: API endpoint path
            params: Query parameters
            json_data: Request body data as JSON
        Returns:
            API response as dict
        """
        try:
            response = await self._client.request(
                method=method,
                url=endpoint,
                params=params,
                json=json_data
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                # Token revoked: forget it so tools report "not connected" and
                # the chat offers the connect popup.
                notion_auth_manager.revoke_credentials(self.user_id)
                raise NotionAPIError(
                    'Notion not connected: access expired or was revoked, reconnect it'
                )
            error_data = e.response.json() if e.response.content else {}
            error_msg = error_data.get('message', str(e))
            raise NotionAPIError(f'Notion API error: {error_msg}')
        except httpx.HTTPError as e:
            raise NotionAPIError(f'Connection error: {str(e)}')
        return response.json()

    async def search(
        self,
        query: Optional[str] = None,
        filter_type: Optional[str] = None,
        sort_direction: str = 'descending',
        start_cursor: Optional[str] = None,
        page_size: int = 100
    ) -> NotionSearchResult:
        """
        Search for pages and databases in Notion.
        Args:
            query: Search query text
            filter_type: Filter by 'page' or 'database'
            sort_direction: Sort direction ('ascending' or 'descending')
            start_cursor: Pagination cursor
            page_size: Number of results per page (max 100)
        Returns:
            Search results with pages and databases
        """
        body = {
            'page_size': min(page_size, 100),
            'sort': {
                'direction': sort_direction,
                'timestamp': 'last_edited_time'
            }
        }
        if query:
            body['query'] = query
        if filter_type:
            body['filter'] = {'value': filter_type, 'property': 'object'}
        if start_cursor:
            body['start_cursor'] = start_cursor
        data = await self._make_request('POST', '/search', json_data=body)
        return NotionSearchResult(
            results=data.get('results', []),
            next_cursor=data.get('next_cursor'),
            has_more=data.get('has_more', False)
        )

    async def get_page(self, page_id: str) -> NotionPage:
        """
        Get a specific page by ID.
        Args:
            page_id: Notion page ID
        Returns:
            Page data
        """
        data = await self._make_request('GET', f'/pages/{page_id}')
        return NotionPage(
            id=data['id'],
            created_time=data['created_time'],
            last_edited_time=data['last_edited_time'],
            archived=data.get('archived', False),
            url=data['url'],
            properties=data.get('properties', {}),
            parent=data.get('parent', {}),
            icon=data.get('icon'),
            cover=data.get('cover')
        )
    async def get_page_content(
        self,
        page_id: str,
        start_cursor: Optional[str] = None,
        page_size: int = 100
    ) -> list[NotionBlock]:
        """
        Get content blocks of a page.
        Args:
            page_id: Notion page ID
            start_cursor: Pagination cursor
            page_size: Number of blocks per page (max 100)
        Returns:
            List of content blocks
        """
        params = {'page_size': min(page_size, 100)}
        if start_cursor:
            params['start_cursor'] = start_cursor
        data = await self._make_request(
            'GET',
            f'/blocks/{page_id}/children',
            params=params
        )
        blocks = []
        for block_data in data.get('results', []):
            block_type = block_data.get('type', 'unsupported')
            block = NotionBlock(
                id=block_data['id'],
                type=block_type,
                created_time=block_data['created_time'],
                last_edited_time=block_data['last_edited_time'],
                archived=block_data.get('archived', False),
                has_children=block_data.get('has_children', False),
                content=block_data.get(block_type, {})
            )
            blocks.append(block)
        return blocks

    async def _resolve_data_source_id(self, database_data: dict) -> str:
        """Pick the data source backing a database's rows and schema.

        Since API version 2025-09-03, a database's property schema and rows
        live on its "data source(s)", not the database object itself --
        `/databases/{id}` now always returns an empty `properties` dict
        there, and the old `/databases/{id}/query` endpoint was removed
        outright (confirmed live: "Invalid request URL", not a graceful
        deprecation). Every database created before this change has
        exactly one data source; a newly created multi-source database
        could have more, which this integration doesn't yet support
        picking between -- it uses the first one.
        """
        data_sources = database_data.get('data_sources') or []
        if not data_sources:
            raise NotionAPIError(
                f"Database {database_data.get('id')} has no data sources"
            )
        return data_sources[0]['id']

    async def _fetch_database_tolerant(self, database_or_data_source_id: str) -> dict:
        """Fetch a database's raw metadata, accepting either a database id
        or a data source id.

        notion_search now returns a "data_source" object (with its OWN id,
        distinct from its parent database's id) for what used to be a
        "database" search result. An agent naturally takes that id
        straight from search results and passes it to a database tool,
        which historically only accepted a database id. Found via live
        QA: the agent searched, got a data_source id back, passed it to
        notion_read_database, got "Could not find database with ID: X" --
        and confidently told the user to share the database with the
        integration, a hallucinated diagnosis. (Notion's own error text
        suggests sharing as the likely cause, which is what misled it;
        the real cause was the wrong kind of ID, not a permissions gap.)
        Tries the id as a database first; if that doesn't resolve, treats
        it as a data source id instead, resolving the real database from
        its `parent.database_id`.
        """
        try:
            return await self._make_request('GET', f'/databases/{database_or_data_source_id}')
        except NotionAPIError:
            data_source_data = await self._make_request(
                'GET', f'/data_sources/{database_or_data_source_id}'
            )
            database_id = data_source_data.get('parent', {}).get('database_id')
            if not database_id:
                raise
            return await self._make_request('GET', f'/databases/{database_id}')

    async def resolve_database_id(self, database_or_data_source_id: str) -> str:
        """Return the real database id for either a database id or a data
        source id -- see `_fetch_database_tolerant`. Used before creating a
        new item so a data-source id taken from search results doesn't
        silently fail page creation the same way reads did."""
        data = await self._fetch_database_tolerant(database_or_data_source_id)
        return data['id']

    async def get_database(self, database_id: str) -> NotionDatabase:
        """
        Get a specific database by ID (a database id OR a data source id
        from search results both work -- see `_fetch_database_tolerant`).
        Args:
            database_id: Notion database ID or data source ID
        Returns:
            Database metadata, with `properties` populated from its
            primary data source (see `_resolve_data_source_id`) since the
            database object's own `properties` is always empty under the
            current API version.
        """
        data = await self._fetch_database_tolerant(database_id)
        properties = data.get('properties', {})
        if not properties:
            data_source_id = await self._resolve_data_source_id(data)
            ds_data = await self._make_request('GET', f'/data_sources/{data_source_id}')
            properties = ds_data.get('properties', {})
        return NotionDatabase(
            id=data['id'],
            created_time=data['created_time'],
            last_edited_time=data['last_edited_time'],
            title=data.get('title', []),
            description=data.get('description', []),
            icon=data.get('icon'),
            cover=data.get('cover'),
            properties=properties,
            parent=data.get('parent', {}),
            url=data['url'],
            archived=data.get('archived', False)
        )

    async def create_database(
        self,
        parent_page_id: str,
        title: str,
        properties: dict[str, Any],
    ) -> NotionDatabase:
        """Create a new database under a page.

        Args:
            parent_page_id: The page this database lives under (a database
                cannot be created at the workspace root via the API)
            title: Database title
            properties: Notion property-schema dict, e.g.
                {"Name": {"title": {}}, "Stage": {"select": {"options": [...]}}}.
                Must include exactly one "title"-type property.
        Returns:
            The created database, with `properties` resolved the same way
            `get_database` does.

        `POST /databases` accepts this flat, pre-2025-09-03 `properties`
        shape without rejecting it, but SILENTLY KEEPS ONLY the title-type
        property and drops every other one -- confirmed live: a create
        request with Name (title) + Status (select) produced a database
        with just Name. Column-only schema changes genuinely live on the
        data source now (see `update_database`), so every non-title
        property needs a follow-up patch there regardless of what the
        create body said.
        """
        body = {
            'parent': {'type': 'page_id', 'page_id': parent_page_id},
            'title': [{'type': 'text', 'text': {'content': title}}],
            'properties': properties,
        }
        data = await self._make_request('POST', '/databases', json_data=body)
        non_title_properties = {
            k: v for k, v in properties.items() if 'title' not in v
        }
        if non_title_properties:
            data_source_id = await self._resolve_data_source_id(data)
            await self._make_request(
                'PATCH',
                f'/data_sources/{data_source_id}',
                json_data={'properties': non_title_properties},
            )
        return await self.get_database(data['id'])

    async def update_database(
        self,
        database_id: str,
        title: Optional[str] = None,
        properties: Optional[dict[str, Any]] = None,
    ) -> NotionDatabase:
        """Rename a database and/or change its schema.

        Args:
            database_id: Notion database ID or data source ID
            title: New title (optional)
            properties: Property-schema changes to add/modify, e.g.
                {"Priority": {"number": {}}} to add a new column (optional)
        Returns:
            The updated database.

        Title stayed database-level under the 2025-09-03 migration, so
        `PATCH /databases/{id}` with `title` still works -- confirmed
        live. Schema changes did NOT stay database-level: PATCHing
        `properties` on `/databases/{id}` is silently a no-op (confirmed
        live -- the response even echoes an empty `properties`, same as a
        GET). Property changes must go to `/data_sources/{id}` instead.
        """
        database_data = await self._fetch_database_tolerant(database_id)
        real_database_id = database_data['id']
        if title is not None:
            await self._make_request(
                'PATCH',
                f'/databases/{real_database_id}',
                json_data={'title': [{'type': 'text', 'text': {'content': title}}]},
            )
        if properties:
            data_source_id = await self._resolve_data_source_id(database_data)
            await self._make_request(
                'PATCH',
                f'/data_sources/{data_source_id}',
                json_data={'properties': properties},
            )
        return await self.get_database(real_database_id)

    async def query_database(
        self,
        database_id: str,
        filter_obj: Optional[dict] = None,
        sorts: Optional[list[dict]] = None,
        start_cursor: Optional[str] = None,
        page_size: int = 100
    ) -> tuple[list[dict], bool]:
        """
        Query a database's items (rows). Accepts a database id OR a data
        source id (see `_fetch_database_tolerant`).
        Args:
            database_id: Notion database ID or data source ID
            filter_obj: Filter object
            sorts: List of sort objects
            start_cursor: Pagination cursor
            page_size: Number of results per page (max 100)
        Returns:
            (items on this page, whether more items exist beyond this page).
            Unlike HubSpot/Salesforce, Notion's query API exposes no cheap
            real total count -- only this has_more/next_cursor signal --
            so callers must report "at least N, more exist" rather than a
            specific total when this is True. Found via live QA: a 23-item
            database with the tool's old default (10) silently reported
            10 items and a wrong, much-too-low summed total, with no signal
            that anything was missing.
        """
        database_data = await self._fetch_database_tolerant(database_id)
        data_source_id = await self._resolve_data_source_id(database_data)
        body = {'page_size': min(page_size, 100)}
        if filter_obj:
            body['filter'] = filter_obj
        if sorts:
            body['sorts'] = sorts
        if start_cursor:
            body['start_cursor'] = start_cursor
        data = await self._make_request(
            'POST',
            f'/data_sources/{data_source_id}/query',
            json_data=body
        )
        return data.get('results', []), data.get('has_more', False)

    async def create_page(
        self,
        parent: dict[str, Any],
        properties: dict[str, Any],
        children: Optional[list[dict]] = None,
        icon: Optional[dict] = None,
        cover: Optional[dict] = None
    ) -> NotionPage:
        """
        Create a new page.
        Args:
            parent: Parent object (page_id or database_id)
            properties: Page properties
            children: Optional list of child blocks
            icon: Optional page icon
            cover: Optional page cover
        Returns:
            Created page
        """
        body = {
            'parent': parent,
            'properties': properties
        }
        if children:
            body['children'] = children
        if icon:
            body['icon'] = icon
        if cover:
            body['cover'] = cover
        data = await self._make_request('POST', '/pages', json_data=body)
        return NotionPage(
            id=data['id'],
            created_time=data['created_time'],
            last_edited_time=data['last_edited_time'],
            archived=data.get('archived', False),
            url=data['url'],
            properties=data.get('properties', {}),
            parent=data.get('parent', {}),
            icon=data.get('icon'),
            cover=data.get('cover')
        )

    async def update_page(
        self,
        page_id: str,
        properties: Optional[dict[str, Any]] = None,
        archived: Optional[bool] = None,
        icon: Optional[dict] = None,
        cover: Optional[dict] = None
    ) -> NotionPage:
        """Update an existing page.
        Args:
            page_id: Notion page ID
            properties: Page properties to update
            archived: Archive status
            icon: Page icon
            cover: Page cover
        Returns:
            Updated page
        """
        body = {}
        if properties:
            body['properties'] = properties
        if archived is not None:
            body['archived'] = archived
        if icon:
            body['icon'] = icon
        if cover:
            body['cover'] = cover
        data = await self._make_request('PATCH', f'/pages/{page_id}', json_data=body)
        return NotionPage(
            id=data['id'],
            created_time=data['created_time'],
            last_edited_time=data['last_edited_time'],
            archived=data.get('archived', False),
            url=data['url'],
            properties=data.get('properties', {}),
            parent=data.get('parent', {}),
            icon=data.get('icon'),
            cover=data.get('cover')
        )

    async def append_blocks(
        self,
        block_id: str,
        children: list[dict]
    ) -> list[NotionBlock]:
        """
        Append child blocks to a block or page.
        Args:
            block_id: Parent block or page ID
            children: List of block objects to append
        Returns:
            List of appended blocks
        """
        body = {'children': children}
        data = await self._make_request(
            'PATCH',
            f'/blocks/{block_id}/children',
            json_data=body
        )
        blocks = []
        for block_data in data.get('results', []):
            block_type = block_data.get('type', 'unsupported')
            block = NotionBlock(
                id=block_data['id'],
                type=block_type,
                created_time=block_data['created_time'],
                last_edited_time=block_data['last_edited_time'],
                archived=block_data.get('archived', False),
                has_children=block_data.get('has_children', False),
                content=block_data.get(block_type, {})
            )
            blocks.append(block)
        return blocks

    async def delete_block(self, block_id: str) -> bool:
        """
        Delete (archive) a block.
        Args:
            block_id: Block ID to delete
        Returns:
            True if successful
        """
        try:
            await self._make_request('DELETE', f'/blocks/{block_id}')
            return True
        except NotionAPIError:
            return False

    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()


def get_notion_service(user_id: str = 'default') -> Optional[NotionService]:
    credentials = notion_auth_manager.get_credentials(user_id)
    if not credentials:
        return None
    return NotionService(credentials, user_id)
