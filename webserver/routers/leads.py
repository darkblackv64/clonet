"""Leads pipeline API.

Implements the backlog half of docs/02-product-architecture.md's pipeline:

    ingest -> verify_list -> enrich -> prioritize -> draft_email
        -> [human approval, handled by /crm/confirmations] -> send -> monitor

Endpoints:
    POST   /leads/import              CSV backlog import
    GET    /leads                     list, prioritized queue first
    GET    /leads/{id}                one lead + its message thread
    POST   /leads/verify              verify every 'new' lead (email check)
    POST   /leads/prioritize          rescore every 'ready' lead
    POST   /leads/{id}/enrich         run research for one lead
    POST   /leads/{id}/draft          draft an initial or follow-up email
    POST   /leads/{id}/check-replies  check this lead's thread for new replies
    POST   /leads/check-replies       check every 'sent' lead's thread (bulk)
    POST   /leads/{id}/do-not-contact opt a lead out permanently
    POST   /leads/{id}/convert-to-deal create the deal this lead became
    DELETE /leads/{id}                remove a lead

All gated by `get_current_user` and scoped to the caller's `user_id`, same
as every other router in this app.
"""

import asyncio
import logging
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import UploadFile
from fastapi import status
from openai import AuthenticationError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from auth import get_current_user
from database import get_db
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo
from models import DealResponse
from routers import deals as deals_router
from models import LeadBulkReplyCheckResult
from models import LeadDecisionRequest
from models import LeadDraftRequest
from models import LeadImportResult
from models import LeadMessageResponse
from models import LeadOutreachStats
from models import LeadReplyCheckResult
from models import LeadResponse
from models import LeadVerifyResult
from models import LeadWithMessages
from services import lead_conversion
from services import lead_drafting
from services import lead_enrichment
from services import lead_import
from services import lead_prioritization
from services import lead_reply_sync
from services import lead_verification
from services.rate_limit import rate_limit


router = APIRouter()

_VERIFY_CONCURRENCY = 10
log = logging.getLogger(__name__)


@router.post('/leads/import', response_model=LeadImportResult, dependencies=[Depends(rate_limit('lead_import', 10, 60))])
async def import_leads(
    file: UploadFile,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadImportResult:
    """Upload a backlog CSV. Columns are matched by common header names

    (name, company, email, phone); anything else is kept per-row in
    `raw_data`. Duplicate emails (in-file or already-imported) are counted,
    not treated as errors.
    """
    raw = await file.read()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='File is not valid UTF-8 text. Export the CSV with UTF-8 encoding.',
        )
    return await lead_import.import_csv(db, user_id=user.user_id, csv_text=text)


@router.get('/leads', response_model=list[LeadResponse])
async def list_leads(
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LeadResponse]:
    """List the backlog, prioritized queue first (see `services.lead_prioritization`)."""
    rows = await leads_repo.list_for_user(
        db, user_id=user.user_id, status=status_filter, limit=limit, offset=offset
    )
    return [LeadResponse.model_validate(r) for r in rows]


