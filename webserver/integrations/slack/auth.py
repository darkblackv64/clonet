import asyncio
import os
from typing import Optional
from urllib.parse import urlencode

import httpx

from integrations import credentials_store
from services import oauth_state

# Slack OAuth2 configuration
SLACK_AUTH_URL = 'https://slack.com/oauth/v2/authorize'
SLACK_TOKEN_URL = 'https://slack.com/api/oauth.v2.access'

# search.messages only accepts a user (xoxp) token, not a bot (xoxb) token
SLACK_USER_SCOPES = [
    'search:read.public',
    'search:read.private',
    'search:read.im',
    'search:read.mpim',
    'search:read.users',
    'users:read',
]

# Minimal bot scopes so the install returns a bot token (team.info, app identity),
# plus write access for the agent's one write capability (send_message,
# proposed/confirmed through the same crm_audit_log gate as every other
# integration's writes -- never sent unconfirmed).
SLACK_BOT_SCOPES = [
    'team:read',
    'chat:write',
    'channels:read',
    'channels:join',
    'app_mentions:read',
    'channels:history',
]

def _get_client_id() -> str:
    return os.getenv('SLACK_CLIENT_ID', '')


def _get_client_secret() -> str:
    return os.getenv('SLACK_CLIENT_SECRET', '')


def _get_redirect_uri() -> str:
    base_uri = os.getenv(
        'SLACK_REDIRECT_URI',
        'http://localhost:8000/api/v1/auth/slack/callback'
    )
    return base_uri


class SlackCredentials:
    """Slack OAuth2 credentials: bot + user; search API requires user token."""
    def __init__(
        self,
        bot_token: str,
        user_token: str,
        team_id: str,
        team_name: str,
        authed_user: Optional[dict] = None,
        scope: Optional[str] = None,
    ):
        """Initialize Slack credentials.
        Args:
            bot_token: Bot user OAuth token (xoxb-)
            user_token: User OAuth token (xoxp-); required for search.messages
            team_id: Slack team/workspace ID
            team_name: Slack team/workspace name
            authed_user: authed_user payload from oauth.v2.access
            scope: Comma-separated bot scope string from Slack
        """
        self.bot_token = bot_token
        self.user_token = user_token
        self.team_id = team_id
        self.team_name = team_name
        self.authed_user = authed_user
        self.scope = scope

    @property
    def access_token(self) -> str:
        """Back-compat: return bot token (legacy callers)."""
        return self.bot_token

    @property
    def valid(self) -> bool:
        return bool(self.user_token)


_PROVIDER = 'slack'


def _serialize(creds: SlackCredentials) -> dict:
    return {
        'access_token': creds.bot_token,
        'user_token': creds.user_token,
        'scope': creds.scope,
        'extra': {
            'team_id': creds.team_id,
            'team_name': creds.team_name,
            'authed_user': creds.authed_user,
        },
    }


def _deserialize(row: credentials_store.CredentialRow) -> SlackCredentials:
    extra = row.extra or {}
    return SlackCredentials(
        bot_token=row.access_token or '',
        user_token=row.user_token or '',
        team_id=extra.get('team_id', ''),
        team_name=extra.get('team_name', ''),
        authed_user=extra.get('authed_user'),
        scope=row.scope,
    )


