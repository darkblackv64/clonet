"""Deal memory builder: fetches context snapshots per integration in parallel.

Called when a deal chat's `memory` is still NULL (first user message) or when
the user / agent asks to refresh. Every source is guarded with a timeout and
an error wrapper so a single failure never breaks the full snapshot.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any
from typing import Awaitable
from typing import Optional
from typing import Callable

from integrations.google.auth import google_auth_manager
from integrations.hubspot.auth import hubspot_auth_manager
from integrations.hubspot.service import get_hubspot_service
from integrations.salesforce.auth import salesforce_auth_manager
from integrations.salesforce.service import get_salesforce_service
from integrations.slack.auth import slack_auth_manager
from integrations.slack.service import get_slack_service


log = logging.getLogger(__name__)


SUPPORTED_SOURCES: tuple[str, ...] = ('hubspot', 'salesforce', 'gmail', 'slack')

# Cap each source so memory stays small enough to fit a system prompt.
_PER_SOURCE_TIMEOUT_SECONDS = 12.0


@dataclass(frozen=True)
class SourceResult:
    """Outcome of one memory-source fetch."""

    source: str
    data: dict[str, Any]


def available_sources(user_id: str) -> list[str]:
    """Return the subset of SUPPORTED_SOURCES this user has credentials for.

    Every caller must pass the REAL authenticated user id. This used to
    hardcode the literal string 'default' instead, which no real user's
    credentials are ever stored under (every integration resolves real
    per-user credentials everywhere else in this codebase) -- so this
    always returned an empty list for every real user, meaning the "New
    Project" data-source checkboxes were always empty and every deal's
    memory refresh (manual or via the in-chat refresh_deal_memory tool)
    silently fetched nothing. Found via live testing against the two
    real deals in this environment, both stuck with empty data_sources
    and memory_updated_at=None since creation.
    """
    available: list[str] = []
    if hubspot_auth_manager.is_authenticated(user_id):
        available.append('hubspot')
    if salesforce_auth_manager.is_authenticated(user_id):
        available.append('salesforce')
    if google_auth_manager.is_authenticated('gmail', user_id):
        available.append('gmail')
    if slack_auth_manager.is_authenticated(user_id):
        available.append('slack')
    return available


async def _fetch_hubspot(user_id: str, company_name: str) -> dict[str, Any]:
    service = get_hubspot_service(user_id)
    companies, _ = await service.search_companies(query=company_name, max_results=3)
    deals, more_deals = await service.search_deals(query=company_name, max_results=10)
    contacts, more_contacts = await service.search_contacts(query=company_name, max_results=10)

    # HubSpot's `stage` is a customizable id/label with no built-in
    # "this means closed" flag on the deal itself -- only the pipeline's
    # stage metadata knows that. Resolved once per fetch and merged onto
    # each deal so "is this already closed in HubSpot" never requires
    # guessing from the raw stage string (see get_stage_outcome_map).
    try:
        outcome_map = await service.get_stage_outcome_map()
    except Exception:
        log.exception('deal_memory: hubspot stage outcome lookup failed for company=%s', company_name)
        outcome_map = {}

    deal_dicts = []
    for d in deals:
        dumped = d.model_dump(exclude={'raw_data'})
        outcome = outcome_map.get(d.stage, {})
        dumped['is_closed'] = outcome.get('is_closed')
        dumped['is_won'] = outcome.get('is_won')
        dumped['stage_label'] = outcome.get('stage_label')
        deal_dicts.append(dumped)

    out = {
        'companies': [c.model_dump(exclude={'raw_data'}) for c in companies],
        'deals': deal_dicts,
        'contacts': [c.model_dump(exclude={'raw_data'}) for c in contacts],
    }
    # Say so when the CRM has more than we kept, so nobody mistakes a capped list for the whole picture
    # (found with a real portal: a company with 6 contacts showed 5).
    if more_deals:
        out['deals_truncated'] = True
    if more_contacts:
        out['contacts_truncated'] = True
    return out


async def _fetch_salesforce(user_id: str, company_name: str) -> dict[str, Any]:
    service = get_salesforce_service(user_id)
    accounts, _ = await service.search_accounts(query=company_name, max_results=3)
    opportunities, _ = await service.search_opportunities(query=company_name, max_results=5)
    return {
        'accounts': [a.model_dump(exclude={'raw_data'}) for a in accounts],
        'opportunities': [o.model_dump(exclude={'raw_data'}) for o in opportunities],
    }


async def _fetch_slack(user_id: str, company_name: str) -> dict[str, Any]:
    service = get_slack_service(user_id)
    result = await service.search_messages_by_company(
        company_name=company_name,
        days_back=30,
        count=10,
    )
    return {
        'mentions': [m.model_dump() for m in result.messages],
        'total': result.total,
    }


async def _fetch_gmail(user_id: str, company_name: str) -> dict[str, Any]:
    # The gmail tool layer is sync (googleapiclient); wrap in to_thread.
    from integrations.gmail.tools import gmail_search_emails

    raw = await asyncio.to_thread(
        gmail_search_emails.invoke,
        {'query': company_name, 'max_results': 10, 'user_id': user_id},
    )
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        # The tool returns a plain (non-JSON) string for its "nothing
        # found" case too, not just real errors -- conflating both into
        # an unconditionally-kept 'raw' bucket would mean Gmail's most
        # common outcome (no matching emails) could never be hidden as
        # empty. Only a genuine error string stays as `error`; a benign
        # no-results string becomes a normal empty result like every
        # other source.
        text = str(raw)
        if text.lower().startswith('no emails found'):
            return {'total_results': 0, 'emails': []}
        return {'error': text[:200]}
    return {
        'total_results': parsed.get('total_results', 0),
        'emails': parsed.get('emails', []),
    }


_FETCHERS: dict[str, Callable[[str, str], Awaitable[dict[str, Any]]]] = {
    'hubspot': _fetch_hubspot,
    'salesforce': _fetch_salesforce,
    'slack': _fetch_slack,
    'gmail': _fetch_gmail,
}


async def _safe_fetch(source: str, user_id: str, company_name: str) -> SourceResult:
    """Run a single fetcher with timeout + error isolation."""
    fetcher = _FETCHERS.get(source)
    if fetcher is None:
        return SourceResult(source=source, data={'error': f'unknown source: {source}'})
    try:
        data = await asyncio.wait_for(
            fetcher(user_id, company_name),
            timeout=_PER_SOURCE_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        log.warning('deal_memory: %s timed out for company=%s', source, company_name)
        return SourceResult(source=source, data={'error': 'timeout'})
    except Exception as exc:
        log.exception('deal_memory: %s failed for company=%s', source, company_name)
        return SourceResult(source=source, data={'error': str(exc)[:200]})
    return SourceResult(source=source, data=data)


def _is_empty_result(data: dict[str, Any]) -> bool:
    """Whether a source's fetch found nothing worth keeping.

    Deliberately distinct from an error (`error` key): an error is
    actionable (expired token, rate limit) and must always surface, not
    be hidden as if it were just "nothing relevant here". `raw` means the
    payload didn't parse into the expected shape -- also kept, since we
    can't tell if it's empty.
    """
    if 'error' in data or 'raw' in data:
        return False
    for value in data.values():
        if isinstance(value, list) and value:
            return False
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value:
            return False
    return True


# Sources whose raw content belongs to one person's own accounts. A Project's
# memory is shared with everyone on it, so only a content-free stub is stored
# (docs/12-multiplayer-team-model-plan.md, decision 1). Each person reads
# their own mail and Slack live, with their own credentials, through the
# agent's search tools.
PRIVATE_SOURCES: tuple[str, ...] = ('gmail', 'slack')

_PRIVATE_NOTE = (
    'Content is not stored in the shared Project. Search it live '
    'with your own account when you need it.'
)


def _redact_private(source: str, data: dict[str, Any]) -> dict[str, Any]:
    """Replace a private source's content with a count-only stub. Errors stay
    visible (they are actionable: expired token, rate limit) and an already
    redacted stub is returned unchanged."""
    if source not in PRIVATE_SOURCES or 'error' in data or data.get('private'):
        return data
    if source == 'gmail':
        matches = data.get('total_results') or len(data.get('emails') or [])
    else:
        matches = data.get('total') or len(data.get('mentions') or [])
    return {'private': True, 'matches': int(matches or 0), 'note': _PRIVATE_NOTE}


def scrub_private_sources(memory: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Return `memory` with raw private-source content replaced by stubs.
    Applied when a Project gains a second person, to memory built earlier."""
    if not memory:
        return memory
    return {k: _redact_private(k, v) if isinstance(v, dict) else v for k, v in memory.items()}


