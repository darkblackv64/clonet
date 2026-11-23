"""Email verification for backlog leads.

Per docs/10-technical-landscape-enrichment-signals.md's resolved
recommendation: ZeroBounce is the right default, but a free syntax +
domain-resolution + disposable-domain check is used as a fallback so the
pipeline still works for anyone without a `ZEROBOUNCE_API_KEY` configured.
Swapping in a paid provider later is a one-function change — see
`_verify_zerobounce` below.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import datetime
from datetime import timezone
from typing import Any

import dns.exception
import dns.resolver
import httpx


log = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_ZEROBOUNCE_URL = 'https://api.zerobounce.net/v2/validate'

# Small, well-known set; not exhaustive. A real deployment should use a
# maintained disposable-domain list or lean on ZeroBounce's own classification.
_DISPOSABLE_DOMAINS = {
    'mailinator.com', 'tempmail.com', 'guerrillamail.com',
    '10minutemail.com', 'throwawaymail.com', 'yopmail.com',
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _domain_resolves(domain: str) -> bool:
    """Blocking DNS lookup — always call via `asyncio.to_thread`.

    True when the domain can receive mail: it publishes an MX record, or (per
    RFC 5321, implicit MX) it has no MX but does have an A/AAAA record. A
    "null MX" (a lone ".") means the domain explicitly accepts no mail.

    Only a definite "no such domain" / "no answer" counts as failure. A DNS
    timeout or resolver error is not evidence the address is bad, so it
    passes -- better to let one bounce teach us than to drop a real lead.
    """
    try:
        try:
            answers = dns.resolver.resolve(domain, 'MX', lifetime=5.0)
            hosts = [str(r.exchange).rstrip('.') for r in answers]
            return any(hosts)
        except dns.resolver.NoAnswer:
            pass  # no MX: fall back to the implicit-MX rule below
        for record_type in ('A', 'AAAA'):
            try:
                dns.resolver.resolve(domain, record_type, lifetime=5.0)
                return True
            except dns.resolver.NoAnswer:
                continue
        return False
    except dns.resolver.NXDOMAIN:
        return False
    except (dns.exception.DNSException, OSError):
        return True


def _verify_free(email: str) -> dict[str, Any]:
    if not _EMAIL_RE.match(email):
        return {'valid': False, 'reason': 'invalid_syntax', 'provider': 'free', 'checked_at': _now_iso()}
    domain = email.rsplit('@', 1)[-1].lower()
    if domain in _DISPOSABLE_DOMAINS:
        return {'valid': False, 'reason': 'disposable_domain', 'provider': 'free', 'checked_at': _now_iso()}
    if not _domain_resolves(domain):
        return {'valid': False, 'reason': 'domain_does_not_resolve', 'provider': 'free', 'checked_at': _now_iso()}
    return {'valid': True, 'reason': 'passed_free_checks', 'provider': 'free', 'checked_at': _now_iso()}


async def _verify_zerobounce(email: str, api_key: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(_ZEROBOUNCE_URL, params={'api_key': api_key, 'email': email})
        response.raise_for_status()
        data = response.json()
    status = data.get('status')
    valid = status in ('valid', 'catch-all')
    return {
        'valid': valid,
        'reason': status or 'unknown',
        'provider': 'zerobounce',
        'checked_at': _now_iso(),
    }


async def verify_email(email: str) -> dict[str, Any]:
    """Return `{valid, reason, provider, checked_at}` for one email address."""
    api_key = os.getenv('ZEROBOUNCE_API_KEY')
    if api_key:
        try:
            return await _verify_zerobounce(email, api_key)
        except Exception as exc:
            log.warning('ZeroBounce lookup failed for %s, falling back to free check: %s', email, exc)
    return await asyncio.to_thread(_verify_free, email)
