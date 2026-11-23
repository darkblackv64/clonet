import base64
import json
from datetime import datetime
from datetime import timedelta
from typing import Dict
from typing import List

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from langchain_core.tools import tool

from integrations.google import google_auth_manager


def get_gmail_service(user_id: str = 'default'):
    """Get or create Gmail API service for a user.

    Reads from `google_auth_manager`'s store rather than a cache of our
    own: that store is the one hydrated from `integration_credentials` on
    startup, resolves the real authenticated user via
    `credentials_store.resolve_user_id` (ignoring whatever placeholder
    `user_id` the LLM passed), and already handles token refresh. A
    tools-local cache here would need to reimplement all three and would
    silently miss every credential set in a previous process — which is
    exactly the "Gmail not connected" bug this replaces.
    """
    creds = google_auth_manager.get_credentials('gmail', user_id)
    if not creds or not creds.valid:
        return None
    return build('gmail', 'v1', credentials=creds)


def set_user_credentials(user_id: str, credentials: Credentials):
    google_auth_manager.store_credentials('gmail', user_id, credentials)


def _parse_email_body(payload: Dict) -> str:
    body = ''
    if 'parts' in payload:
        for part in payload['parts']:
            if part['mimeType'] == 'text/plain':
                if 'data' in part['body']:
                    body = base64.urlsafe_b64decode(
                        part['body']['data']
                    ).decode('utf-8')
                    break
            elif part['mimeType'] == 'text/html' and not body:
                if 'data' in part['body']:
                    body = base64.urlsafe_b64decode(
                        part['body']['data']
                    ).decode('utf-8')
    elif 'body' in payload and 'data' in payload['body']:
        body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8')
    return body


def _get_header_value(headers: List[Dict], name: str) -> str:
    for header in headers:
        if header['name'].lower() == name.lower():
            return header['value']
    return ''