def merge_refresh(
    old: Optional[dict[str, Any]], fresh: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """Combine a refresh with what the Project already knows.

    A Project's memory is shared, but a refresh runs with the PERSON'S OWN
    accounts. A teammate who has not connected HubSpot (or whose token expired)
    gets an error for that source; writing it over the shared snapshot would
    wipe the CRM data everyone else relies on. So a source that errored keeps
    its previous good data, and the caller is told which sources were not
    refreshed. A source that errored with nothing good before it stays visible
    as an error, exactly as before.
    """
    merged = dict(fresh)
    kept: list[str] = []
    for source, previous in (old or {}).items():
        new = fresh.get(source)
        previous_is_good = isinstance(previous, dict) and 'error' not in previous
        if previous_is_good and isinstance(new, dict) and 'error' in new:
            merged[source] = previous
            kept.append(source)
    return merged, kept


async def build_memory(
    *,
    user_id: str,
    data_sources: list[str],
    company_name: str,
) -> dict[str, Any]:
    """Fetch the latest snapshot for every requested source in parallel.

    Unknown or unsupported sources are silently skipped. Every connected
    source is always queried (never skipped based on a past empty result
    -- a deal can show up in a new system later in its lifecycle, and
    silently blinding a source would mean missing exactly that). The
    returned dict only keeps sources that found real content or a real
    error; a source that came back genuinely empty is dropped rather than
    shown as a dead "no data" section -- noise reduction without any
    risk of missing future signal, since nothing is ever skipped, only
    hidden after the fact.
    """
    filtered = [s for s in data_sources if s in SUPPORTED_SOURCES]
    if not filtered or not company_name:
        return {}
    results = await asyncio.gather(*(_safe_fetch(s, user_id, company_name) for s in filtered))
    return {
        r.source: _redact_private(r.source, r.data)
        for r in results
        if not _is_empty_result(r.data)
    }
