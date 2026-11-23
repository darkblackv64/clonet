"""Who works a Project and handing it off (docs/12, phase 3).

Any member can see the team and the handoff history. Only the owner can add
people, remove others, or hand the Project off. A collaborator can leave.
Everyone else gets 404, so a Project's existence is never leaked.
"""

from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Response
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from auth import get_current_user
from database import get_db
from database.repositories import deal_team as team_repo
from models import DealMemberAdd
from models import DealMemberResponse
from models import HandoffCreate
from models import HandoffResponse


router = APIRouter()

_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Deal not found')


def _owner_only() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail='Only the Project owner can do that.'
    )


def _not_in_team() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail='That person is not in your team. Invite them to the team first.',
    )


async def _members_response(db: AsyncSession, deal_id: UUID, user: CurrentUser):
    rows = await team_repo.list_members(db, deal_id=deal_id, actor_id=user.user_id)
    return [
        DealMemberResponse(
            user_id=m.user_id,
            email=email,
            function=function,
            role=m.role,
            is_me=m.user_id == user.user_id,
        )
        for m, email, function in rows
    ]


@router.get('/deals/{deal_id}/members', response_model=list[DealMemberResponse])
async def list_deal_members(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DealMemberResponse]:
    try:
        return await _members_response(db, deal_id, user)
    except team_repo.NotFoundError:
        raise _NOT_FOUND


@router.post(
    '/deals/{deal_id}/members',
    response_model=list[DealMemberResponse],
    status_code=status.HTTP_201_CREATED,
)
async def add_deal_member(
    deal_id: UUID,
    payload: DealMemberAdd,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DealMemberResponse]:
    try:
        await team_repo.add_collaborator(
            db, deal_id=deal_id, actor_id=user.user_id, user_id=payload.user_id
        )
    except team_repo.NotFoundError:
        raise _NOT_FOUND
    except team_repo.NotOwnerError:
        raise _owner_only()
    except team_repo.NotInOrgError:
        raise _not_in_team()
    except team_repo.InvalidTargetError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail='That person already works this Project.'
        )
    return await _members_response(db, deal_id, user)


@router.delete('/deals/{deal_id}/members/{member_user_id}', status_code=status.HTTP_204_NO_CONTENT)
async def remove_deal_member(
    deal_id: UUID,
    member_user_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    try:
        removed = await team_repo.remove_member(
            db, deal_id=deal_id, actor_id=user.user_id, user_id=member_user_id
        )
    except team_repo.NotFoundError:
        raise _NOT_FOUND
    except team_repo.NotOwnerError:
        raise _owner_only()
    except team_repo.InvalidTargetError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='The owner cannot be removed. Hand the Project off first.',
        )
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Member not found.')
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post('/deals/{deal_id}/handoff', response_model=HandoffResponse, status_code=status.HTTP_201_CREATED)
async def hand_off_deal(
    deal_id: UUID,
    payload: HandoffCreate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HandoffResponse:
    try:
        record = await team_repo.handoff(
            db,
            deal_id=deal_id,
            actor_id=user.user_id,
            to_user_id=payload.to_user_id,
            note=payload.note,
        )
    except team_repo.NotFoundError:
        raise _NOT_FOUND
    except team_repo.NotOwnerError:
        raise _owner_only()
    except team_repo.NotInOrgError:
        raise _not_in_team()
    except team_repo.InvalidTargetError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail='Choose a different person.'
        )
    return HandoffResponse.model_validate(record)


@router.get('/deals/{deal_id}/handoffs', response_model=list[HandoffResponse])
async def list_deal_handoffs(
    deal_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[HandoffResponse]:
    try:
        rows = await team_repo.list_handoffs(db, deal_id=deal_id, actor_id=user.user_id)
    except team_repo.NotFoundError:
        raise _NOT_FOUND
    return [HandoffResponse.model_validate(r) for r in rows]
