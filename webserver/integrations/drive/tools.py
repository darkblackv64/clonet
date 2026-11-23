import json
from typing import Optional

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from langchain_core.tools import tool

from integrations.google import google_auth_manager


def _escape_drive_query_literal(value: str) -> str:
    """Escape a value for safe interpolation into a single-quoted Drive
    query string literal.

    Drive's query syntax requires a literal single quote inside a quoted
    string to be backslash-escaped. Without this, any search term or
    folder id containing one (e.g. "John's Proposal") breaks the query
    outright with a 400 "Invalid Value" -- confirmed live.
    """
    return value.replace('\\', '\\\\').replace("'", "\\'")


def get_drive_service(user_id: str = 'default'):
    """Get or create Google Drive API service for a user.

    Reads from `google_auth_manager`'s store (hydrated from
    `integration_credentials` on startup, resolves the real authenticated
    user, handles refresh) rather than a tools-local cache — see
    `integrations/gmail/tools.py`'s `get_gmail_service` for why.

    Args:
        user_id: User identifier for credential management

    Returns:
        Google Drive API service instance or None if not authenticated
    """
    creds = google_auth_manager.get_credentials('drive', user_id)
    if not creds or not creds.valid:
        return None
    return build('drive', 'v3', credentials=creds)


def set_user_credentials(user_id: str, credentials: Credentials):
    """Set Google Drive credentials for a user.

    Args:
        user_id: User identifier
        credentials: Google OAuth2 credentials
    """
    google_auth_manager.store_credentials('drive', user_id, credentials)


@tool
def drive_list_files(
    query: str = '',
    max_results: int = 20,
    user_id: str = 'default'
) -> str:
    """List files from Google Drive with optional search query.

    Args:
        query: Optional search query using Drive query syntax
               (e.g., "name contains 'report'", "mimeType='application/pdf'")
        max_results: Maximum number of files to return (default: 20, max: 100)
        user_id: User identifier for credential management

    Returns:
        JSON string with list of files including id, name, mimeType, and modifiedTime

    Examples:
        - List all files: ''
        - Search by name: "name contains 'invoice'"
        - Filter by type: "mimeType='application/vnd.google-apps.spreadsheet'"
        - Recent files: "modifiedTime > '2024-01-01'"
    """
    service = get_drive_service(user_id)
    if not service:
        return 'Error: Google Drive not connected. Please connect your Google Drive account first.'

    max_results = min(max_results, 100)

    try:
        results = service.files().list(
            q=query if query else None,
            pageSize=max_results,
            fields='nextPageToken, files(id, name, mimeType, modifiedTime, size, webViewLink, parents)',
            orderBy='modifiedTime desc'
        ).execute()
    except HttpError as error:
        return f'Google Drive API error: {error}'
    except Exception as e:
        return f'Error listing files: {str(e)}'

    files = results.get('files', [])

    if not files:
        return 'No files found in Google Drive.'

    file_list = []
    for f in files:
        file_data = {
            'id': f.get('id'),
            'name': f.get('name'),
            'mimeType': f.get('mimeType'),
            'modifiedTime': f.get('modifiedTime'),
            'size': f.get('size'),
            'webViewLink': f.get('webViewLink'),
        }
        file_list.append(file_data)

    # Drive exposes no real total count, only whether another page exists
    # (nextPageToken) -- same undercounting bug class already found and
    # fixed for HubSpot/Salesforce/Notion. `fields` must explicitly
    # request nextPageToken or the API silently omits it even when more
    # results exist (confirmed live).
    return json.dumps({
        'returned_count': len(file_list),
        'truncated': 'nextPageToken' in results,
        'files': file_list
    }, indent=2)


