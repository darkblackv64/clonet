import asyncio
from typing import Optional

import httpx

from integrations import credentials_store


async def _fetch_stripe_account(api_key: str) -> dict:
    """Fetch Stripe account for the given API key. Raises on error."""
    async with httpx.AsyncClient() as client:
        response = await client.get(
            'https://api.stripe.com/v1/account',
            headers={'Authorization': f'Bearer {api_key}'}
        )
        response.raise_for_status()
        return response.json()


class StripeCredentials:
    def __init__(self, api_key: str):
        self.api_key = api_key

    @property
    def valid(self) -> bool:
        return bool(self.api_key)


_PROVIDER = 'stripe'


def _serialize(creds: StripeCredentials, account_info: Optional[dict] = None) -> dict:
    return {
        'access_token': creds.api_key,
        'extra': account_info or {},
    }


def _deserialize(row: credentials_store.CredentialRow) -> tuple[StripeCredentials, dict]:
    return StripeCredentials(api_key=row.access_token or ''), (row.extra or {})


class StripeAuthManager:
    def __init__(self):
        self._credentials: dict[str, StripeCredentials] = {}
        self._account_info: dict[str, dict] = {}

    async def hydrate_from_db(self) -> None:
        rows = await credentials_store.load_all(_PROVIDER)
        for row in rows:
            creds, info = _deserialize(row)
            key = str(row.user_id)
            self._credentials[key] = creds
            self._account_info[key] = info

    async def validate_and_store_key(
        self,
        user_id: str,
        api_key: str
    ) -> tuple[bool, Optional[str]]:
        if not api_key or not (api_key.startswith('sk_') or api_key.startswith('rk_')):
            return False, 'Invalid API key format. Must start with sk_ (secret) or rk_ (restricted)'
        try:
            account_data = await _fetch_stripe_account(api_key)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return False, 'Invalid API key'
            if e.response.status_code == 403:
                return False, 'API key does not have sufficient permissions'
            return False, f'Stripe API error: {e.response.status_code}'
        except httpx.HTTPError as e:
            return False, f'Connection error: {str(e)}'
        credentials = StripeCredentials(api_key=api_key)
        account_info = {
            'id': account_data.get('id'),
            'email': account_data.get('email'),
            'business_name': account_data.get('business_profile', {}).get('name'),
            'country': account_data.get('country'),
        }
        user_id = credentials_store.resolve_user_id(user_id)
        self._credentials[user_id] = credentials
        self._account_info[user_id] = account_info
        uid = credentials_store.coerce_user_id(user_id)
        if uid is not None:
            credentials_store.save_background(
                user_id=uid, provider=_PROVIDER, **_serialize(credentials, account_info),
            )
        return True, None

    def get_credentials(self, user_id: str) -> Optional[StripeCredentials]:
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
        creds, info = _deserialize(row)
        self._credentials[user_id] = creds
        self._account_info[user_id] = info
        return creds

    def store_credentials(self, user_id: str, credentials: StripeCredentials):
        user_id = credentials_store.resolve_user_id(user_id)
        self._credentials[user_id] = credentials
        uid = credentials_store.coerce_user_id(user_id)
        if uid is None:
            return
        credentials_store.save_background(
            user_id=uid, provider=_PROVIDER,
            **_serialize(credentials, self._account_info.get(user_id)),
        )

    def revoke_credentials(self, user_id: str) -> bool:
        user_id = credentials_store.resolve_user_id(user_id)
        if user_id not in self._credentials:
            return False
        del self._credentials[user_id]
        if user_id in self._account_info:
            del self._account_info[user_id]
        uid = credentials_store.coerce_user_id(user_id)
        if uid is not None:
            credentials_store.delete_background(uid, _PROVIDER)
        return True

    def is_authenticated(self, user_id: str) -> bool:
        creds = self.get_credentials(user_id)
        return creds is not None and creds.valid

    def get_account_info(self, user_id: str) -> Optional[dict]:
        return self._account_info.get(user_id)

    def get_account_email(self, user_id: str) -> Optional[str]:
        info = self.get_account_info(user_id)
        return info.get('email') if info else None


stripe_auth_manager = StripeAuthManager()
