import os

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from deps import CurrentUser
from deps import get_current_user
from integrations.hubspot import hubspot_auth_manager
from integrations.hubspot import set_user_credentials
from models import ServiceAuthResponse
from models import ServiceStatusResponse

router = APIRouter()


@router.get('/integrations/hubspot/status', response_model=ServiceStatusResponse)
async def get_hubspot_status(user: CurrentUser = Depends(get_current_user)):
    user_id = str(user.user_id)
    is_connected = hubspot_auth_manager.is_authenticated(user_id)
    portal_info = None
    if is_connected:
        portal_info = await hubspot_auth_manager.get_portal_info(user_id)
    email = portal_info.get('user') if portal_info else None
    return ServiceStatusResponse(connected=is_connected, email=email)


@router.get('/integrations/hubspot/auth', response_model=ServiceAuthResponse)
async def initiate_hubspot_auth(user: CurrentUser = Depends(get_current_user)):
    """Initiate HubSpot OAuth2 authentication flow"""
    try:
        authorization_url, state = hubspot_auth_manager.create_authorization_url(str(user.user_id))
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return ServiceAuthResponse(authorization_url=authorization_url, state=state)


@router.get('/auth/hubspot/callback')
async def hubspot_auth_callback(code: str, state: str):
    """Handle HubSpot OAuth2 callback.

    The provider calls this endpoint with no JWT, so the user id comes
    from `exchange_code_for_credentials`, which resolves it from `state`
    via the server-side oauth_state store (never trusted verbatim --
    `state` is round-tripped through the provider unmodified, so a naive
    `state.split(':')[0]` would let anyone bind their own HubSpot account
    to an arbitrary victim user_id).
    """
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    try:
        user_id, credentials = await hubspot_auth_manager.exchange_code_for_credentials(
            code, state
        )
    except Exception as e:
        error_url = f'{frontend_url}/integration-success?service=hubspot&status=error&message={str(e)}'
        return RedirectResponse(url=error_url)
    set_user_credentials(user_id, credentials)
    portal_info = await hubspot_auth_manager.get_portal_info(user_id)
    email = portal_info.get('user') if portal_info else None
    success_url = f'{frontend_url}/integration-success?service=hubspot'
    if email:
        success_url += f'&email={email}'
    return RedirectResponse(url=success_url)


@router.post('/integrations/hubspot/disconnect')
async def disconnect_hubspot(user: CurrentUser = Depends(get_current_user)):
    success = hubspot_auth_manager.revoke_credentials(str(user.user_id))
    if success:
        return {
            'status': 'disconnected',
            'message': 'HubSpot disconnected successfully'
        }
    raise HTTPException(status_code=404, detail='No HubSpot connection found')