@tool
def drive_get_file_info(file_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a specific file in Google Drive.

    Args:
        file_id: Google Drive file ID
        user_id: User identifier for credential management

    Returns:
        JSON string with detailed file information
    """
    service = get_drive_service(user_id)
    if not service:
        return 'Error: Google Drive not connected. Please connect your Google Drive account first.'

    try:
        file_info = service.files().get(
            fileId=file_id,
            fields='id, name, mimeType, modifiedTime, createdTime, size, webViewLink, '
                   'webContentLink, owners, shared, permissions'
        ).execute()
    except HttpError as error:
        return f'Google Drive API error: {error}'
    except Exception as e:
        return f'Error getting file info: {str(e)}'

    return json.dumps({
        'id': file_info.get('id'),
        'name': file_info.get('name'),
        'mimeType': file_info.get('mimeType'),
        'modifiedTime': file_info.get('modifiedTime'),
        'createdTime': file_info.get('createdTime'),
        'size': file_info.get('size'),
        'webViewLink': file_info.get('webViewLink'),
        'webContentLink': file_info.get('webContentLink'),
        'owners': file_info.get('owners'),
        'shared': file_info.get('shared'),
    }, indent=2)


@tool
def drive_search_files(
    search_term: str,
    file_type: Optional[str] = None,
    max_results: int = 20,
    user_id: str = 'default'
) -> str:
    """Search for files in Google Drive by name or content.

    Args:
        search_term: Text to search for in file names
        file_type: Optional file type filter ('document', 'spreadsheet', 'presentation',
                   'pdf', 'image', 'folder')
        max_results: Maximum number of results (default: 20, max: 100)
        user_id: User identifier for credential management

    Returns:
        JSON string with search results
    """
    service = get_drive_service(user_id)
    if not service:
        return 'Error: Google Drive not connected. Please connect your Google Drive account first.'

    # Build query
    query_parts = [f"name contains '{_escape_drive_query_literal(search_term)}'"]

    # Add file type filter
    mime_types = {
        'document': 'application/vnd.google-apps.document',
        'spreadsheet': 'application/vnd.google-apps.spreadsheet',
        'presentation': 'application/vnd.google-apps.presentation',
        'pdf': 'application/pdf',
        'image': 'image/',
        'folder': 'application/vnd.google-apps.folder',
    }

    if file_type and file_type in mime_types:
        if file_type == 'image':
            query_parts.append("mimeType contains 'image/'")
        else:
            query_parts.append(f"mimeType='{mime_types[file_type]}'")

    query = ' and '.join(query_parts)
    max_results = min(max_results, 100)

    try:
        results = service.files().list(
            q=query,
            pageSize=max_results,
            fields='nextPageToken, files(id, name, mimeType, modifiedTime, webViewLink)',
            orderBy='modifiedTime desc'
        ).execute()
    except HttpError as error:
        return f'Google Drive API error: {error}'
    except Exception as e:
        return f'Error searching files: {str(e)}'

    files = results.get('files', [])

    if not files:
        return f"No files found matching '{search_term}'."

    file_list = []
    for f in files:
        file_data = {
            'id': f.get('id'),
            'name': f.get('name'),
            'mimeType': f.get('mimeType'),
            'modifiedTime': f.get('modifiedTime'),
            'webViewLink': f.get('webViewLink'),
        }
        file_list.append(file_data)

    return json.dumps({
        'search_term': search_term,
        'file_type': file_type,
        'returned_count': len(file_list),
        'truncated': 'nextPageToken' in results,
        'files': file_list
    }, indent=2)


@tool
def drive_list_folders(
    parent_folder_id: Optional[str] = None,
    max_results: int = 50,
    user_id: str = 'default'
) -> str:
    """List folders in Google Drive.

    Args:
        parent_folder_id: Optional parent folder ID to list subfolders
                         (None for root level)
        max_results: Maximum number of folders to return (default: 50, max: 100)
        user_id: User identifier for credential management

    Returns:
        JSON string with list of folders
    """
    service = get_drive_service(user_id)
    if not service:
        return 'Error: Google Drive not connected. Please connect your Google Drive account first.'

    query = "mimeType='application/vnd.google-apps.folder'"
    if parent_folder_id:
        query += f" and '{_escape_drive_query_literal(parent_folder_id)}' in parents"

    max_results = min(max_results, 100)

    try:
        results = service.files().list(
            q=query,
            pageSize=max_results,
            fields='nextPageToken, files(id, name, modifiedTime, webViewLink)',
            orderBy='name'
        ).execute()
    except HttpError as error:
        return f'Google Drive API error: {error}'
    except Exception as e:
        return f'Error listing folders: {str(e)}'

    folders = results.get('files', [])

    if not folders:
        return 'No folders found.'

    folder_list = []
    for f in folders:
        folder_data = {
            'id': f.get('id'),
            'name': f.get('name'),
            'modifiedTime': f.get('modifiedTime'),
            'webViewLink': f.get('webViewLink'),
        }
        folder_list.append(folder_data)

    return json.dumps({
        'parent_folder_id': parent_folder_id,
        'returned_count': len(folder_list),
        'truncated': 'nextPageToken' in results,
        'folders': folder_list
    }, indent=2)


@tool
def drive_get_storage_quota(user_id: str = 'default') -> str:
    """Get Google Drive storage quota information.

    Args:
        user_id: User identifier for credential management

    Returns:
        JSON string with storage quota details
    """
    service = get_drive_service(user_id)
    if not service:
        return 'Error: Google Drive not connected. Please connect your Google Drive account first.'

    try:
        about = service.about().get(
            fields='storageQuota, user'
        ).execute()
    except HttpError as error:
        return f'Google Drive API error: {error}'
    except Exception as e:
        return f'Error getting storage quota: {str(e)}'

    quota = about.get('storageQuota', {})
    user_info = about.get('user', {})

    # Convert bytes to GB for readability
    def bytes_to_gb(bytes_str):
        if bytes_str:
            return round(int(bytes_str) / (1024 ** 3), 2)
        return None

    return json.dumps({
        'user_email': user_info.get('emailAddress'),
        'storage': {
            'limit_gb': bytes_to_gb(quota.get('limit')),
            'usage_gb': bytes_to_gb(quota.get('usage')),
            'usage_in_drive_gb': bytes_to_gb(quota.get('usageInDrive')),
            'usage_in_trash_gb': bytes_to_gb(quota.get('usageInDriveTrash')),
        }
    }, indent=2)


DRIVE_TOOLS = [
    drive_list_files,
    drive_get_file_info,
    drive_search_files,
    drive_list_folders,
    drive_get_storage_quota,
]

