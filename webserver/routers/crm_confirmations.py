"""CRM write confirmations API.

Endpoints:
    GET    /api/v1/crm/confirmations               list (optional filters)
    GET    /api/v1/crm/confirmations/{id}          read one
    PATCH  /api/v1/crm/confirmations/{id}          edit a pending draft
    POST   /api/v1/crm/confirmations/{id}/confirm  execute
    POST   /api/v1/crm/confirmations/{id}/cancel   cancel

All are gated by `get_current_user` and scoped to the caller's `user_id`.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from auth import get_current_user
from database import get_db
from database.repositories import crm_audit as crm_audit_repo
from models import CrmConfirmationEditRequest
from models import CrmConfirmationEnvelope
from services import crm_proposals


router = APIRouter()


def _to_response(row, summary: str) -> CrmConfirmationEnvelope:
    """Build the response model, recomputing the human summary each time."""
    return CrmConfirmationEnvelope(
        id=row.id,
        user_id=row.user_id,
        session_id=row.session_id,
        deal_id=row.deal_id,
        lead_id=row.lead_id,
        provider=row.provider,
        action=row.action,
        status=row.status,
        summary=summary,
        payload=row.payload or {},
        result=row.result,
        warnings=crm_proposals.outreach_review_notes(row),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get('/crm/confirmations', response_model=list[CrmConfirmationEnvelope])
async def list_confirmations(
    status_filter: Optional[str] = None,
    session_id: Optional[UUID] = None,
    limit: int = 50,
    offset: int = 0,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CrmConfirmationEnvelope]:
    """List audit rows for the user, newest first.

    Useful filters:
        ?status_filter=pending       -> what still needs a decision
        ?session_id=<uuid>           -> confirmations from one chat
    """
    rows = await crm_audit_repo.list_for_user(
        db,
        user_id=user.user_id,
        status=status_filter,
        session_id=session_id,
        limit=limit,
        offset=offset,
    )
    return [
        _to_response(
            r,
            crm_proposals.build_summary(r.provider, r.action, r.payload or {}),
        )
        for r in rows
    ]


@router.get(
    '/crm/confirmations/{audit_id}',
    response_model=CrmConfirmationEnvelope,
)
async def get_confirmation(
    audit_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CrmConfirmationEnvelope:
    row = await crm_audit_repo.get_for_user(db, audit_id=audit_id, user_id=user.user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Confirmation not found',
        )
    summary = crm_proposals.build_summary(row.provider, row.action, row.payload or {})
    return _to_response(row, summary)


@router.patch(
    '/crm/confirmations/{audit_id}',
    response_model=CrmConfirmationEnvelope,
)
async def edit_confirmation(
    audit_id: UUID,
    payload: CrmConfirmationEditRequest,
    user: CurrentUser = Depends(get_current_user),
) -> CrmConfirmationEnvelope:
    """Revise a still-pending proposal's content (e.g. a draft email's
    subject/body) before confirming it. Only Confirm/Cancel existed
    before this -- changing anything meant cancelling and having the
    agent redraft from scratch."""
    try:
        row = await crm_proposals.edit_proposal(
            audit_id=audit_id, user_id=user.user_id,
            field_updates=payload.payload_updates,
        )
    except crm_proposals.ProposalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Confirmation not found',
        )
    except crm_proposals.ProposalStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    except crm_proposals.ProposalNotEditableError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    summary = crm_proposals.build_summary(row.provider, row.action, row.payload or {})
    return _to_response(row, summary)


@router.post(
    '/crm/confirmations/{audit_id}/confirm',
    response_model=CrmConfirmationEnvelope,
)
async def confirm_and_execute(
    audit_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> CrmConfirmationEnvelope:
    """Run the real CRM call. Returns the updated audit row (executed/failed)."""
    try:
        row = await crm_proposals.execute_proposal(
            audit_id=audit_id, user_id=user.user_id,
        )
    except crm_proposals.ProposalInvalidError as exc:
        # Still pending: the rep can edit the draft and confirm again.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except crm_proposals.ProposalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Confirmation not found',
        )
    except crm_proposals.ProposalStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    summary = crm_proposals.build_summary(row.provider, row.action, row.payload or {})
    return _to_response(row, summary)


@router.post(
    '/crm/confirmations/{audit_id}/cancel',
    response_model=CrmConfirmationEnvelope,
)
async def cancel(
    audit_id: UUID,
    user: CurrentUser = Depends(get_current_user),
) -> CrmConfirmationEnvelope:
    try:
        row = await crm_proposals.cancel_proposal(
            audit_id=audit_id, user_id=user.user_id,
        )
    except crm_proposals.ProposalNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Confirmation not found',
        )
    except crm_proposals.ProposalStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    summary = crm_proposals.build_summary(row.provider, row.action, row.payload or {})
    return _to_response(row, summary)
