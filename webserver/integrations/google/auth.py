import asyncio
import logging
import os
from datetime import timezone
from typing import Dict
from typing import List
from typing import Optional

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

from integrations import credentials_store
from services import oauth_state

log = logging.getLogger(__name__)

# Individual scopes per service
GMAIL_SCOPES = ['https://mail.google.com/']
CALENDAR_SCOPES = ['https://www.googleapis.com/auth/calendar']
DRIVE_SCOPES = ['https://www.googleapis.com/auth/drive']

# OAuth2 configuration
OAUTH_CONFIG = {
    'web': {
        'client_id': os.getenv('GOOGLE_CLIENT_ID', ''),
        'client_secret': os.getenv('GOOGLE_CLIENT_SECRET', ''),
        'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
        'token_uri': 'https://oauth2.googleapis.com/token',
    }
}


def _get_redirect_uri(service: str) -> str:
    """Get redirect URI for a specific service.

    Args:
        service: Service name ('gmail', 'calendar', or 'drive')

    Returns:
        Redirect URI for the service
    """
    base_uri = os.getenv(
        'GOOGLE_REDIRECT_URI_BASE',
        'http://localhost:8000/api/v1/auth'
    )
    return f'{base_uri}/{service}/callback'


def _serialize(credentials: Credentials) -> dict:
    """Flatten a google Credentials object into persistence columns."""
    expires_at = None
    if credentials.expiry is not None:
        # google-auth stores `expiry` as a naive UTC datetime; our column
        # is TIMESTAMPTZ, so anchor it to UTC explicitly.
        expires_at = credentials.expiry.replace(tzinfo=timezone.utc)
    scope = ' '.join(credentials.scopes) if credentials.scopes else None
    return {
        'access_token': credentials.token,
        'refresh_token': credentials.refresh_token,
        'expires_at': expires_at,
        'scope': scope,
        'extra': {
            'token_uri': credentials.token_uri,
            'client_id': credentials.client_id,
            'client_secret': credentials.client_secret,
        },
    }


def _deserialize(row: credentials_store.CredentialRow) -> Credentials:
    """Rebuild a google Credentials object from a DB row."""
    extra = row.extra or {}
    scopes = row.scope.split() if row.scope else None
    expiry = None
    if row.expires_at is not None:
        # google-auth expects a naive UTC datetime in `expiry`.
        expiry = row.expires_at.astimezone(timezone.utc).replace(tzinfo=None)
    creds = Credentials(
        token=row.access_token,
        refresh_token=row.refresh_token,
        token_uri=extra.get('token_uri', OAUTH_CONFIG['web']['token_uri']),
        client_id=extra.get('client_id', OAUTH_CONFIG['web']['client_id']),
        client_secret=extra.get('client_secret', OAUTH_CONFIG['web']['client_secret']),
        scopes=scopes,
    )
    creds.expiry = expiry
    return creds


