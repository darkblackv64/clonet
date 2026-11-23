"""Lead -> Deal conversion.

This is the architectural answer to "is Clonett just a CRM?": a lead is the
pre-meeting backlog entity Clonett owns end to end (verify, enrich,
prioritize, draft, approve, send). A deal is the post-meeting entity the
pre-pivot chat assistant already handles (CRM-context chat, memory). They
are one funnel, not two parallel products — converting a lead creates the
deal it becomes and links the two records together.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Deal
from database.models import Lead
from database.repositories import deals as deals_repo
from database.repositories import leads as leads_repo
from services import deal_memory as deal_memory_service


class LeadAlreadyConvertedError(Exception):
    """The lead already has a linked deal."""


class LeadNotConvertibleError(Exception):
    """The lead is in a terminal state that shouldn't become a deal."""


_NOT_CONVERTIBLE_STATUSES = {'invalid_email', 'do_not_contact', 'converted'}


def _default_deal_name(lead: Lead) -> str:
    if lead.company_name:
        return f'{lead.name} @ {lead.company_name}'
    return lead.name


async def convert_lead_to_deal(
    db: AsyncSession, *, lead: Lead, user_id: UUID
) -> Deal:
    """Create a `Deal` from a lead and link them. Returns the new deal."""
    if lead.status == 'converted' or lead.deal_id is not None:
        raise LeadAlreadyConvertedError(str(lead.id))
    if lead.status in _NOT_CONVERTIBLE_STATUSES:
        raise LeadNotConvertibleError(
            f'Lead is {lead.status}; cannot convert it to a deal'
        )

    # Inherit whatever integrations this user already has connected, and
    # build the first memory snapshot immediately -- a deal used to be
    # born with `data_sources=[]` and no way to edit that afterward in
    # the UI, so every lead-converted deal was permanently stuck showing
    # no CRM/Slack/Gmail context at all. Found via live testing: both
    # real deals in this environment had empty data_sources and
    # memory_updated_at=None since creation.
    data_sources = deal_memory_service.available_sources(str(user_id))
    deal = await deals_repo.create(
        db,
        user_id=user_id,
        name=_default_deal_name(lead),
        company_name=lead.company_name,
        data_sources=data_sources,
    )
    if data_sources and deal.company_name:
        memory = await deal_memory_service.build_memory(
            user_id=str(user_id),
            data_sources=data_sources,
            company_name=deal.company_name,
        )
        deal = await deals_repo.set_memory(db, deal=deal, memory=memory)
    await leads_repo.convert_to_deal(db, lead=lead, deal_id=deal.id)
    return deal