@router.get('/leads/stats', response_model=LeadOutreachStats)
async def outreach_stats(
    since: datetime | None = None,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadOutreachStats:
    """How the user's outreach is doing: contacted, replied, positive, opted out.

    Declared before `/leads/{lead_id}`, or "stats" would be read as a lead id.
    """
    return LeadOutreachStats(**await leads_repo.outreach_stats(db, user_id=user.user_id, since=since))


@router.post('/leads/verify', response_model=LeadVerifyResult, dependencies=[Depends(rate_limit('lead_ai', 30, 60))])
async def verify_leads(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadVerifyResult:
    """Verify every lead still in status='new'. Invalid addresses move to

    'invalid_email' and are excluded from drafting/sending; valid ones move
    to 'ready' for enrichment + prioritization.
    """
    pending = await leads_repo.list_by_status_for_user(db, user_id=user.user_id, statuses=['new'])
    # Checks are network-bound (DNS or an API call), so run a bounded number at
    # once; one at a time, a few hundred leads outlast any proxy timeout.
    gate = asyncio.Semaphore(_VERIFY_CONCURRENCY)

    async def check(email: str) -> dict | None:
        async with gate:
            try:
                return await lead_verification.verify_email(email)
            except Exception:
                # One failed lookup must not abort the batch, and must not brand a
                # good lead invalid: leave it 'new' so the next run retries it.
                log.exception('verify_leads: check failed for a lead; leaving it as new')
                return None

    results = await asyncio.gather(*(check(lead.email) for lead in pending))

    valid_count = 0
    invalid_count = 0
    updated: list[LeadResponse] = []
    for lead, result in zip(pending, results):
        if result is None:
            continue
        new_status = 'ready' if result['valid'] else 'invalid_email'
        updated_lead = await leads_repo.set_verification(
            db, lead=lead, verification=result, status=new_status
        )
        if result['valid']:
            valid_count += 1
        else:
            invalid_count += 1
        updated.append(LeadResponse.model_validate(updated_lead))
    return LeadVerifyResult(
        checked=valid_count + invalid_count, valid=valid_count, invalid=invalid_count, leads=updated
    )


@router.post('/leads/prioritize', response_model=list[LeadResponse])
async def prioritize_leads(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LeadResponse]:
    """Rescore every lead in status='ready' (see `services.lead_prioritization`)."""
    updated = await lead_prioritization.prioritize_leads(db, user_id=user.user_id)
    return [LeadResponse.model_validate(lead) for lead in updated]


@router.get('/leads/{lead_id}', response_model=LeadWithMessages)
async def get_lead(
    lead_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadWithMessages:
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    messages = await lead_messages_repo.list_for_lead(db, lead_id=lead_id, user_id=user.user_id)
    return LeadWithMessages(
        **LeadResponse.model_validate(lead).model_dump(),
        messages=[LeadMessageResponse.model_validate(m) for m in messages],
    )


@router.post('/leads/{lead_id}/enrich', response_model=LeadResponse, dependencies=[Depends(rate_limit('lead_ai', 30, 60))])
async def enrich_lead(
    lead_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Run web research for one lead and store the resulting snapshot."""
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    research = await lead_enrichment.enrich_lead(name=lead.name, company_name=lead.company_name)
    updated = await leads_repo.set_research(db, lead=lead, research=research)
    return LeadResponse.model_validate(updated)


@contextmanager
def _ai_provider_errors():
    """Turn an AI-provider failure into a readable 502.

    An uncaught exception becomes a bare 500 with no CORS headers, which the
    browser reports only as "Failed to fetch" -- the user can't tell a dead API
    key from a network problem.
    """
    try:
        yield
    except AuthenticationError as exc:
        log.exception('AI provider rejected the API key')
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail='The AI provider rejected the server API key. Check OPENROUTER_API_KEY.',
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        log.exception('AI drafting failed')
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f'Drafting failed ({type(exc).__name__}). Try again; if it keeps failing, check the server log.',
        ) from exc


@router.post('/leads/{lead_id}/draft', response_model=LeadMessageResponse, dependencies=[Depends(rate_limit('lead_ai', 30, 60))])
async def draft_for_lead(
    lead_id: UUID,
    payload: LeadDraftRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadMessageResponse:
    """Draft an initial or follow-up email and open the approval gate for it.

    The resulting draft is never sent here — confirm/cancel it via
    `POST /crm/confirmations/{id}/confirm` (or `/cancel`), same as every
    other agent-proposed write.
    """
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    if lead.status in ('invalid_email', 'do_not_contact', 'awaiting_decision'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Lead is {lead.status}; cannot draft outreach to it',
        )
    with _ai_provider_errors():
        message = await lead_drafting.generate_draft(
            db, lead=lead, user_id=user.user_id, kind=payload.kind
        )
    return LeadMessageResponse.model_validate(message)


@router.post('/leads/{lead_id}/check-replies', response_model=LeadReplyCheckResult)
async def check_lead_replies(
    lead_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadReplyCheckResult:
    """Check this lead's Gmail thread for new replies.

    If a new reply is found, it's classified and — depending on what it
    says — a response draft (and, for a confirmed meeting time, a calendar
    event proposal) is created, both pending approval like any other
    agent-proposed write. Does nothing if nothing has been sent to this
    lead yet (no thread to check).
    """
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    new_messages = await lead_reply_sync.sync_lead_replies(db, lead=lead, user_id=user.user_id)
    refreshed = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    return LeadReplyCheckResult(
        new_messages=[LeadMessageResponse.model_validate(m) for m in new_messages],
        lead=LeadResponse.model_validate(refreshed),
    )


@router.post('/leads/check-replies', response_model=LeadBulkReplyCheckResult)
async def check_all_replies(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadBulkReplyCheckResult:
    """Check every one of the caller's `sent`-status leads for new replies."""
    pending = await leads_repo.list_by_status_for_user(db, user_id=user.user_id, statuses=['sent'])
    with_new_replies = 0
    for lead in pending:
        new_messages = await lead_reply_sync.sync_lead_replies(db, lead=lead, user_id=user.user_id)
        if new_messages:
            with_new_replies += 1
    return LeadBulkReplyCheckResult(
        leads_checked=len(pending), leads_with_new_replies=with_new_replies
    )


@router.post('/leads/{lead_id}/do-not-contact', response_model=LeadResponse)
async def do_not_contact(
    lead_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Permanently opt a lead out of future drafts/sends."""
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    updated = await leads_repo.update_status(db, lead=lead, status='do_not_contact')
    return LeadResponse.model_validate(updated)


@router.post('/leads/{lead_id}/decision', response_model=LeadResponse)
async def decide_paused_lead(
    lead_id: UUID,
    payload: LeadDecisionRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Resolve a lead paused after a "no"-looking reply: stop, or keep going."""
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    if lead.status != 'awaiting_decision':
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='This lead is not waiting for a decision',
        )
    if payload.action == 'stop':
        updated = await leads_repo.set_review_decision(
            db, lead=lead, decision='stopped', status='do_not_contact'
        )
        return LeadResponse.model_validate(updated)
    # Keep going: it was already a project, or it becomes one now.
    updated = await leads_repo.set_review_decision(
        db, lead=lead, decision='continued',
        status='converted' if lead.deal_id else 'replied',
    )
    if updated.deal_id is None:
        try:
            await lead_conversion.convert_lead_to_deal(db, lead=updated, user_id=user.user_id)
        except lead_conversion.LeadAlreadyConvertedError:
            pass
        updated = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    return LeadResponse.model_validate(updated)


@router.post('/leads/{lead_id}/convert-to-deal', response_model=DealResponse)
async def convert_lead_to_deal(
    lead_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DealResponse:
    """Create the deal this lead became (e.g. after a meeting is booked) and

    link them. The lead moves to status='converted'. A lead can only be
    converted once; invalid/do-not-contact leads can't be converted at all.
    """
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    try:
        deal = await lead_conversion.convert_lead_to_deal(db, lead=lead, user_id=user.user_id)
    except lead_conversion.LeadAlreadyConvertedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail='Lead is already converted to a deal'
        )
    except lead_conversion.LeadNotConvertibleError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return await deals_router._to_response(db, deal, user.user_id)


@router.delete('/leads/{lead_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_lead(
    lead_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    lead = await leads_repo.get_for_user(db, lead_id=lead_id, user_id=user.user_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Lead not found')
    # The do_not_contact row IS the suppression list: CSV import skips emails
    # already in the backlog, so deleting it would let the next import bring
    # back someone who asked not to be contacted.
    if lead.status == 'do_not_contact':
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='Do-not-contact leads are kept so a later import never contacts them again.',
        )
    await crm_audit_repo.cancel_pending_for_lead(db, lead_id=lead_id, user_id=user.user_id)
    await leads_repo.delete_for_user(db, lead_id=lead_id, user_id=user.user_id)
