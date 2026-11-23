import json
from typing import Dict

from langchain_core.tools import tool

from integrations.slack.auth import SlackCredentials
from integrations.slack.auth import slack_auth_manager
from integrations.slack.service import SlackAPIError
from integrations.slack.service import get_slack_service
from services.run_async import run_async as _run_async

# Global credentials cache for tools
_credentials_cache: Dict[str, SlackCredentials] = {}


def set_user_credentials(user_id: str, credentials: SlackCredentials):
    """Set Slack credentials for a user.

    Args:
        user_id: User identifier
        credentials: Slack OAuth2 credentials
    """
    _credentials_cache[user_id] = credentials
    slack_auth_manager.store_credentials(user_id, credentials)


@tool
def slack_search_company_mentions(
    company_name: str,
    days_back: int = 30,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Slack for messages mentioning a company name.
    Use this before meetings to find relevant context about a company.
    Searches all accessible channels and DMs for mentions.
    Args:
        company_name: Company name to search for (e.g., 'Acme Corp', 'TechCorp')
        days_back: Number of days to look back (default: 30, max: 90)
        max_results: Maximum number of messages to return (default: 10, max: 20)
        user_id: User identifier for credential management
    Returns:
        JSON string with messages mentioning the company
    Examples:
        - Search recent mentions: company_name='Acme Corp', days_back=7
        - Pre-meeting context: company_name='TechCorp', days_back=14
    """
    if not slack_auth_manager.is_authenticated(user_id):
        return 'Error: Slack not connected. Please connect your Slack workspace first.'
    days_back = min(days_back, 90)
    max_results = min(max_results, 20)
    service = get_slack_service(user_id)
    try:
        results = _run_async(
            service.search_messages_by_company(
                company_name=company_name,
                days_back=days_back,
                count=max_results
            )
        )
    except SlackAPIError as e:
        return f'Slack API error: {e.message}'
    if not results.messages:
        return f'No messages found mentioning "{company_name}" in the last {days_back} days.'
    messages_data = []
    for msg in results.messages:
        messages_data.append({
            'text': msg.text,
            'channel': msg.channel_name,
            'username': msg.username,
            'timestamp': msg.ts,
            'permalink': msg.permalink,
        })
    return json.dumps({
        'company': company_name,
        'days_searched': days_back,
        'total_found': results.total,
        'messages_returned': len(messages_data),
        'messages': messages_data
    }, indent=2)


@tool
def slack_search_deal_mentions(
    deal_name: str,
    days_back: int = 30,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Slack for messages mentioning a deal name or opportunity.
    Use this to find informal context about deals that may not be in CRM.
    Args:
        deal_name: Deal or opportunity name to search for
        days_back: Number of days to look back (default: 30, max: 90)
        max_results: Maximum number of messages to return (default: 10, max: 20)
        user_id: User identifier for credential management
    Returns:
        JSON string with messages mentioning the deal
    Examples:
        - Find deal context: deal_name='Enterprise Deal', days_back=14
        - Check recent updates: deal_name='Q1 Expansion', days_back=7
    """
    if not slack_auth_manager.is_authenticated(user_id):
        return 'Error: Slack not connected. Please connect your Slack workspace first.'
    days_back = min(days_back, 90)
    max_results = min(max_results, 20)
    service = get_slack_service(user_id)
    try:
        results = _run_async(
            service.search_messages_by_deal(
                deal_name=deal_name,
                days_back=days_back,
                count=max_results
            )
        )
    except SlackAPIError as e:
        return f'Slack API error: {e.message}'
    if not results.messages:
        return f'No messages found mentioning "{deal_name}" in the last {days_back} days.'
    messages_data = []
    for msg in results.messages:
        messages_data.append({
            'text': msg.text,
            'channel': msg.channel_name,
            'username': msg.username,
            'timestamp': msg.ts,
            'permalink': msg.permalink,
        })
    return json.dumps({
        'deal': deal_name,
        'days_searched': days_back,
        'total_found': results.total,
        'messages_returned': len(messages_data),
        'messages': messages_data
    }, indent=2)


@tool
def slack_search_messages(
    query: str,
    days_back: int = 30,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Slack for messages matching a query.
    General-purpose search for any keyword or phrase across all channels.
    Supports Slack search syntax (e.g., 'pricing', 'from:@john contract').
    Args:
        query: Search query (supports Slack search operators)
        days_back: Number of days to look back (default: 30, max: 90)
        max_results: Maximum number of messages to return (default: 10, max: 20)
        user_id: User identifier for credential management
    Returns:
        JSON string with matching messages
    Examples:
        - Search keyword: query='pricing concerns', days_back=7
        - Find blockers: query='legal blocking', days_back=14
        - Check champions: query='champion left', days_back=30
    """
    if not slack_auth_manager.is_authenticated(user_id):
        return 'Error: Slack not connected. Please connect your Slack workspace first.'
    days_back = min(days_back, 90)
    max_results = min(max_results, 20)
    service = get_slack_service(user_id)
    try:
        results = _run_async(
            service.search_messages(
                query=query,
                count=max_results,
                sort='timestamp',
                sort_dir='desc'
            )
        )
    except SlackAPIError as e:
        return f'Slack API error: {e.message}'
    if not results.messages:
        return f'No messages found matching "{query}".'
    messages_data = []
    for msg in results.messages:
        messages_data.append({
            'text': msg.text,
            'channel': msg.channel_name,
            'username': msg.username,
            'timestamp': msg.ts,
            'permalink': msg.permalink,
        })
    return json.dumps({
        'query': query,
        'total_found': results.total,
        'messages_returned': len(messages_data),
        'messages': messages_data
    }, indent=2)


@tool
def slack_search_in_channel(
    query: str,
    channel_name: str,
    days_back: int = 30,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search for messages in a specific Slack channel.
    Use this to find context in known channels (e.g., sales, deals, customer-success).
    Args:
        query: Search query
        channel_name: Channel name without # (e.g., 'sales', 'deals')
        days_back: Number of days to look back (default: 30, max: 90)
        max_results: Maximum number of messages to return (default: 10, max: 20)
        user_id: User identifier for credential management
    Returns:
        JSON string with matching messages from the channel
    Examples:
        - Search in sales channel: query='Acme', channel_name='sales'
        - Find in deals channel: query='pricing', channel_name='deals'
    """
    if not slack_auth_manager.is_authenticated(user_id):
        return 'Error: Slack not connected. Please connect your Slack workspace first.'
    days_back = min(days_back, 90)
    max_results = min(max_results, 20)
    # Normalize once so a model-supplied '#marketing' displays the same as
    # 'marketing' instead of a confusing '##marketing' in the response text.
    channel_name = channel_name.lstrip('#')
    service = get_slack_service(user_id)
    try:
        results = _run_async(
            service.search_messages_in_channel(
                query=query,
                channel_name=channel_name,
                days_back=days_back,
                count=max_results
            )
        )
    except SlackAPIError as e:
        return f'Slack API error: {e.message}'
    if not results.messages:
        return f'No messages found matching "{query}" in #{channel_name}.'
    messages_data = []
    for msg in results.messages:
        messages_data.append({
            'text': msg.text,
            'channel': msg.channel_name,
            'username': msg.username,
            'timestamp': msg.ts,
            'permalink': msg.permalink,
        })
    return json.dumps({
        'query': query,
        'channel': channel_name,
        'days_searched': days_back,
        'total_found': results.total,
        'messages_returned': len(messages_data),
        'messages': messages_data
    }, indent=2)


@tool
def slack_send_message(
    channel: str,
    text: str,
    user_id: str = 'default'
) -> str:
    """Send a message to a Slack channel as the bot.
    Args:
        channel: Channel name (with or without '#') or a raw channel ID
        text: Message text
        user_id: User identifier for credential management
    Returns:
        JSON string confirming the message was sent, including its timestamp/id
    Examples:
        - Post an update: channel='sales', text='Closed the Acme deal today!'
    """
    if not slack_auth_manager.is_authenticated(user_id):
        return 'Error: Slack not connected. Please connect your Slack workspace first.'
    service = get_slack_service(user_id)
    try:
        result = _run_async(service.send_message(channel=channel, text=text))
    except SlackAPIError as e:
        return f'Slack API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Message sent to #{channel.lstrip("#")}',
        'ts': result.get('ts'),
        'channel': result.get('channel'),
    }, indent=2)


SLACK_TOOLS = [
    slack_search_company_mentions,
    slack_search_deal_mentions,
    slack_search_messages,
    slack_search_in_channel,
]