@tool
def gmail_search_emails(
    query: str,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Gmail emails using Gmail search syntax.
    Args:
        query: Gmail search query (e.g., 'from:example@gmail.com', 'is:unread')
        max_results: Maximum number of emails to return (default: 10, max: 50)
        user_id: User identifier for credential management
    Returns:
        JSON string with search results including email metadata
    Examples:
        - Search unread emails: 'is:unread'
        - Search by sender: 'from:john@example.com'
        - Search by subject: 'subject:invoice'
        - Search by date: 'after:2024/01/01'
    """
    service = get_gmail_service(user_id)
    if not service:
        return 'Error: Gmail not connected. Please connect your Gmail account first.'
    max_results = min(max_results, 50)
    try:
        results = service.users().messages().list(
            userId='me',
            q=query,
            maxResults=max_results
        ).execute()
    except HttpError as error:
        return f'Gmail API error: {error}'
    except Exception as e:
        return f'Error searching emails: {str(e)}'
    messages_list = results.get('messages', [])
    if not messages_list:
        return f'No emails found matching query: {query}'
    email_list = []
    for msg in messages_list:
        try:
            message = service.users().messages().get(
                userId='me',
                id=msg['id'],
                format='full'
            ).execute()
        except Exception:
            continue
        headers = message['payload']['headers']
        email_data = {
            'id': message['id'],
            'thread_id': message['threadId'],
            'from': _get_header_value(headers, 'From'),
            'to': _get_header_value(headers, 'To'),
            'subject': _get_header_value(headers, 'Subject'),
            'date': _get_header_value(headers, 'Date'),
            'snippet': message.get('snippet', ''),
        }
        email_list.append(email_data)
    return json.dumps({
        'query': query,
        'total_results': len(email_list),
        'emails': email_list
    }, indent=2)


@tool
def gmail_read_email(email_id: str, user_id: str = 'default') -> str:
    """Read full content of a specific Gmail email by ID.
    Args:
        email_id: Gmail message ID (obtained from search results)
        user_id: User identifier for credential management
    Returns:
        JSON string with full email content including body
    """
    service = get_gmail_service(user_id)
    if not service:
        return 'Error: Gmail not connected. Please connect your Gmail account first.'
    try:
        message = service.users().messages().get(
            userId='me',
            id=email_id,
            format='full'
        ).execute()
    except HttpError as error:
        return f'Gmail API error: {error}'
    except Exception as e:
        return f'Error reading email: {str(e)}'
    headers = message['payload']['headers']
    body = _parse_email_body(message['payload'])
    email_data = {
        'id': message['id'],
        'thread_id': message['threadId'],
        'from': _get_header_value(headers, 'From'),
        'to': _get_header_value(headers, 'To'),
        'cc': _get_header_value(headers, 'Cc'),
        'subject': _get_header_value(headers, 'Subject'),
        'date': _get_header_value(headers, 'Date'),
        'body': body[:5000],
        'labels': message.get('labelIds', []),
    }
    return json.dumps(email_data, indent=2)


@tool
def gmail_get_thread(thread_id: str, user_id: str = 'default') -> str:
    """Get every message in a Gmail thread, in order.

    Use this to follow a specific conversation (e.g. an outreach email and
    whatever replies came back on it) rather than searching broadly.
    Args:
        thread_id: Gmail thread ID (returned by gmail_send_email, or any
            message's `thread_id` field)
        user_id: User identifier for credential management
    Returns:
        JSON string with every message in the thread, oldest first
    """
    service = get_gmail_service(user_id)
    if not service:
        return 'Error: Gmail not connected. Please connect your Gmail account first.'
    try:
        thread = service.users().threads().get(
            userId='me',
            id=thread_id,
            format='full'
        ).execute()
    except HttpError as error:
        return f'Gmail API error: {error}'
    except Exception as e:
        return f'Error reading thread: {str(e)}'
    messages = []
    for message in thread.get('messages', []):
        headers = message['payload']['headers']
        messages.append({
            'id': message['id'],
            'thread_id': message['threadId'],
            'from': _get_header_value(headers, 'From'),
            'to': _get_header_value(headers, 'To'),
            'subject': _get_header_value(headers, 'Subject'),
            'date': _get_header_value(headers, 'Date'),
            'body': _parse_email_body(message['payload'])[:5000],
            'labels': message.get('labelIds', []),
        })
    return json.dumps({'thread_id': thread_id, 'messages': messages}, indent=2)


@tool
def gmail_get_recent_emails(
    max_results: int = 20,
    days_back: int = 7,
    user_id: str = 'default'
) -> str:
    """Get recent emails from the last N days.
    Args:
        max_results: Maximum number of emails to return (default: 20, max: 50)
        days_back: Number of days to look back (default: 7)
        user_id: User identifier for credential management
    Returns:
        JSON string with recent emails
    """
    date_from = datetime.now() - timedelta(days=days_back)
    date_str = date_from.strftime('%Y/%m/%d')
    query = f'after:{date_str}'
    return gmail_search_emails.invoke({
        'query': query,
        'max_results': max_results,
        'user_id': user_id
    })


@tool
def gmail_get_unread_count(user_id: str = 'default') -> str:
    """Get count of unread emails in inbox.
    Args:
        user_id: User identifier for credential management
    Returns:
        String with unread email count
    """
    service = get_gmail_service(user_id)
    if not service:
        return 'Error: Gmail not connected. Please connect your Gmail account first.'
    try:
        results = service.users().messages().list(
            userId='me',
            q='is:unread',
            maxResults=1
        ).execute()
    except HttpError as error:
        return f'Gmail API error: {error}'
    except Exception as e:
        return f'Error getting unread count: {str(e)}'
    unread_count = results.get('resultSizeEstimate', 0)
    return f'You have {unread_count} unread emails in your inbox.'


@tool
def gmail_create_draft(
    to: str,
    subject: str,
    body: str,
    user_id: str = 'default'
) -> str:
    """Create a draft email in Gmail.
    Args:
        to: Recipient email address
        subject: Email subject
        body: Email body (plain text)
        user_id: User identifier for credential management

    Returns:
        JSON string with draft information including draft ID
    """
    service = get_gmail_service(user_id)
    if not service:
        return 'Error: Gmail not connected. Please connect your Gmail account first.'
    message = f'To: {to}\r\n'
    message += f'Subject: {subject}\r\n'
    message += 'Content-Type: text/plain; charset=utf-8\r\n'
    message += '\r\n'
    message += body
    encoded_message = base64.urlsafe_b64encode(
        message.encode('utf-8')
    ).decode('utf-8')
    try:
        draft = service.users().drafts().create(
            userId='me',
            body={'message': {'raw': encoded_message}}
        ).execute()
    except HttpError as error:
        return f'Gmail API error: {error}'
    except Exception as e:
        return f'Error creating draft: {str(e)}'
    return json.dumps({
        'status': 'success',
        'draft_id': draft['id'],
        'message': f"Draft created successfully. Draft ID: {draft['id']}"
    }, indent=2)


@tool
def gmail_send_email(
    to: str,
    subject: str,
    body: str,
    user_id: str = 'default'
) -> str:
    """Send an email via Gmail.
    Args:
        to: Recipient email address (comma-separated for multiple)
        subject: Email subject
        body: Email body (plain text)
        user_id: User identifier for credential management
    Returns:
        JSON string with send confirmation including message ID
    """
    service = get_gmail_service(user_id)
    if not service:
        return 'Error: Gmail not connected. Please connect your Gmail account first.'
    message = f'To: {to}\r\n'
    message += f'Subject: {subject}\r\n'
    message += 'Content-Type: text/plain; charset=utf-8\r\n'
    message += '\r\n'
    message += body
    encoded_message = base64.urlsafe_b64encode(
        message.encode('utf-8')
    ).decode('utf-8')
    try:
        sent_message = service.users().messages().send(
            userId='me',
            body={'raw': encoded_message}
        ).execute()
    except HttpError as error:
        return f'Gmail API error: {error}'
    except Exception as e:
        return f'Error sending email: {str(e)}'
    return json.dumps({
        'status': 'success',
        'message_id': sent_message['id'],
        'thread_id': sent_message.get('threadId', ''),
        'message': f"Email sent successfully. Message ID: {sent_message['id']}"
    }, indent=2)


GMAIL_TOOLS = [
    gmail_search_emails,
    gmail_read_email,
    gmail_get_thread,
    gmail_get_recent_emails,
    gmail_get_unread_count,
    gmail_create_draft,
    gmail_send_email,
]








