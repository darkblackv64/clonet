"""Lead prioritization heuristic.

Deliberately simple per docs/03-mvp-scope-and-decisions.md: "v1 uses a
simple heuristic (e.g. oldest untouched lead + basic ICP fit) rather than a
trained/weighted scorer, since real backlog field richness isn't known yet."
This is a placeholder to revisit once real backlog data exists — see
docs/06-open-questions-and-risks.md.
"""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Lead
from database.repositories import leads as leads_repo


# "Ready" leads are the only ones eligible for prioritization — anything
# earlier (new/invalid_email) or later (drafted onward) in the pipeline has
# already been ordered by its own stage.
_PRIORITIZABLE_STATUS = 'ready'

_ICP_FIT_BONUS = 5.0       # has a company name -> enough to personalize at all
_RESEARCH_BONUS = 2.0      # enrichment succeeded -> even more to work with


def score_lead(lead: Lead, *, now: datetime) -> float:
    """Higher score = work this lead sooner.

    Score = days since the lead entered the backlog (staleness) + a flat
    bonus for having a company name (basic ICP fit) + a smaller bonus for
    having a completed research summary (more ready to draft well).
    """
    created_at = lead.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    days_old = max((now - created_at).total_seconds() / 86400, 0.0)

    score = days_old
    if lead.company_name:
        score += _ICP_FIT_BONUS
    if lead.research and isinstance(lead.research, dict) and lead.research.get('summary'):
        score += _RESEARCH_BONUS
    return score


async def prioritize_leads(db: AsyncSession, *, user_id: UUID) -> list[Lead]:
    """Score every `ready` lead for `user_id` and persist the result.

    Returns the updated leads. Safe to call repeatedly (e.g. on a schedule,
    or after every enrichment run) — it only ever recomputes, never drifts.
    """
    leads = await leads_repo.list_by_status_for_user(
        db, user_id=user_id, statuses=[_PRIORITIZABLE_STATUS]
    )
    now = datetime.now(timezone.utc)
    updated: list[Lead] = []
    for lead in leads:
        score = score_lead(lead, now=now)
        updated.append(await leads_repo.set_priority_score(db, lead=lead, score=score))
    return updated
