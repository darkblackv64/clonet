"""Team endpoints: see your org, invite people, join by invite, set functions.

Admin-only: create / list / revoke invites, change anyone's permission or
function. Any member: see the org and set their OWN function. Joining
requires a valid invite token. Removing a member is not built yet: what
happens to their Projects needs a product decision first.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Response
from fastapi import status
from services.rate_limit import rate_limit
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from auth import get_current_user
from database import access
from database import get_db
from database.models import OrgMember
from database.repositories import orgs as orgs_repo
from models import InviteAccept
from models import InviteCreate
from models import InviteCreated
from models import InviteSummary
from models import MemberRemoved
from models import MemberUpdate
from models import OrgMemberResponse
from models import OrgRename
from models import OrgResponse


router = APIRouter()


async def _my_membership(db: AsyncSession, user: CurrentUser) -> OrgMember:
    """The caller's membership, creating their personal org on first use."""
    await access.ensure_personal_org(db, user.user_id)
    await db.commit()
    membership = await access.get_membership(db, user.user_id)
    assert membership is not None
    return membership


async def _require_admin(db: AsyncSession, user: CurrentUser) -> OrgMember:
    membership = await _my_membership(db, user)
    if membership.permission != 'admin':
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Admins only.')
    return membership


async def _org_response(db: AsyncSession, membership: OrgMember, user: CurrentUser) -> OrgResponse:
    org = await orgs_repo.get_org(db, membership.org_id)
    members = await orgs_repo.list_members(db, membership.org_id)
    return OrgResponse(
        id=membership.org_id,
        name=org.name if org else '',
        my_permission=membership.permission,
        my_function=membership.function,
        members=[
            OrgMemberResponse(
                user_id=m.user_id,
                email=email,
                permission=m.permission,
                function=m.function,
                is_me=m.user_id == user.user_id,
            )
            for m, email in members
        ],
    )


@router.get('/org', response_model=OrgResponse)
async def get_my_org(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgResponse:
    membership = await _my_membership(db, user)
    return await _org_response(db, membership, user)


@router.patch('/org', response_model=OrgResponse)
async def rename_org(
    payload: OrgRename,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgResponse:
    """Admins rename their team (a new team starts out as "Personal workspace")."""
    admin = await _require_admin(db, user)
    if not payload.name.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Give the team a name.')
    await orgs_repo.rename_org(db, org_id=admin.org_id, name=payload.name, actor_id=user.user_id)
    return await _org_response(db, admin, user)


@router.post('/org/invites', response_model=InviteCreated, status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limit('invite_create', 20, 3600))])
async def create_invite(
    payload: InviteCreate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InviteCreated:
    admin = await _require_admin(db, user)
    invite, raw = await orgs_repo.create_invite(
        db,
        org_id=admin.org_id,
        created_by=user.user_id,
        permission=payload.permission,
        function=payload.function,
        invited_email=payload.invited_email,
    )
    summary = InviteSummary.model_validate(invite)
    return InviteCreated(**summary.model_dump(), token=raw, join_path=f'/join/{raw}')


@router.get('/org/invites', response_model=list[InviteSummary])
async def list_invites(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[InviteSummary]:
    admin = await _require_admin(db, user)
    rows = await orgs_repo.list_pending_invites(db, admin.org_id)
    return [InviteSummary.model_validate(r) for r in rows]


@router.delete('/org/invites/{invite_id}', status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invite(
    invite_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    admin = await _require_admin(db, user)
    removed = await orgs_repo.revoke_invite(db, org_id=admin.org_id, invite_id=invite_id, actor_id=user.user_id)
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Invite not found.')
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post('/org/invites/accept', response_model=OrgResponse, dependencies=[Depends(rate_limit('invite_accept', 10, 3600))])
async def accept_invite(
    payload: InviteAccept,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgResponse:
    try:
        member = await orgs_repo.accept_invite(
            db, raw_token=payload.token, user_id=user.user_id, user_email=user.email,
            email_verified=user.email_verified,
        )
    except orgs_repo.InviteInvalidError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='This invite is invalid, expired or already used. Ask for a new one.',
        )
    except orgs_repo.InviteEmailMismatchError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='This invite was sent to a different email address.',
        )
    except orgs_repo.EmailNotVerifiedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Confirm your email address first (check your inbox), then open the invite link again.',
        )
    except orgs_repo.AlreadyInTeamError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='You already belong to a team. Ask your team admin to remove you first, or use a different account.',
        )
    return await _org_response(db, member, user)


@router.patch('/org/members/{member_user_id}', response_model=OrgMemberResponse)
async def update_member(
    member_user_id: UUID,
    payload: MemberUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgMemberResponse:
    """Admins can change anyone's permission and function; a member can only
    change their own function."""
    me = await _my_membership(db, user)
    is_self = member_user_id == user.user_id
    if me.permission != 'admin':
        if not is_self or payload.permission is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail='Only admins can change permissions or other people.',
            )
    try:
        member = await orgs_repo.update_member(
            db,
            org_id=me.org_id,
            user_id=member_user_id,
            permission=payload.permission,
            function=payload.function,
            actor_id=user.user_id,
        )
    except orgs_repo.MemberNotFoundError:
        # Same answer for "no such user" and "user in another org".
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Member not found.')
    except orgs_repo.LastAdminError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='The team needs at least one admin. Promote someone else first.',
        )
    members = await orgs_repo.list_members(db, me.org_id)
    email = next((e for m, e in members if m.user_id == member.user_id), None)
    return OrgMemberResponse(
        user_id=member.user_id,
        email=email,
        permission=member.permission,
        function=member.function,
        is_me=is_self,
    )


@router.delete('/org/members/{member_user_id}', response_model=MemberRemoved)
async def remove_member(
    member_user_id: UUID,
    reassign_to: Optional[UUID] = None,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberRemoved:
    """Admins remove someone from the team. Projects they own move to
    `reassign_to` (default: you); their collaborator seats are removed."""
    admin = await _require_admin(db, user)
    try:
        out = await orgs_repo.remove_member(
            db, org_id=admin.org_id, admin_id=user.user_id,
            user_id=member_user_id, reassign_to=reassign_to,
        )
    except orgs_repo.MemberNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Member not found.')
    except orgs_repo.CannotRemoveSelfError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='You cannot remove yourself. Promote another admin first.',
        )
    except orgs_repo.LastAdminError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='The team needs at least one admin. Promote someone else first.',
        )
    except orgs_repo.ReassignTargetError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Choose someone else on your team to take over their projects.',
        )
    return MemberRemoved(**out)
