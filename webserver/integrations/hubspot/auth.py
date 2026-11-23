import asyncio
import os
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Optional
from urllib.parse import urlencode

import httpx

from integrations import credentials_store
from services import oauth_state

# HubSpot OAuth2 configuration
HUBSPOT_AUTH_URL = 'https://app.hubspot.com/oauth/authorize'
HUBSPOT_TOKEN_URL = 'https://api.hubapi.com/oauth/v1/token'

# Required scopes for CRM operations
HUBSPOT_SCOPES = [
    'crm.objects.contacts.read',
    'crm.objects.contacts.write',
    'crm.objects.deals.read',
    'crm.objects.deals.write',
    'crm.objects.companies.read',
    'crm.objects.companies.write',
]


def _get_client_id() -> str:
    """Get HubSpot client ID from environment.

    Returns:
        HubSpot client ID
    """
    return os.getenv('HUBSPOT_CLIENT_ID', '')


def _get_client_secret() -> str:
    """Get HubSpot client secret from environment.

    Returns:
        HubSpot client secret
    """
    return os.getenv('HUBSPOT_CLIENT_SECRET', '')


def _get_redirect_uri() -> str:
    """Get redirect URI for HubSpot OAuth callback.

    Returns:
        Redirect URI
    """
    base_uri = os.getenv(
        'HUBSPOT_REDIRECT_URI',
        'http://localhost:8000/api/v1/auth/hubspot/callback'
    )
    return base_uri


class HubSpotCredentials:
    """HubSpot OAuth2 credentials container."""

    def __init__(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: int,
        token_type: str = 'bearer'
    ):
        """Initialize HubSpot credentials.

        Args:
            access_token: OAuth2 access token
            refresh_token: OAuth2 refresh token
            expires_in: Token expiration time in seconds
            token_type: Token type (default: bearer)
        """
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.expires_in = expires_in
        self.token_type = token_type

    @property
    def valid(self) -> bool:
        """Check if credentials are valid.

        Returns:
            True if access token exists
        """
        return bool(self.access_token)


_PROVIDER = 'hubspot'


def _serialize(credentials: HubSpotCredentials) -> dict:
    """Flatten a HubSpotCredentials into the `integration_credentials` columns."""
    expires_at = None
    if credentials.expires_in:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=credentials.expires_in)
    return {
        'access_token': credentials.access_token,
        'refresh_token': credentials.refresh_token,
        'expires_at': expires_at,
        'scope': ' '.join(HUBSPOT_SCOPES),
        'extra': {'token_type': credentials.token_type},
    }


def _deserialize(row: credentials_store.CredentialRow) -> HubSpotCredentials:
    """Rebuild a HubSpotCredentials from a DB row."""
    expires_in = 0
    if row.expires_at is not None:
        now = datetime.now(timezone.utc)
        if row.expires_at.tzinfo is None:
            expires_in = max(0, int((row.expires_at.replace(tzinfo=timezone.utc) - now).total_seconds()))
        else:
            expires_in = max(0, int((row.expires_at - now).total_seconds()))
    token_type = (row.extra or {}).get('token_type', 'bearer')
    return HubSpotCredentials(
        access_token=row.access_token or '',
        refresh_token=row.refresh_token or '',
        expires_in=expires_in,
        token_type=token_type,
    )


