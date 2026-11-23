import os
from functools import lru_cache
from typing import Any
from typing import Optional
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi import HTTPException
from fastapi import status
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security import HTTPBearer
from pydantic import BaseModel


_bearer_scheme = HTTPBearer(auto_error=True)
_optional_bearer_scheme = HTTPBearer(auto_error=False)

_SUPPORTED_ALGORITHMS = ['ES256', 'RS256', 'HS256']


class CurrentUser(BaseModel):
    """Authenticated user extracted from a Supabase JWT."""

    user_id: UUID
    email: Optional[str] = None
    role: Optional[str] = None
    # True only when the login provider vouches that this person controls `email`
    # (Supabase sets it after email confirmation or for OAuth sign-ins). Anything that
    # trusts the address, such as an invite meant for one email, must check it.
    email_verified: bool = False


def _get_supabase_url() -> str:
    url = os.getenv('SUPABASE_URL')
    if not url:
        raise RuntimeError(
            'SUPABASE_URL is not configured. '
            'Copy it from Supabase Dashboard > Settings > API (Project URL).'
        )
    return url.rstrip('/')


def _get_hs256_secret() -> Optional[str]:
    """Optional legacy HS256 shared secret. Only used as a fallback."""
    return os.getenv('SUPABASE_JWT_SECRET') or None


@lru_cache(maxsize=1)
def _get_jwks_client() -> jwt.PyJWKClient:
    jwks_url = f'{_get_supabase_url()}/auth/v1/.well-known/jwks.json'
    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)


def _resolve_verification_key(token: str) -> tuple[Any, list[str]]:
    """Pick the right verification key + allowed algs for a given token.

    - Asymmetric tokens (ES256/RS256): look up by `kid` in the JWKS.
    - Legacy HS256 tokens: use the shared secret from env (if configured).
    """
    try:
        unverified_header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f'Invalid token: {exc}',
        )
    alg = unverified_header.get('alg')
    if alg == 'HS256':
        secret = _get_hs256_secret()
        if not secret:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail='Token is HS256 but SUPABASE_JWT_SECRET is not configured',
            )
        return secret, ['HS256']
    client = _get_jwks_client()
    try:
        signing_key = client.get_signing_key_from_jwt(token)
    except jwt.PyJWKClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f'Unable to resolve signing key: {exc}',
        )
    return signing_key.key, [a for a in _SUPPORTED_ALGORITHMS if a != 'HS256']


def _decode_supabase_jwt(token: str) -> dict[str, Any]:
    """Validate signature/expiry and return the decoded JWT payload."""
    key, algorithms = _resolve_verification_key(token)
    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=algorithms,
            audience='authenticated',
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Token expired')
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f'Invalid token: {exc}')
    return payload


def _payload_to_user(payload: dict[str, Any]) -> CurrentUser:
    sub = payload.get('sub')
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Invalid token: missing sub claim',
        )
    try:
        user_uuid = UUID(sub)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Invalid token: sub claim is not a UUID',
        )
    metadata = payload.get('user_metadata') or {}
    return CurrentUser(
        user_id=user_uuid,
        email=payload.get('email'),
        role=payload.get('role'),
        email_verified=bool(payload.get('email_verified') or metadata.get('email_verified')),
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> CurrentUser:
    """Resolve the current user from the `Authorization: Bearer <jwt>` header."""
    payload = _decode_supabase_jwt(credentials.credentials)
    return _payload_to_user(payload)


async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer_scheme),
) -> Optional[CurrentUser]:
    """Same as `get_current_user` but returns None instead of 401 when absent."""
    if credentials is None:
        return None
    payload = _decode_supabase_jwt(credentials.credentials)
    return _payload_to_user(payload)