class GoogleAuthManager:
    """Manages Google OAuth2 authentication for individual services."""

    def __init__(self):
        """Initialize the auth manager with empty credentials stores."""
        # Separate credential stores per service
        self.gmail_credentials: Dict[str, Credentials] = {}
        self.calendar_credentials: Dict[str, Credentials] = {}
        self.drive_credentials: Dict[str, Credentials] = {}

    async def hydrate_from_db(self) -> None:
        """Preload every per-service cache from `integration_credentials`."""
        for service in ('gmail', 'calendar', 'drive'):
            rows = await credentials_store.load_all(service)
            store = self._get_credentials_store(service)
            for row in rows:
                store[str(row.user_id)] = _deserialize(row)

    def _get_scopes_for_service(self, service: str) -> List[str]:
        """Get scopes for a specific service.

        Args:
            service: Service name ('gmail', 'calendar', or 'drive')

        Returns:
            List of scopes for the service
        """
        if service == 'gmail':
            return GMAIL_SCOPES
        elif service == 'calendar':
            return CALENDAR_SCOPES
        elif service == 'drive':
            return DRIVE_SCOPES
        else:
            raise ValueError(f'Unknown service: {service}')

    def _get_credentials_store(self, service: str) -> Dict[str, Credentials]:
        """Get credentials store for a specific service.

        Args:
            service: Service name ('gmail', 'calendar', or 'drive')

        Returns:
            Credentials store dictionary
        """
        if service == 'gmail':
            return self.gmail_credentials
        elif service == 'calendar':
            return self.calendar_credentials
        elif service == 'drive':
            return self.drive_credentials
        else:
            raise ValueError(f'Unknown service: {service}')

    def create_authorization_url(
        self,
        service: str,
        user_id: str,
        state: Optional[str] = None
    ) -> tuple[str, str]:
        """Create OAuth2 authorization URL for a specific service.

        Args:
            service: Service name ('gmail', 'calendar', or 'drive')
            user_id: User identifier
            state: Optional state parameter for CSRF protection

        Returns:
            Tuple of (authorization_url, state)
        """
        scopes = self._get_scopes_for_service(service)
        redirect_uri = _get_redirect_uri(service)

        config = {
            'web': {
                **OAUTH_CONFIG['web'],
                'redirect_uris': [redirect_uri]
            }
        }

        flow = Flow.from_client_config(
            config,
            scopes=scopes,
            redirect_uri=redirect_uri
        )

        # Server-side random, single-use state token (see
        # services/oauth_state.py) -- the callback resolves the real
        # user_id from this via oauth_state.consume_state, never by
        # parsing it back out of `state` itself.
        combined_state = oauth_state.create_state(user_id, service) if not state else state

        authorization_url, state = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='false',
            state=combined_state,
            prompt='consent'
        )

        return authorization_url, state

    def exchange_code_for_credentials(
        self,
        service: str,
        code: str,
        state: str,
        granted_scopes: Optional[List[str]] = None
    ) -> tuple[str, Credentials]:
        """Exchange authorization code for credentials.

        Args:
            service: Service name ('gmail', 'calendar', or 'drive')
            code: Authorization code from OAuth callback
            state: State parameter from OAuth callback
            granted_scopes: Optional list of scopes granted by Google

        Returns:
            (user_id, credentials) -- user_id resolved from the
            server-side oauth_state store, never trusted verbatim.

        Raises:
            ValueError: `state` is unknown, expired, already used, or was
                issued for a different service.
        """
        user_id = oauth_state.consume_state(state, provider=service)
        if user_id is None:
            raise ValueError('Invalid or expired OAuth state')
        scopes = granted_scopes if granted_scopes else self._get_scopes_for_service(service)
        redirect_uri = _get_redirect_uri(service)

        config = {
            'web': {
                **OAUTH_CONFIG['web'],
                'redirect_uris': [redirect_uri]
            }
        }

        flow = Flow.from_client_config(
            config,
            scopes=scopes,
            redirect_uri=redirect_uri
        )

        flow.fetch_token(code=code)
        credentials = flow.credentials

        self.store_credentials(service, user_id, credentials)

        return user_id, credentials

    def get_credentials(self, service: str, user_id: str) -> Optional[Credentials]:
        """Get stored credentials for a user and service."""
        user_id = credentials_store.resolve_user_id(user_id)
        store = self._get_credentials_store(service)
        creds = store.get(user_id)

        if creds is None:
            uid = credentials_store.coerce_user_id(user_id)
            if uid is None:
                return None
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                return None
            row = credentials_store.load_sync(uid, service)
            if row is None:
                return None
            creds = _deserialize(row)
            store[user_id] = creds
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                # `invalid_grant`: the refresh token was revoked or expired
                # (e.g. OAuth app in Testing mode, user revoked access). No
                # retry can fix it, so treat the service as disconnected:
                # tools then return their "not connected" error, which
                # makes the chat open the connect popup and resume the
                # request after the user reconnects.
                log.warning(
                    'Google %s refresh failed for user %s, marking disconnected: %s',
                    service, user_id, exc,
                )
                self.revoke_credentials(service, user_id)
                return None
            self.store_credentials(service, user_id, creds)
        return creds

    def store_credentials(self, service: str, user_id: str, credentials: Credentials):
        """Update cache and persist the row."""
        user_id = credentials_store.resolve_user_id(user_id)
        store = self._get_credentials_store(service)
        store[user_id] = credentials
        uid = credentials_store.coerce_user_id(user_id)
        if uid is None:
            return
        credentials_store.save_background(
            user_id=uid, provider=service, **_serialize(credentials),
        )

    def revoke_credentials(self, service: str, user_id: str) -> bool:
        """Remove from cache and drop the DB row."""
        user_id = credentials_store.resolve_user_id(user_id)
        store = self._get_credentials_store(service)
        if user_id not in store:
            return False
        del store[user_id]
        uid = credentials_store.coerce_user_id(user_id)
        if uid is not None:
            credentials_store.delete_background(uid, service)
        return True

    def is_authenticated(self, service: str, user_id: str) -> bool:
        """Check if user has valid authentication for a service.
        Args:
            service: Service name ('gmail', 'calendar', or 'drive')
            user_id: User identifier

        Returns:
            True if authenticated, False otherwise
        """
        creds = self.get_credentials(service, user_id)
        return creds is not None and creds.valid

    def get_user_email(self, service: str, user_id: str) -> Optional[str]:
        """Get authenticated user's email address.
        Args:
            service: Service name ('gmail', 'calendar', or 'drive')
            user_id: User identifier

        Returns:
            Email address if authenticated, None otherwise
        """
        creds = self.get_credentials(service, user_id)
        if not creds:
            return None
        if service == 'gmail':
            gmail_service = build('gmail', 'v1', credentials=creds)
            profile = gmail_service.users().getProfile(userId='me').execute()
            return profile.get('emailAddress')
        if service == 'calendar':
            calendar_service = build('calendar', 'v3', credentials=creds)
            calendar_list = calendar_service.calendarList().get(
                calendarId='primary'
            ).execute()
            return calendar_list.get('id')
        if service == 'drive':
            drive_service = build('drive', 'v3', credentials=creds)
            about = drive_service.about().get(fields='user').execute()
            return about.get('user', {}).get('emailAddress')
        return None


# Global auth manager instance
google_auth_manager = GoogleAuthManager()
