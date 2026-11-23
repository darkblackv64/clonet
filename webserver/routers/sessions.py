"""Chat session CRUD endpoints, scoped to the authenticated user."""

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
from database.repositories import chat_messages as messages_repo
from database.repositories import chat_sessions as sessions_repo
from database.repositories import deals as deals_repo
from models import MessageResponse
from models import SessionCreate
from models import SessionResponse
from models import SessionUpdate
from models import SessionWithMessages


router = APIRouter()


@router.post('/sessions', response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreate | None = None,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    """Create a new chat session for the authenticated user.

    `type='deal'` requires a valid `deal_id` that belongs to the user. A
    session without `type` defaults to a general chat.
    """
    body = payload or SessionCreate()
    if body.type == 'deal':
        if body.deal_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='deal_id is required for type=deal',
            )
        deal = await deals_repo.get_for_user(db, deal_id=body.deal_id, user_id=user.user_id)
        if deal is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Deal not found',
            )
    session_row = await sessions_repo.create(
        db,
        user_id=user.user_id,
        type=body.type,
        deal_id=body.deal_id,
        title=body.title,
    )
    return SessionResponse.model_validate(session_row)


@router.get('/sessions', response_model=list[SessionResponse])
async def list_sessions(
    limit: int = 50,
    offset: int = 0,
    deal_id: Optional[UUID] = None,
    type: Optional[str] = None,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionResponse]:
    """List the authenticated user's sessions, newest first.

    Filters: `deal_id` (only that deal's sessions), `type` ('deal'|'general').
    """
    rows = await sessions_repo.list_for_user(
        db,
        user_id=user.user_id,
        deal_id=deal_id,
        type=type,
        limit=limit,
        offset=offset,
    )
    return [SessionResponse.model_validate(s) for s in rows]


@router.get('/sessions/{session_id}', response_model=SessionWithMessages)
async def get_session(
    session_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionWithMessages:
    session_row = await sessions_repo.get_for_user(
        db,
        session_id=session_id,
        user_id=user.user_id,
    )
    if session_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Session not found')
    messages = await messages_repo.list_for_session(db, session_id=session_row.id)
    return SessionWithMessages(
        **SessionResponse.model_validate(session_row).model_dump(),
        messages=[MessageResponse.model_validate(m) for m in messages],
    )


@router.get('/sessions/{session_id}/messages', response_model=list[MessageResponse])
async def list_session_messages(
    session_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageResponse]:
    """List messages for a session (oldest first). 404 if the session isn't the user's."""
    session_row = await sessions_repo.get_for_user(
        db,
        session_id=session_id,
        user_id=user.user_id,
    )
    if session_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Session not found')
    messages = await messages_repo.list_for_session(db, session_id=session_row.id)
    return [MessageResponse.model_validate(m) for m in messages]


@router.patch('/sessions/{session_id}', response_model=SessionResponse)
async def update_session(
    session_id: UUID,
    payload: SessionUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    """Rename a session. Currently only `title` is user-editable."""
    session_row = await sessions_repo.get_for_user(
        db,
        session_id=session_id,
        user_id=user.user_id,
    )
    if session_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Session not found')
    if payload.title is not None:
        title = payload.title.strip()
        if not title:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='title cannot be empty',
            )
        session_row = await sessions_repo.update_title(db, session_row=session_row, title=title)
    return SessionResponse.model_validate(session_row)


@router.delete('/sessions/{session_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = await sessions_repo.delete_for_user(
        db,
        session_id=session_id,
        user_id=user.user_id,
    )
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Session not found')
