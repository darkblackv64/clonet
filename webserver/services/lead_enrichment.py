"""Lead enrichment: the "research_summary" stage of docs/02-product-architecture.md's

pipeline (`ingest -> verify_list -> enrich -> research_summary -> draft_email`).

Reuses the existing Tavily-backed deep-research agent (`agents.deep_research`)
rather than standing up a second research path — the docs treat "research
quality is the product" as the whole point, so the most capable research tool
already in the codebase is the right one to point at a lead, not a cheaper
one built just for this.

Firmographic/contact enrichment (Apollo, Hunter, etc.) is a separate,
not-yet-wired decision — see docs/10-technical-landscape-enrichment-signals.md.
This module only covers the web-research half.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Optional

from agents.deep_research import deep_research


log = logging.getLogger(__name__)

_RESEARCH_TIMEOUT_SECONDS = 90.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_query(*, name: str, company_name: str) -> str:
    return (
        f'Research {name} at {company_name} for a B2B sales outreach email. '
        'Find: what the company does, their likely role/seniority, and any '
        'recent news or signals (funding, hiring, product launches, posts) '
        'specific enough to avoid a generic-sounding email. '
        'Keep the answer under 200 words, factual, no filler.'
    )


async def enrich_lead(*, name: str, company_name: Optional[str]) -> dict[str, Any]:
    """Return a research snapshot: `{summary, generated_at}` or `{error, generated_at}`.

    Skips (rather than fails) when there's no company name to scope the
    search against — matching `deal_memory.build_memory`'s same guard.
    """
    if not company_name:
        return {'error': 'no company_name on lead; research skipped', 'generated_at': _now_iso()}

    query = _build_query(name=name, company_name=company_name)
    try:
        summary = await asyncio.wait_for(
            asyncio.to_thread(deep_research.func, query),
            timeout=_RESEARCH_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        log.warning('lead_enrichment: research timed out for %s at %s', name, company_name)
        return {'error': 'timeout', 'generated_at': _now_iso()}
    except Exception as exc:
        log.exception('lead_enrichment: research failed for %s at %s', name, company_name)
        return {'error': str(exc)[:300], 'generated_at': _now_iso()}
    return {'summary': summary, 'generated_at': _now_iso()}