class HubSpotAuthManager:
    """Manages HubSpot OAuth2 authentication."""

    def __init__(self):
        """Initialize the auth manager with empty credentials store."""
        self._credentials: dict[str, HubSpotCredentials] = {}
        self._user_info: dict[str, dict] = {}

    async def hydrate_from_db(self) -> None:
        """Preload the in-memory cache from `integration_credentials`."""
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
            ValueError: If HubSpot credentials are not configured
        """
        client_id = _get_client_id()
        if not client_id:
            raise ValueError(
                'HUBSPOT_CLIENT_ID is not configured. '
                'Please set HUBSPOT_CLIENT_ID in your environment variables.'
            )

        redirect_uri = _get_redirect_uri()
        scopes = ' '.join(HUBSPOT_SCOPES)

        combined_state = state if state else oauth_state.create_state(user_id, 'hubspot')

        params = {
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'scope': scopes,
            'state': combined_state,
        }

        query_string = urlencode(params)
        authorization_url = f'{HUBSPOT_AUTH_URL}?{query_string}'

        return authorization_url, combined_state

    async def exchange_code_for_credentials(
        self,
        code: str,
        state: str
    ) -> tuple[str, HubSpotCredentials]:
        """Exchange authorization code for credentials.

        Args:
            code: Authorization code from OAuth callback
            state: State parameter from OAuth callback

        Returns:
            (user_id, credentials) -- user_id is resolved from `state` via
            the server-side `oauth_state` store, never trusted verbatim
            from the caller (see services/oauth_state.py for why).

        Raises:
            ValueError: `state` is unknown, expired, already used, or was
                issued for a different provider.
        """
        user_id = oauth_state.consume_state(state, provider='hubspot')
        if user_id is None:
            raise ValueError('Invalid or expired OAuth state')
        client_id = _get_client_id()
        client_secret = _get_client_secret()
        redirect_uri = _get_redirect_uri()

        data = {
            'grant_type': 'authorization_code',
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_uri': redirect_uri,
            'code': code,
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                HUBSPOT_TOKEN_URL,
                data=data,
                headers={'Content-Type': 'application/x-www-form-urlencoded'}
            )
            response.raise_for_status()
            token_data = response.json()

        credentials = HubSpotCredentials(
            access_token=token_data['access_token'],
            refresh_token=token_data['refresh_token'],
            expires_in=token_data['expires_in'],
            token_type=token_data.get('token_type', 'bearer'),
        )

        self.store_credentials(user_id, credentials)

        return user_id, credentials

    async def refresh_credentials(self, user_id: str) -> Optional[HubSpotCredentials]:
        """Refresh expired credentials.

        Args:
            user_id: User identifier

        Returns:
            Refreshed credentials or None if refresh fails
        """
        user_id = credentials_store.resolve_user_id(user_id)
        creds = self._credentials.get(user_id)
        if not creds or not creds.refresh_token:
            return None

        client_id = _get_client_id()
        client_secret = _get_client_secret()

        data = {
            'grant_type': 'refresh_token',
            'client_id': client_id,
            'client_secret': client_secret,
            'refresh_token': creds.refresh_token,
        }

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    HUBSPOT_TOKEN_URL,
                    data=data,
                    headers={'Content-Type': 'application/x-www-form-urlencoded'}
                )
                response.raise_for_status()
                token_data = response.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (400, 401):
                # invalid_grant: refresh token revoked/expired. Retrying can't
                # help, so drop it -- tools then report "not connected" and
                # the chat offers the connect popup.
                self.revoke_credentials(user_id)
            return None
        except httpx.HTTPError:
            return None

        new_credentials = HubSpotCredentials(
            access_token=token_data['access_token'],
            refresh_token=token_data['refresh_token'],
            expires_in=token_data['expires_in'],
            token_type=token_data.get('token_type', 'bearer'),
        )

        self.store_credentials(user_id, new_credentials)
        return new_credentials

    def get_credentials(self, user_id: str) -> Optional[HubSpotCredentials]:
        """Get stored credentials for a user, hydrating the cache if needed."""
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

    def store_credentials(self, user_id: str, credentials: HubSpotCredentials):
        """Update cache and persist the row; idempotent upsert."""
        user_id = credentials_store.resolve_user_id(user_id)
        self._credentials[user_id] = credentials
        uid = credentials_store.coerce_user_id(user_id)
        if uid is None:
            return
        data = _serialize(credentials)
        credentials_store.save_background(user_id=uid, provider=_PROVIDER, **data)

    def revoke_credentials(self, user_id: str) -> bool:
        """Remove from cache and drop the DB row."""
        user_id = credentials_store.resolve_user_id(user_id)
        if user_id not in self._credentials:
            return False

        del self._credentials[user_id]
        if user_id in self._user_info:
            del self._user_info[user_id]

        uid = credentials_store.coerce_user_id(user_id)
        if uid is not None:
            credentials_store.delete_background(uid, _PROVIDER)
        return True

    def is_authenticated(self, user_id: str) -> bool:
        """Check if user has valid authentication.

        Args:
            user_id: User identifier

        Returns:
            True if authenticated, False otherwise
        """
        creds = self.get_credentials(user_id)
        return creds is not None and creds.valid

    async def get_portal_info(self, user_id: str) -> Optional[dict]:
        """Get HubSpot portal information for authenticated user.

        Args:
            user_id: User identifier

        Returns:
            Portal info dict if authenticated, None otherwise
        """
        if user_id in self._user_info:
            return self._user_info[user_id]

        creds = self.get_credentials(user_id)
        if not creds:
            return None

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    'https://api.hubapi.com/oauth/v1/access-tokens/' + creds.access_token
                )
                response.raise_for_status()
                info = response.json()
        except httpx.HTTPError:
            return None

        portal_info = {
            'hub_id': info.get('hub_id'),
            'user': info.get('user'),
            'user_id': info.get('user_id'),
            'app_id': info.get('app_id'),
            'scopes': info.get('scopes', []),
        }

        self._user_info[user_id] = portal_info
        return portal_info


# Global auth manager instance
hubspot_auth_manager = HubSpotAuthManager()



