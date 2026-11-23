"""Application-level encryption for stored OAuth tokens and API keys.

Why: `integration_credentials` holds long-lived refresh tokens for a user's Gmail,
CRM and Slack. Access to them is limited by the API's own checks, but a leaked
database backup or a read-only SQL role would expose them in plain text. With
`CREDENTIALS_ENCRYPTION_KEY` set, token columns hold Fernet ciphertext (AES-128-CBC
plus HMAC-SHA256), so the database alone is not enough to use them.

Format: `enc:v1:<fernet token>` in the text columns; the `extra` JSON (which can hold
client secrets) is stored as `{"_enc": "enc:v1:<fernet token>"}`.

Behaviour:
- Key unset: values are stored as-is (local development) and a warning is logged once.
  Set `REQUIRE_CREDENTIALS_ENCRYPTION=true` in production to make saving refuse instead.
- Rows written before encryption existed read back fine (no prefix = plaintext) and are
  encrypted the next time they are saved, or all at once with
  `scripts/encrypt_existing_credentials.py`.
- Key rotation: `CREDENTIALS_ENCRYPTION_KEY=<new>,<old>`. The first key encrypts; every key
  can decrypt. Re-run the script, then drop the old key.
- Reading ciphertext with no key, or the wrong key, raises `CredentialEncryptionError`
  instead of returning garbage.

Generate a key:  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

from __future__ import annotations

import logging
import os
from typing import Any
from typing import Optional

from cryptography.fernet import Fernet
from cryptography.fernet import InvalidToken
from cryptography.fernet import MultiFernet


logger = logging.getLogger(__name__)

PREFIX = 'enc:v1:'
_EXTRA_KEY = '_enc'
_warned_unencrypted = False


class CredentialEncryptionError(RuntimeError):
    """The stored credential cannot be (de)crypted with the configured key."""


def _keys() -> list[str]:
    raw = os.getenv('CREDENTIALS_ENCRYPTION_KEY', '')
    return [k.strip() for k in raw.split(',') if k.strip()]


def _cipher() -> Optional[MultiFernet]:
    keys = _keys()
    if not keys:
        return None
    try:
        return MultiFernet([Fernet(k.encode()) for k in keys])
    except (ValueError, TypeError) as exc:
        raise CredentialEncryptionError(
            'CREDENTIALS_ENCRYPTION_KEY is not a valid Fernet key '
            '(32 url-safe base64-encoded bytes)'
        ) from exc


def is_enabled() -> bool:
    return bool(_keys())


def _require_or_warn() -> None:
    global _warned_unencrypted
    if os.getenv('REQUIRE_CREDENTIALS_ENCRYPTION', '').lower() in ('1', 'true', 'yes'):
        raise CredentialEncryptionError(
            'REQUIRE_CREDENTIALS_ENCRYPTION is set but CREDENTIALS_ENCRYPTION_KEY is not'
        )
    if not _warned_unencrypted:
        _warned_unencrypted = True
        logger.warning(
            'CREDENTIALS_ENCRYPTION_KEY is not set: OAuth tokens are stored in plain text. '
            'Set it before running with real users.'
        )


def encrypt(value: Optional[str]) -> Optional[str]:
    """Return `value` encrypted (or unchanged when no key is configured)."""
    if value is None or value.startswith(PREFIX):
        return value
    cipher = _cipher()
    if cipher is None:
        _require_or_warn()
        return value
    return PREFIX + cipher.encrypt(value.encode()).decode()


def decrypt(value: Optional[str]) -> Optional[str]:
    """Return plaintext for a stored value; legacy plaintext passes through."""
    if value is None or not value.startswith(PREFIX):
        return value
    cipher = _cipher()
    if cipher is None:
        raise CredentialEncryptionError(
            'a stored credential is encrypted but CREDENTIALS_ENCRYPTION_KEY is not set'
        )
    try:
        return cipher.decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken as exc:
        raise CredentialEncryptionError(
            'could not decrypt a stored credential: wrong CREDENTIALS_ENCRYPTION_KEY?'
        ) from exc


def encrypt_extra(extra: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Wrap the whole `extra` dict as one ciphertext (or return it unchanged)."""
    import json

    if not extra or _EXTRA_KEY in extra:
        return extra or None
    cipher = _cipher()
    if cipher is None:
        _require_or_warn()
        return extra
    return {_EXTRA_KEY: PREFIX + cipher.encrypt(json.dumps(extra).encode()).decode()}


def decrypt_extra(extra: Optional[dict[str, Any]]) -> dict[str, Any]:
    import json

    if not extra:
        return {}
    if _EXTRA_KEY not in extra:
        return extra
    plain = decrypt(extra[_EXTRA_KEY])
    return json.loads(plain) if plain else {}
