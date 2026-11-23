import json
from typing import Dict

from langchain_core.tools import tool

from integrations.notion.auth import NotionCredentials
from integrations.notion.auth import notion_auth_manager
from integrations.notion.service import NotionAPIError
from integrations.notion.service import get_notion_service
from services.run_async import run_async as _run_async

_credentials_cache: Dict[str, NotionCredentials] = {}


def set_user_credentials(user_id: str, credentials: NotionCredentials):
    _credentials_cache[user_id] = credentials
    notion_auth_manager.store_credentials(user_id, credentials)


@tool
def notion_search(
    query: str = '',
    filter_type: str = '',
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search for pages and databases in Notion workspace.
    Args:
        query: Search query text (optional, searches all if empty)
        filter_type: Filter by 'page' or 'database' (optional)
        max_results: Maximum number of results to return (default: 10, max: 100)
        user_id: User identifier for credential management
    Returns:
        JSON string with search results including page/database titles, IDs, URLs.
        A database-like result's `id` is a DATA SOURCE id, not the parent
        database's id -- notion_read_database and notion_create_database_item
        both accept either one (they resolve it internally), so just pass
        the `id` straight through, don't try to guess the database id.
    Examples:
        - Search all: query=''
        - Search pages: query='Meeting Notes', filter_type='page'
        - Search databases: filter_type='database'
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    # Notion's search API renamed the "database" filter value to
    # "data_source" under API version 2025-09-03 ("database" is now
    # rejected outright: "body.filter.value should be 'page' or
    # 'data_source'"). Translated here so the tool's documented, intuitive
    # 'database' value keeps working instead of breaking every filtered
    # database search. Found via live QA.
    api_filter_type = 'data_source' if filter_type == 'database' else (filter_type or None)
    try:
        result = _run_async(
            service.search(
                query=query if query else None,
                filter_type=api_filter_type,
                page_size=max_results
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'

    results = []
    for item in result.results:
        item_type = item.get('object', 'unknown')

        if item_type == 'page':
            # The title-type property's KEY varies per database (often
            # "Name", not literally "title") -- only a page outside any
            # database has a property actually called "title". Scanning
            # for `type == 'title'` instead of assuming the key name finds
            # it regardless. Found via live testing: every page that's a
            # row in a database (the majority of real content) showed as
            # "Untitled" before this fix.
            title = 'Untitled'
            for prop in item.get('properties', {}).values():
                if prop.get('type') == 'title':
                    title_content = prop.get('title', [])
                    if title_content:
                        title = title_content[0].get('plain_text', 'Untitled')
                    break
        elif item_type in ('database', 'data_source'):
            title_content = item.get('title', [])
            title = title_content[0].get('plain_text', 'Untitled') if title_content else 'Untitled'
        else:
            title = 'Unknown'

        results.append({
            'id': item.get('id'),
            'type': item_type,
            'title': title,
            'url': item.get('url'),
            'created_time': item.get('created_time'),
            'last_edited_time': item.get('last_edited_time'),
        })
    return json.dumps({
        'query': query,
        'filter_type': filter_type,
        'total_results': len(results),
        'has_more': result.has_more,
        'results': results
    }, indent=2)


@tool
def notion_read_page(page_id: str, user_id: str = 'default') -> str:
    """Read a Notion page including its properties and content blocks.
    Args:
        page_id: Notion page ID (obtained from search results)
        user_id: User identifier for credential management
    Returns:
        JSON string with page properties and content blocks
    Note: Content includes text blocks, headings, lists, etc.
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    try:
        page = _run_async(service.get_page(page_id))
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    try:
        blocks = _run_async(service.get_page_content(page_id))
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    content_blocks = []
    for block in blocks:
        block_data = {
            'id': block.id,
            'type': block.type,
            'content': block.content
        }
        content_blocks.append(block_data)
    return json.dumps({
        'id': page.id,
        'url': page.url,
        'created_time': page.created_time,
        'last_edited_time': page.last_edited_time,
        'archived': page.archived,
        'properties': page.properties,
        'content_blocks': content_blocks,
    }, indent=2)


@tool
def notion_read_database(
    database_id: str,
    max_results: int = 50,
    user_id: str = 'default'
) -> str:
    """
    Read a Notion database and query its items.
    Args:
        database_id: Notion database ID (obtained from search results)
        max_results: Maximum number of items to return (default: 50, max: 100)
        user_id: User identifier for credential management
    Returns:
        JSON string with database schema and items. Unlike the HubSpot/
        Salesforce search tools, there is NO real total count available --
        Notion's API doesn't expose one. Check `truncated`: if true, more
        items exist beyond `returned_count` and any sum/count you report
        must be phrased as "at least N" or "among the first N shown", never
        as a confident total. Re-call with a higher max_results (up to 100)
        to see more, rather than guessing.
    Note: Returns database properties (columns) and items (rows)
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    try:
        database = _run_async(service.get_database(database_id))
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    try:
        items, has_more = _run_async(service.query_database(database_id, page_size=max_results))
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    title_content = database.title
    db_title = title_content[0].get('plain_text', 'Untitled') if title_content else 'Untitled'
    db_items = []
    for item in items:
        item_props = {}
        for prop_name, prop_value in item.get('properties', {}).items():
            item_props[prop_name] = prop_value
        db_items.append({
            'id': item.get('id'),
            'url': item.get('url'),
            'properties': item_props,
            'created_time': item.get('created_time'),
            'last_edited_time': item.get('last_edited_time'),
        })
    return json.dumps({
        'id': database.id,
        'title': db_title,
        'url': database.url,
        'properties': database.properties,
        'returned_count': len(db_items),
        'truncated': has_more,
        'items': db_items,
    }, indent=2)


@tool
def notion_create_page(
    parent_id: str,
    parent_type: str,
    title: str,
    content: str = '',
    user_id: str = 'default'
) -> str:
    """
    Create a new page in Notion.
    Args:
        parent_id: Parent page or database ID where to create the page
        parent_type: Parent type ('page_id' or 'database_id')
        title: Page title (required)
        content: Page content as plain text (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with created page information including ID and URL
    Examples:
        - Create in workspace: parent_type='page_id', parent_id='workspace_id'
        - Create in database: parent_type='database_id', parent_id='db_id'
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    if parent_type not in ['page_id', 'database_id']:
        return 'Error: parent_type must be either "page_id" or "database_id"'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    parent = {parent_type: parent_id}
    properties = {
        'title': {
            'title': [
                {
                    'text': {'content': title}
                }
            ]
        }
    }
    children = []
    if content:
        children.append({
            'object': 'block',
            'type': 'paragraph',
            'paragraph': {
                'rich_text': [
                    {
                        'type': 'text',
                        'text': {'content': content}
                    }
                ]
            }
        })
    try:
        page = _run_async(
            service.create_page(
                parent=parent,
                properties=properties,
                children=children if children else None
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Page created successfully with ID: {page.id}',
        'page': {
            'id': page.id,
            'url': page.url,
            'created_time': page.created_time,
        }
    }, indent=2)


@tool
def notion_update_page(
    page_id: str,
    title: str = '',
    archived: bool = False,
    user_id: str = 'default'
) -> str:
    """
    Update an existing Notion page.
    Args:
        page_id: Notion page ID to update
        title: New page title (optional)
        archived: Set to True to archive the page (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with updated page information
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    properties = None
    if title:
        properties = {
            'title': {
                'title': [
                    {
                        'text': {'content': title}
                    }
                ]
            }
        }
    try:
        page = _run_async(
            service.update_page(
                page_id=page_id,
                properties=properties,
                archived=archived if archived else None
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Page {page_id} updated successfully',
        'page': {
            'id': page.id,
            'url': page.url,
            'archived': page.archived,
            'last_edited_time': page.last_edited_time,
        }
    }, indent=2)


@tool
def notion_create_database_item(
    database_id: str,
    properties: str,
    user_id: str = 'default'
) -> str:
    """
    Create a new item (page) in a Notion database.
    Args:
        database_id: Notion database ID (a data source ID from search
            results also works -- it's resolved to the real database first)
        properties: JSON string with property values matching database schema
        user_id: User identifier for credential management
    Returns:
        JSON string with created item information including ID and URL
    Example properties format:
        {
            "Name": {"title": [{"text": {"content": "Item Name"}}]},
            "Status": {"select": {"name": "In Progress"}},
            "Priority": {"number": 1}
        }
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    try:
        props_dict = json.loads(properties)
    except json.JSONDecodeError:
        return 'Error: properties must be a valid JSON string'
    try:
        resolved_database_id = _run_async(service.resolve_database_id(database_id))
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    parent = {'database_id': resolved_database_id}
    try:
        page = _run_async(
            service.create_page(
                parent=parent,
                properties=props_dict
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Database item created successfully with ID: {page.id}',
        'item': {
            'id': page.id,
            'url': page.url,
            'created_time': page.created_time,
        }
    }, indent=2)


@tool
def notion_update_database_item(
    item_id: str,
    properties: str,
    user_id: str = 'default'
) -> str:
    """
    Update an existing item in a Notion database.
    Args:
        item_id: Notion page/item ID to update
        properties: JSON string with property values to update
        user_id: User identifier for credential management
    Returns:
        JSON string with updated item information
    Example properties format:
        {
            "Status": {"select": {"name": "Completed"}},
            "Priority": {"number": 3}
        }
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    try:
        props_dict = json.loads(properties)
    except json.JSONDecodeError:
        return 'Error: properties must be a valid JSON string'
    try:
        page = _run_async(
            service.update_page(
                page_id=item_id,
                properties=props_dict
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Database item {item_id} updated successfully',
        'item': {
            'id': page.id,
            'url': page.url,
            'last_edited_time': page.last_edited_time,
        }
    }, indent=2)


@tool
def notion_append_content(
    page_id: str,
    content: str,
    block_type: str = 'paragraph',
    user_id: str = 'default'
) -> str:
    """
    Append content blocks to a Notion page.
    Args:
        page_id: Notion page ID to append content to
        content: Text content to append
        block_type: Type of block ('paragraph', 'heading_1', 'heading_2', 'heading_3', 'bulleted_list_item')
        user_id: User identifier for credential management
    Returns:
        JSON string with confirmation of appended content
    Supported block types:
        - paragraph: Regular text paragraph
        - heading_1: Large heading
        - heading_2: Medium heading
        - heading_3: Small heading
        - bulleted_list_item: Bullet point
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    valid_blocks = ['paragraph', 'heading_1', 'heading_2', 'heading_3', 'bulleted_list_item']
    if block_type not in valid_blocks:
        return f'Error: block_type must be one of {valid_blocks}'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    block = {
        'object': 'block',
        'type': block_type,
        block_type: {
            'rich_text': [
                {
                    'type': 'text',
                    'text': {'content': content}
                }
            ]
        }
    }
    try:
        blocks = _run_async(
            service.append_blocks(
                block_id=page_id,
                children=[block]
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Content appended to page {page_id}',
        'blocks_added': len(blocks),
    }, indent=2)


@tool
def notion_create_database(
    parent_page_id: str,
    title: str,
    properties: str,
    user_id: str = 'default'
) -> str:
    """Create a new database under a page.
    Args:
        parent_page_id: The page this database lives under (a database
            cannot be created at the workspace root)
        title: Database title
        properties: JSON string of Notion property-schema definitions.
            Must include exactly one "title"-type property.
        user_id: User identifier for credential management
    Returns:
        JSON string with the created database's ID, title, and schema
    Example properties format:
        {
            "Name": {"title": {}},
            "Stage": {"select": {"options": [{"name": "New"}, {"name": "Closed Won"}]}},
            "Amount": {"number": {"format": "dollar"}}
        }
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    try:
        props_dict = json.loads(properties)
    except json.JSONDecodeError:
        return 'Error: properties must be a valid JSON string'
    try:
        database = _run_async(
            service.create_database(
                parent_page_id=parent_page_id, title=title, properties=props_dict,
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Database created successfully with ID: {database.id}',
        'database': {
            'id': database.id,
            'url': database.url,
            'properties': list(database.properties.keys()),
        }
    }, indent=2)


@tool
def notion_update_database(
    database_id: str,
    title: str = '',
    properties: str = '',
    user_id: str = 'default'
) -> str:
    """Rename a database and/or add/modify its schema (columns).
    Args:
        database_id: Notion database ID (a data source ID from search
            results also works)
        title: New title (optional)
        properties: JSON string of property-schema changes to add or
            modify, e.g. {"Priority": {"number": {}}} to add a new column
            (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with the updated database's title and schema
    """
    if not notion_auth_manager.is_authenticated(user_id):
        return 'Error: Notion not connected. Please connect your Notion account first.'
    if not title and not properties:
        return 'Error: No changes provided (title and properties both empty).'
    service = get_notion_service(user_id)
    if not service:
        return 'Error: Unable to get Notion service.'
    props_dict = None
    if properties:
        try:
            props_dict = json.loads(properties)
        except json.JSONDecodeError:
            return 'Error: properties must be a valid JSON string'
    try:
        database = _run_async(
            service.update_database(
                database_id=database_id,
                title=title if title else None,
                properties=props_dict,
            )
        )
    except NotionAPIError as e:
        return f'Notion API error: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message': f'Database {database.id} updated successfully',
        'database': {
            'id': database.id,
            'url': database.url,
            'properties': list(database.properties.keys()),
        }
    }, indent=2)


NOTION_TOOLS = [
    notion_search,
    notion_read_page,
    notion_read_database,
    notion_create_page,
    notion_update_page,
    notion_create_database,
    notion_update_database,
    notion_create_database_item,
    notion_update_database_item,
    notion_append_content,
]