class SlackAuthManager:
    def __init__(self):
        """Initialize the auth manager with empty credentials store."""
        self._credentials: dict[str, SlackCredentials] = {}
        self._workspace_info: dict[str, dict] = {}

    async def hydrate_from_db(self) -> None:
        rows = await credentials_store.load_all(_PROVIDER)
        for row in rows:
            self._credentials[str(row.user_id)] = _deserialize(row)

    def create_authorization_url(
        self,
        user_id: str,
        state: Optional[str] = None
    ) -> tuple[str, str]:
        """Create OAuth2 authorization URL.
        Args:
            user_id: User identifier
            state: Optional state parameter for CSRF protection
        Returns:
            Tuple of (authorization_url, state)
        Raises:
            ValueError: If Slack credentials are not configured
        """
        client_id = _get_client_id()
        if not client_id:
            raise ValueError(
                'SLACK_CLIENT_ID is not configured. '
                'Please set SLACK_CLIENT_ID in your environment variables.'
            )
        redirect_uri = _get_redirect_uri()
        combined_state = state if state else oauth_state.create_state(user_id, 'slack')
        params = {
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'scope': ','.join(SLACK_BOT_SCOPES),
            'user_scope': ','.join(SLACK_USER_SCOPES),
            'state': combined_state,
        }
        query_string = urlencode(params)
        authorization_url = f'{SLACK_AUTH_URL}?{query_string}'
        return authorization_url, combined_state

    async def exchange_code_for_credentials(
        self,
        code: str,
        state: str
    ) -> tuple[str, SlackCredentials]:
        """Exchange authorization code for credentials.
        Args:
            code: Authorization code from OAuth callback
            state: State parameter from OAuth callback
        Returns:
            (user_id, credentials) -- user_id resolved from the
            server-side oauth_state store, never trusted verbatim.
        Raises:
            ValueError: `state` is unknown, expired, already used, or was
                issued for a different provider.
        """
        user_id = oauth_state.consume_state(state, provider='slack')
        if user_id is None:
            raise ValueError('Invalid or expired OAuth state')
        client_id = _get_client_id()
        client_secret = _get_client_secret()
        redirect_uri = _get_redirect_uri()
        data = {
            'code': code,
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_uri': redirect_uri,
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                SLACK_TOKEN_URL,
                data=data,
                headers={'Content-Type': 'application/x-www-form-urlencoded'}
            )
            response.raise_for_status()
            token_data = response.json()
        if not token_data.get('ok'):
            error = token_data.get('error', 'Unknown error')
            raise ValueError(f'Slack OAuth error: {error}')
        authed = token_data.get('authed_user') or {}
        user_token = (authed.get('access_token') or '').strip()
        if not user_token:
            raise ValueError(
                'No Slack user token. Add the search/user scopes to \"User token scopes\" '
                'in your Slack app (not only bot scopes) and connect again. '
                'The Search API needs a user OAuth token (xoxp-).'
            )
        bot_token = (token_data.get('access_token') or '').strip() or user_token
        credentials = SlackCredentials(
            bot_token=bot_token,
            user_token=user_token,
            team_id=token_data['team']['id'],
            team_name=token_data['team']['name'],
            authed_user=authed,
            scope=token_data.get('scope'),
        )
        self.store_credentials(user_id, credentials)
        return user_id, credentials

    def get_credentials(self, user_id: str) -> Optional[SlackCredentials]:
        user_id = credentials_store.resolve_user_id(user_id)
        cached = self._credentials.get(user_id)
        if cached is not None:
            return cached
        uid = credentials_store.coerce_user_id(user_id)
        if uid is None:
            return None
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return None
        row = credentials_store.load_sync(uid, _PROVIDER)
        if row is None:
            return None
        creds = _deserialize(row)
        self._credentials[user_id] = creds
        return creds

    def store_credentials(self, user_id: str, credentials: SlackCredentials):
        user_id = credentials_store.resolve_user_id(user_id)
        self._credentials[user_id] = credentials
        uid = credentials_store.coerce_user_id(user_id)
        if uid is None:
            return
        credentials_store.save_background(user_id=uid, provider=_PROVIDER, **_serialize(credentials))

    def revoke_credentials(self, user_id: str) -> bool:
        """Remove from cache and drop the DB row."""
        user_id = credentials_store.resolve_user_id(user_id)
        if user_id not in self._credentials:
            return False
        del self._credentials[user_id]
        if user_id in self._workspace_info:
            del self._workspace_info[user_id]
        uid = credentials_store.coerce_user_id(user_id)
        if uid is not None:
            credentials_store.delete_background(uid, _PROVIDER)
        return True

    def is_authenticated(self, user_id: str) -> bool:
        """Check if user has valid authentication."""
        creds = self.get_credentials(user_id)
        return creds is not None and creds.valid

    def find_user_id_by_team(self, team_id: str) -> Optional[str]:
        """Return the Clonett user_id that connected the given Slack team.

        Used by the Socket Mode @mention listener: an incoming event only
        carries the Slack team_id, so the Clonett user whose agent should
        answer has to be resolved from it. Single-tenant-per-workspace
        model -- any human in that Slack workspace who @mentions the bot
        acts as that Clonett user's agent, not mapped per Slack user.
        Only scans the in-memory cache (populated by `hydrate_from_db` at
        startup plus any connects since), not the DB, matching every
        other lookup on this manager.
        """
        for user_id, creds in self._credentials.items():
            if creds.team_id == team_id:
                return user_id
        return None

    async def get_workspace_info(self, user_id: str) -> Optional[dict]:
        """Get Slack workspace information for authenticated user.
        Args:
            user_id: User identifier
        Returns:
            Workspace info dict if authenticated, None otherwise
        """
        if user_id in self._workspace_info:
            return self._workspace_info[user_id]
        creds = self.get_credentials(user_id)
        if not creds:
            return None
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    'https://slack.com/api/team.info',
                    headers={'Authorization': f'Bearer {creds.bot_token}'}
                )
            except httpx.HTTPError:
                return None
            response.raise_for_status()
            result = response.json()
        if not result.get('ok'):
            return None
        workspace_info = {
            'team_id': creds.team_id,
            'team_name': creds.team_name,
            'team_domain': result.get('team', {}).get('domain'),
            'scopes': creds.scope,
        }
        self._workspace_info[user_id] = workspace_info
        return workspace_info


slack_auth_manager = SlackAuthManager()
