import re
from datetime import datetime
from datetime import timezone
from typing import Optional

import httpx
from pydantic import BaseModel

from integrations.slack.auth import SlackCredentials
from integrations.slack.auth import slack_auth_manager

SLACK_API_BASE = 'https://slack.com/api'

# C = public channel, G = private channel, D = existing DM channel, U = a
# user id -- Slack's chat.postMessage treats a raw user id in `channel`
# exactly like a DM channel id, opening/reusing the IM with that user.
# Needed for proactive notifications sent directly to the connected user
# (never to an external channel/lead) rather than a human-named channel.
_CHANNEL_ID_PATTERN = re.compile(r'^[CGDU][A-Z0-9]{8,}$')


class SlackMessage(BaseModel):
    ts: str
    text: str
    user: Optional[str] = None
    username: Optional[str] = None
    channel_id: Optional[str] = None
    channel_name: Optional[str] = None
    permalink: Optional[str] = None
    type: str = 'message'


class SlackSearchResult(BaseModel):
    query: str
    total: int
    messages: list[SlackMessage]


class SlackAPIError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None):
        """Initialize Slack API error.
        Args:
            message: Error message
            status_code: HTTP status code
        """
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


# Slack answers 200 with ok=false for a dead token; these mean "reconnect".
_DEAD_TOKEN_ERRORS = {
    'invalid_auth', 'token_revoked', 'token_expired', 'account_inactive', 'not_authed',
}


