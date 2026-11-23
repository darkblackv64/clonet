"""Server-side OAuth `state` parameter store.

Every OAuth integration (HubSpot, Salesforce, Notion, Slack, and Google's
shared module for Gmail/Calendar/Drive) used to pack the initiating
user_id directly into the `state` string sent to the provider (e.g.
`f'{user_id}:hubspot'`) and trust it verbatim on the callback. `state` is
round-tripped through the OAuth provider unmodified -- the provider
enforces nothing about what's inside it. That made `state` fully
attacker-controlled: anyone could start their OWN OAuth consent with
their OWN account on the provider's authorize endpoint directly (no need
to go through our `/auth/.../initiate` route at all), hand-craft
`state=<victim_user_id>:hubspot` in that URL, and our callback would bind
the ATTACKER's connected account to the VICTIM's Clonett user -- no victim
interaction needed; the attacker's own browser completes the whole flow
end to end. Every future chat question (and, worse, every write the
victim confirms) for that integration would then operate on the
attacker's account, handing the attacker a live read channel into the
victim's CRM writes. Confirmed via code review across all 6 integrations:
every one of them parsed `user_id = state.split(':')[0]`, with no
server-side record of what `state` value was actually issued.

Fixed with a real random, single-use, short-lived state token issued by
`create_state` and verified by `consume_state`. In-memory only
(consistent with `SalesforceAuthManager._pending_pkce`'s existing
pattern for the same reason: an OAuth consent flow completes in seconds
to a couple of minutes, so losing in-flight state on a process restart
just means redoing the connect click, not a correctness problem worth a
DB table for).
"""

from __future__ import annotations

import secrets
import time
from typing import Optional


_STATE_TTL_SECONDS = 600  # 10 minutes is generous for an OAuth consent screen
_pending: dict[str, tuple[str, str, float]] = {}  # token -> (user_id, provider, created_at)


def create_state(user_id: str, provider: str) -> str:
    """Generate and register a one-time state token for this user+provider."""
    _expire_old()
    token = secrets.token_urlsafe(32)
    _pending[token] = (user_id, provider, time.monotonic())
    return token


def consume_state(token: str, *, provider: str) -> Optional[str]:
    """Validate and burn a state token, returning the real user_id.

    Returns None if the token is unknown, expired, already used, or was
    issued for a different provider -- the caller must treat that as a
    hard failure (reject the callback), never fall back to trusting the
    raw `token` string as if it were a user_id.
    """
    _expire_old()
    entry = _pending.pop(token, None)
    if entry is None:
        return None
    user_id, stored_provider, _created_at = entry
    if stored_provider != provider:
        return None
    return user_id


def _expire_old() -> None:
    cutoff = time.monotonic() - _STATE_TTL_SECONDS
    expired = [tok for tok, (_, _, created_at) in _pending.items() if created_at < cutoff]
    for tok in expired:
        _pending.pop(tok, None)
