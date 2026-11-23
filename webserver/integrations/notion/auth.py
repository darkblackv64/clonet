import asyncio
import os
from typing import Optional
from urllib.parse import urlencode

import httpx

from integrations import credentials_store
from services import oauth_state

NOTION_AUTH_URL = 'https://api.notion.com/v1/oauth/authorize'
NOTION_TOKEN_URL = 'https://api.notion.com/v1/oauth/token'
NOTION_API_VERSION = '2025-09-03'


def _get_client_id() -> str:
    return os.getenv('NOTION_CLIENT_ID', '')


def _get_client_secret() -> str:
    return os.getenv('NOTION_CLIENT_SECRET', '')


def _get_redirect_uri() -> str:
    base_uri = os.getenv(
        'NOTION_REDIRECT_URI',
        'http://localhost:8000/api/v1/auth/notion/callback'
    )
    return base_uri


class NotionCredentials:
    """Notion OAuth2 credentials container."""

    def __init__(
        self,
        access_token: str,
        bot_id: str,
        workspace_id: str,
        workspace_name: Optional[str] = None,
        workspace_icon: Optional[str] = None,
        owner_type: Optional[str] = None,
        owner_user_id: Optional[str] = None
    ):
        """Initialize Notion credentials.
        Args:
            access_token: OAuth2 access token
            bot_id: Notion bot ID
            workspace_id: Workspace ID
            workspace_name: Workspace name
            workspace_icon: Workspace icon URL
            owner_type: Owner type (user or workspace)
            owner_user_id: Owner user ID if owner_type is user
        """
        self.access_token = access_token
        self.bot_id = bot_id
        self.workspace_id = workspace_id
        self.workspace_name = workspace_name
        self.workspace_icon = workspace_icon
        self.owner_type = owner_type
        self.owner_user_id = owner_user_id

    @property
    def valid(self) -> bool:
        return bool(self.access_token)


_PROVIDER = 'notion'


def _serialize(creds: NotionCredentials) -> dict:
    return {
        'access_token': creds.access_token,
        'extra': {
            'bot_id': creds.bot_id,
            'workspace_id': creds.workspace_id,
            'workspace_name': creds.workspace_name,
            'workspace_icon': creds.workspace_icon,
            'owner_type': creds.owner_type,
            'owner_user_id': creds.owner_user_id,
        },
    }


def _deserialize(row: credentials_store.CredentialRow) -> NotionCredentials:
    extra = row.extra or {}
    return NotionCredentials(
        access_token=row.access_token or '',
        bot_id=extra.get('bot_id', ''),
        workspace_id=extra.get('workspace_id', ''),
        workspace_name=extra.get('workspace_name'),
        workspace_icon=extra.get('workspace_icon'),
        owner_type=extra.get('owner_type'),
        owner_user_id=extra.get('owner_user_id'),
    )


class NotionAuthManager:
    """Manages Notion OAuth2 authentication."""

    def __init__(self):
        """Initialize the auth manager with empty credentials store."""
        self._credentials: dict[str, NotionCredentials] = {}
        self._workspace_info: dict[str, dict] = {}

    async def hydrate_from_db(self) -> None:
        rows = await credentials_store.load_all(_PROVIDER)
        for row in rows:
            creds = _deserialize(row)
            key = str(row.user_id)
            self._credentials[key] = creds
            self._workspace_info[key] = {
                'workspace_id': creds.workspace_id,
                'workspace_name': creds.workspace_name,
                'workspace_icon': creds.workspace_icon,
                'bot_id': creds.bot_id,
            }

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
        """
        client_id = _get_client_id()
        if not client_id:
            raise ValueError(
                'NOTION_CLIENT_ID is not configured. '
                'Please set NOTION_CLIENT_ID in your environment variables.'
            )
        redirect_uri = _get_redirect_uri()
        combined_state = state if state else oauth_state.create_state(user_id, 'notion')
        params = {
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'owner': 'user',
            'state': combined_state,
        }
        query_string = urlencode(params)
        authorization_url = f'{NOTION_AUTH_URL}?{query_string}'
        return authorization_url, combined_state

    async def exchange_code_for_credentials(
        self,
        code: str,
        state: str
    ) -> tuple[str, NotionCredentials]:
        """
        Exchange authorization code for credentials.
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
        user_id = oauth_state.consume_state(state, provider='notion')
        if user_id is None:
            raise ValueError('Invalid or expired OAuth state')
        client_id = _get_client_id()
        client_secret = _get_client_secret()
        redirect_uri = _get_redirect_uri()
        auth = (client_id, client_secret)
        data = {
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': redirect_uri,
        }
        async with httpx.AsyncClient() as client:
            response = await client.post(
                NOTION_TOKEN_URL,
                auth=auth,
                json=data,
                headers={'Content-Type': 'application/json'}
            )
            response.raise_for_status()
            token_data = response.json()

        workspace_data = token_data.get('workspace', {})
        owner_data = token_data.get('owner', {})
        credentials = NotionCredentials(
            access_token=token_data['access_token'],
            bot_id=token_data.get('bot_id', ''),
            workspace_id=workspace_data.get('workspace_id', ''),
            workspace_name=workspace_data.get('name'),
            workspace_icon=workspace_data.get('icon'),
            owner_type=owner_data.get('type'),
            owner_user_id=owner_data.get('user', {}).get('id') if owner_data.get('type') == 'user' else None,
        )
        self.store_credentials(user_id, credentials)
        return user_id, credentials

    def get_credentials(self, user_id: str) -> Optional[NotionCredentials]:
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
        self._workspace_info[user_id] = {
            'workspace_id': creds.workspace_id,
            'workspace_name': creds.workspace_name,
            'workspace_icon': creds.workspace_icon,
            'bot_id': creds.bot_id,
        }
        return creds

    def store_credentials(self, user_id: str, credentials: NotionCredentials):
        user_id = credentials_store.resolve_user_id(user_id)
        self._credentials[user_id] = credentials
        self._workspace_info[user_id] = {
            'workspace_id': credentials.workspace_id,
            'workspace_name': credentials.workspace_name,
            'workspace_icon': credentials.workspace_icon,
            'bot_id': credentials.bot_id,
        }
        uid = credentials_store.coerce_user_id(user_id)
        if uid is None:
            return
        credentials_store.save_background(user_id=uid, provider=_PROVIDER, **_serialize(credentials))

    def revoke_credentials(self, user_id: str) -> bool:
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
        creds = self.get_credentials(user_id)
        return creds is not None and creds.valid

    def get_workspace_info(self, user_id: str) -> Optional[dict]:
        return self._workspace_info.get(user_id)

    def get_workspace_name(self, user_id: str) -> Optional[str]:
        info = self.get_workspace_info(user_id)
        return info.get('workspace_name') if info else None


notion_auth_manager = NotionAuthManager()
