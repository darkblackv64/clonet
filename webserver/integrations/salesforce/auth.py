import asyncio
import base64
import hashlib
import os
import secrets
from typing import Optional
from urllib.parse import urlencode

import httpx

from integrations import credentials_store
from services import oauth_state

# Salesforce OAuth2 configuration
SALESFORCE_AUTH_URL = 'https://login.salesforce.com/services/oauth2/authorize'
SALESFORCE_TOKEN_URL = 'https://login.salesforce.com/services/oauth2/token'
SALESFORCE_REVOKE_URL = 'https://login.salesforce.com/services/oauth2/revoke'

# Required scopes for CRM operations
SALESFORCE_SCOPES = [
    'api',
    'refresh_token',
    'offline_access',
]


def _get_client_id() -> str:
    return os.getenv('SALESFORCE_CLIENT_ID', '')


def _get_client_secret() -> str:
    return os.getenv('SALESFORCE_CLIENT_SECRET', '')


def _get_redirect_uri() -> str:
    base_uri = os.getenv(
        'SALESFORCE_REDIRECT_URI',
        'http://localhost:8000/api/v1/auth/salesforce/callback'
    )
    return base_uri


class SalesforceCredentials:
    """Salesforce OAuth2 credentials container."""
    def __init__(
        self,
        access_token: str,
        refresh_token: str,
        instance_url: str,
        token_type: str = 'Bearer'
    ):
        """Initialize Salesforce credentials.
        Args:
            access_token: OAuth2 access token
            refresh_token: OAuth2 refresh token
            instance_url: Salesforce instance URL
            token_type: Token type (default: Bearer)
        """
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.instance_url = instance_url
        self.token_type = token_type

    @property
    def valid(self) -> bool:
        """Check if credentials are valid.
        Returns:
            True if access token and instance URL exist
        """
        return bool(self.access_token and self.instance_url)


_PROVIDER = 'salesforce'


def _serialize(creds: SalesforceCredentials) -> dict:
    return {
        'access_token': creds.access_token,
        'refresh_token': creds.refresh_token,
        'scope': ' '.join(SALESFORCE_SCOPES),
        'extra': {
            'instance_url': creds.instance_url,
            'token_type': creds.token_type,
        },
    }


def _generate_pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge) for the S256 PKCE method.

    Required because this org's Connected App has "Require Proof Key for
    Code Exchange (PKCE)" locked on -- a Salesforce-side security default
    that can't be turned off from the app config, so the client must
    speak PKCE or the authorize request is rejected outright.
    """
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode()
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b'=').decode()
    return verifier, challenge


def _deserialize(row: credentials_store.CredentialRow) -> SalesforceCredentials:
    extra = row.extra or {}
    return SalesforceCredentials(
        access_token=row.access_token or '',
        refresh_token=row.refresh_token or '',
        instance_url=extra.get('instance_url', ''),
        token_type=extra.get('token_type', 'Bearer'),
    )


class SalesforceAuthManager:
    """Manages Salesforce OAuth2 authentication."""
    def __init__(self):
        """Initialize the auth manager with empty credentials store."""
        self._credentials: dict[str, SalesforceCredentials] = {}
        self._user_info: dict[str, dict] = {}
        # code_verifier is single-use and short-lived (one browser redirect
        # round trip), so an in-memory dict keyed by state is enough --
        # no DB persistence needed, same lifetime as the OAuth redirect.
        self._pending_pkce: dict[str, str] = {}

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
            ValueError: If Salesforce credentials are not configured
        """
        client_id = _get_client_id()
        if not client_id:
            raise ValueError(
                'SALESFORCE_CLIENT_ID is not configured. '
                'Please set SALESFORCE_CLIENT_ID in your environment variables.'
            )
        redirect_uri = _get_redirect_uri()
        scopes = ' '.join(SALESFORCE_SCOPES)
        combined_state = state if state else oauth_state.create_state(user_id, 'salesforce')
        code_verifier, code_challenge = _generate_pkce_pair()
        self._pending_pkce[combined_state] = code_verifier
        params = {
            'response_type': 'code',
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'scope': scopes,
            'state': combined_state,
            'code_challenge': code_challenge,
            'code_challenge_method': 'S256',
        }
        query_string = urlencode(params)
        authorization_url = f'{SALESFORCE_AUTH_URL}?{query_string}'
        return authorization_url, combined_state

    async def exchange_code_for_credentials(
        self,
        code: str,
        state: str
    ) -> tuple[str, SalesforceCredentials]:
        """Exchange authorization code for credentials.
        Args:
            code: Authorization code from OAuth callback
            state: State parameter from OAuth callback
        Returns:
            (user_id, credentials) -- user_id resolved from the
            server-side oauth_state store, never trusted verbatim. This
            org's Connected App requires PKCE, which happened to also
            block the naive-state version of this attack (the attacker's
            own code_verifier would never match our `_pending_pkce`
            entry) -- but that's incidental to PKCE's own purpose, not a
            substitute for actually validating `state`, and would stop
            protecting this if PKCE were ever turned off.
        Raises:
            ValueError: `state` is unknown, expired, already used, or was
                issued for a different provider.
        """
        user_id = oauth_state.consume_state(state, provider='salesforce')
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
        code_verifier = self._pending_pkce.pop(state, None)
        if code_verifier:
            data['code_verifier'] = code_verifier

        async with httpx.AsyncClient() as client:
            response = await client.post(
                SALESFORCE_TOKEN_URL,
                data=data,
                headers={'Content-Type': 'application/x-www-form-urlencoded'}
            )
            response.raise_for_status()
            token_data = response.json()

        credentials = SalesforceCredentials(
            access_token=token_data['access_token'],
            refresh_token=token_data['refresh_token'],
            instance_url=token_data['instance_url'],
            token_type=token_data.get('token_type', 'Bearer'),
        )
        self.store_credentials(user_id, credentials)
        return user_id, credentials

    async def refresh_credentials(self, user_id: str) -> Optional[SalesforceCredentials]:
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
                    SALESFORCE_TOKEN_URL,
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
        new_credentials = SalesforceCredentials(
            access_token=token_data['access_token'],
            refresh_token=token_data.get('refresh_token', creds.refresh_token),
            instance_url=token_data.get('instance_url', creds.instance_url),
            token_type=token_data.get('token_type', 'Bearer'),
        )
        self.store_credentials(user_id, new_credentials)
        return new_credentials

    def get_credentials(self, user_id: str) -> Optional[SalesforceCredentials]:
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

    def store_credentials(self, user_id: str, credentials: SalesforceCredentials):
        """Update cache and persist the row."""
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

    async def get_user_info(self, user_id: str) -> Optional[dict]:
        """Get Salesforce user information for authenticated user.
        Args:
            user_id: User identifier
        Returns:
            User info dict if authenticated, None otherwise
        """
        if user_id in self._user_info:
            return self._user_info[user_id]
        creds = self.get_credentials(user_id)
        if not creds:
            return None
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f'{creds.instance_url}/services/oauth2/userinfo',
                    headers={'Authorization': f'{creds.token_type} {creds.access_token}'}
                )
                response.raise_for_status()
                info = response.json()
        except httpx.HTTPError:
            return None
        user_info = {
            'user_id': info.get('user_id'),
            'organization_id': info.get('organization_id'),
            'email': info.get('email'),
            'name': info.get('name'),
            'preferred_username': info.get('preferred_username'),
        }
        self._user_info[user_id] = user_info
        return user_info


# Global auth manager instance
salesforce_auth_manager = SalesforceAuthManager()