class SlackService:

    def __init__(self, user_id: str = 'default'):
        self.user_id = user_id

    def _get_credentials(self) -> Optional[SlackCredentials]:
        return slack_auth_manager.get_credentials(self.user_id)

    def _drop_dead_credentials(self) -> None:
        """Token is revoked/invalid: forget it and report "not connected" so the
        chat offers the connect popup instead of an opaque API error."""
        slack_auth_manager.revoke_credentials(self.user_id)
        raise SlackAPIError(
            'Slack not connected: access expired or was revoked, reconnect it',
            status_code=401,
        )

    @staticmethod
    def _bearer_header(token: str) -> dict[str, str]:
        if not token:
            raise SlackAPIError('Slack not connected', status_code=401)
        return {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json; charset=utf-8',
        }

    def _get_search_headers(self) -> dict[str, str]:
        """search.messages and similar require a user (xoxp) token, not a bot token."""
        creds = self._get_credentials()
        if not creds or not creds.user_token:
            raise SlackAPIError('Slack not connected', status_code=401)
        return self._bearer_header(creds.user_token)

    def _get_bot_headers(self) -> dict[str, str]:
        creds = self._get_credentials()
        if not creds or not creds.bot_token:
            raise SlackAPIError('Slack not connected', status_code=401)
        return self._bearer_header(creds.bot_token)

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict] = None,
        params: Optional[dict] = None,
        use_user_token: bool = True,
    ) -> dict:
        """Make an authenticated request to Slack API.
        Args:
            method: HTTP method
            endpoint: API endpoint
            data: Request body data
            params: Query parameters
        Returns:
            Response JSON data
        Raises:
            SlackAPIError: If request fails
        """
        headers = (
            self._get_search_headers() if use_user_token else self._get_bot_headers()
        )
        url = f'{SLACK_API_BASE}/{endpoint}'
        async with httpx.AsyncClient() as client:
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=data,
                    params=params,
                    timeout=30.0,
                )
            except httpx.TimeoutException:
                raise SlackAPIError('Request timeout', status_code=408)
            if response.status_code == 401:
                self._drop_dead_credentials()
            if response.status_code >= 400:
                raise SlackAPIError(
                    f'HTTP {response.status_code}',
                    status_code=response.status_code
                )
            result = response.json()
            if not result.get('ok'):
                error = result.get('error', 'Unknown error')
                if error in _DEAD_TOKEN_ERRORS:
                    self._drop_dead_credentials()
                raise SlackAPIError(f'Slack API error: {error}')
            return result

    async def search_messages(
        self,
        query: str,
        count: int = 20,
        sort: str = 'timestamp',
        sort_dir: str = 'desc'
    ) -> SlackSearchResult:
        """Search for messages matching query.
        Args:
            query: Search query (supports Slack search syntax)
            count: Number of results to return (max 100)
            sort: Sort field ('score' or 'timestamp')
            sort_dir: Sort direction ('asc' or 'desc')
        Returns:
            Search results with messages
        """
        params = {
            'query': query,
            'count': min(count, 100),
            'sort': sort,
            'sort_dir': sort_dir,
        }
        result = await self._make_request(
            'GET',
            'search.messages',
            params=params,
            use_user_token=True,
        )
        messages = []
        for match in result.get('messages', {}).get('matches', []):
            message = SlackMessage(
                ts=match.get('ts', ''),
                text=match.get('text', ''),
                user=match.get('user'),
                username=match.get('username'),
                channel_id=match.get('channel', {}).get('id'),
                channel_name=match.get('channel', {}).get('name'),
                permalink=match.get('permalink'),
                type=match.get('type', 'message'),
            )
            messages.append(message)
        return SlackSearchResult(
            query=query,
            total=result.get('messages', {}).get('total', 0),
            messages=messages,
        )

    async def search_messages_by_company(
        self,
        company_name: str,
        days_back: int = 30,
        count: int = 10
    ) -> SlackSearchResult:
        """Search messages mentioning a company name.
        Args:
            company_name: Company name to search for
            days_back: Number of days to look back
            count: Number of results to return
        Returns:
            Search results with messages
        """
        after_date = datetime.now(timezone.utc).timestamp() - (days_back * 24 * 60 * 60)
        after_str = datetime.fromtimestamp(after_date, tz=timezone.utc).strftime('%Y-%m-%d')
        query = f'"{company_name}" after:{after_str}'
        return await self.search_messages(
            query=query,
            count=count,
            sort='timestamp',
            sort_dir='desc'
        )

    async def search_messages_by_deal(
        self,
        deal_name: str,
        days_back: int = 30,
        count: int = 10
    ) -> SlackSearchResult:
        """Search messages mentioning a deal name.
        Args:
            deal_name: Deal name to search for
            days_back: Number of days to look back
            count: Number of results to return
        Returns:
            Search results with messages
        """
        after_date = datetime.now(timezone.utc).timestamp() - (days_back * 24 * 60 * 60)
        after_str = datetime.fromtimestamp(after_date, tz=timezone.utc).strftime('%Y-%m-%d')
        query = f'"{deal_name}" after:{after_str}'
        return await self.search_messages(
            query=query,
            count=count,
            sort='timestamp',
            sort_dir='desc'
        )

    async def search_messages_in_channel(
        self,
        query: str,
        channel_name: str,
        days_back: int = 30,
        count: int = 10
    ) -> SlackSearchResult:
        """Search messages in a specific channel.
        Args:
            query: Search query
            channel_name: Channel name (without #)
            days_back: Number of days to look back
            count: Number of results to return
        Returns:
            Search results with messages
        """
        after_date = datetime.now(timezone.utc).timestamp() - (days_back * 24 * 60 * 60)
        after_str = datetime.fromtimestamp(after_date, tz=timezone.utc).strftime('%Y-%m-%d')
        # A model naturally writes a channel the way a human says it
        # ("search in #marketing"), but `in:` always needs exactly one
        # leading '#' -- `in:##marketing` matches nothing and fails
        # silently (no error, just an empty, wrong result). Strip any
        # leading '#' before adding our own.
        full_query = f'{query} in:#{channel_name.lstrip("#")} after:{after_str}'
        return await self.search_messages(
            query=full_query,
            count=count,
            sort='timestamp',
            sort_dir='desc'
        )

    async def get_user_info(self, user_id: str) -> Optional[dict]:
        """Get user information (uses same user token as search for scope consistency)."""
        try:
            result = await self._make_request(
                'GET',
                'users.info',
                params={'user': user_id},
                use_user_token=True,
            )
        except SlackAPIError:
            return None

        return result.get('user')

    async def resolve_channel_id(self, channel: str) -> str:
        """Accept a channel name (with or without '#') or a raw channel ID
        and return a real channel ID.

        Args:
            channel: e.g. 'sales', '#sales', or a raw ID like 'C0ATX60939S'
        Returns:
            The channel ID
        Raises:
            SlackAPIError: if a name is given and no channel matches it
        """
        channel = channel.strip()
        if channel.startswith('#'):
            channel = channel[1:]
        if _CHANNEL_ID_PATTERN.match(channel):
            return channel
        cursor = None
        while True:
            params = {'limit': 200, 'types': 'public_channel,private_channel'}
            if cursor:
                params['cursor'] = cursor
            result = await self._make_request(
                'GET', 'conversations.list', params=params, use_user_token=False,
            )
            for c in result.get('channels', []):
                if c.get('name') == channel:
                    return c['id']
            cursor = result.get('response_metadata', {}).get('next_cursor')
            if not cursor:
                break
        raise SlackAPIError(f'Channel not found: #{channel}')

    async def send_message(
        self, channel: str, text: str, thread_ts: Optional[str] = None,
    ) -> dict:
        """Post a message to a channel as the bot.

        Args:
            channel: Channel name (with or without '#') or raw channel ID
            text: Message text
            thread_ts: Parent message timestamp to reply in-thread instead
                of posting a new top-level message (optional)
        Returns:
            Slack's response (includes `ts`, the message timestamp/id)

        Joins the channel and retries once if the bot isn't a member yet
        (the common case for a channel it's never posted in) rather than
        failing outright with `not_in_channel`.
        """
        channel_id = await self.resolve_channel_id(channel)
        data = {'channel': channel_id, 'text': text}
        if thread_ts:
            data['thread_ts'] = thread_ts
        try:
            return await self._make_request(
                'POST', 'chat.postMessage', data=data, use_user_token=False,
            )
        except SlackAPIError as exc:
            if 'not_in_channel' not in exc.message:
                raise
            await self._make_request(
                'POST', 'conversations.join',
                data={'channel': channel_id}, use_user_token=False,
            )
            return await self._make_request(
                'POST', 'chat.postMessage', data=data, use_user_token=False,
            )


def get_slack_service(user_id: str = 'default') -> SlackService:
    """Get Slack service instance for a user."""
    return SlackService(user_id=user_id)
