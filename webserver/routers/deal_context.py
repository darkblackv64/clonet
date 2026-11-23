"""The shared project timeline: summaries people chose to share from their own
email (docs/12). Everyone on the Project can read it; each person controls what
they shared; sharing always goes through an approval card.
"""

from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Response
from fastapi import status
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from auth import get_current_user
from database import get_db
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import deal_context as context_repo
from database.repositories.deal_team import NotFoundError
from models import ContextItemResponse
from models import CrmConfirmationEnvelope
from models import ShareEmailProposal
from models import ShareEmailRequest
from services import context_share

router = APIRouter()

_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')


@router.get('/deals/{deal_id}/context', response_model=list[ContextItemResponse])
async def list_context(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ContextItemResponse]:
    try:
        rows = await context_repo.list_items(db, deal_id=deal_id, actor_id=user.user_id)
    except NotFoundError:
        raise _NOT_FOUND
    except ProgrammingError:
        # Database migration 013 not applied yet: show an empty timeline, not an error.
        await db.rollback()
        return []
    return [
        ContextItemResponse(
            id=i.id, author_user_id=i.author_user_id, author_name=name, source=i.source,
            kind=i.kind, occurred_at=i.occurred_at, counterpart=i.counterpart,
            summary=i.summary, created_at=i.created_at, is_mine=i.author_user_id == user.user_id,
        )
        for i, name in rows
    ]


@router.delete('/deals/{deal_id}/context/{item_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_context_item(
    deal_id: UUID,
    item_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    try:
        removed = await context_repo.delete_item(db, deal_id=deal_id, item_id=item_id, actor_id=user.user_id)
    except NotFoundError:
        raise _NOT_FOUND
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail='Item not found, or it was shared by someone else.',
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post('/deals/{deal_id}/context/share-email', response_model=ShareEmailProposal)
async def share_my_email(
    deal_id: UUID,
    payload: ShareEmailRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShareEmailProposal:
    """Search MY mailbox for this customer, draft summaries, and return a card to
    approve. Nothing is shared until the card is confirmed."""
    try:
        out = await context_share.propose_email_share(
            user_id=user.user_id, deal_id=deal_id, days=payload.days
        )
    except NotFoundError:
        raise _NOT_FOUND
    except context_share.ContextShareError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if out.get('empty'):
        return ShareEmailProposal(empty=True, message=out['message'])
    row = await crm_audit_repo.get_for_user(db, audit_id=UUID(out['audit_id']), user_id=user.user_id)
    return ShareEmailProposal(
        confirmation=CrmConfirmationEnvelope(
            id=row.id, user_id=row.user_id, session_id=row.session_id, deal_id=row.deal_id,
            lead_id=row.lead_id, provider=row.provider, action=row.action, status=row.status,
            summary=out['summary'], payload=row.payload or {}, result=row.result,
            created_at=row.created_at, updated_at=row.updated_at,
        )
    )
