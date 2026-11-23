import os

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from deps import CurrentUser
from deps import get_current_user
from integrations.calendar.tools import set_user_credentials
from integrations.google import google_auth_manager
from models import ServiceAuthResponse
from models import ServiceStatusResponse

router = APIRouter()


@router.get('/integrations/calendar/status', response_model=ServiceStatusResponse)
async def get_calendar_status(user: CurrentUser = Depends(get_current_user)):
    user_id = str(user.user_id)
    is_connected = google_auth_manager.is_authenticated('calendar', user_id)
    email = google_auth_manager.get_user_email('calendar', user_id) if is_connected else None
    return ServiceStatusResponse(connected=is_connected, email=email)


@router.get('/integrations/calendar/auth', response_model=ServiceAuthResponse)
async def initiate_calendar_auth(user: CurrentUser = Depends(get_current_user)):
    """Initiate Calendar OAuth2 authentication flow"""
    authorization_url, state = google_auth_manager.create_authorization_url(
        'calendar',
        str(user.user_id)
    )
    return ServiceAuthResponse(authorization_url=authorization_url, state=state)


@router.get('/auth/calendar/callback')
async def calendar_auth_callback(code: str, state: str, scope: str = ''):
    """Handle Calendar OAuth2 callback.

    The provider calls this endpoint without a JWT, so the user id comes
    from `exchange_code_for_credentials`, which resolves it from `state`
    via the server-side oauth_state store rather than trusting it
    verbatim.
    """
    granted_scopes = scope.split() if scope else None
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    try:
        user_id, credentials = google_auth_manager.exchange_code_for_credentials(
            'calendar', code, state, granted_scopes=granted_scopes
        )
    except Exception as e:
        error_url = f'{frontend_url}/integration-success?service=calendar&status=error&message={str(e)}'
        return RedirectResponse(url=error_url)
    set_user_credentials(user_id, credentials)
    email = google_auth_manager.get_user_email('calendar', user_id)
    success_url = f'{frontend_url}/integration-success?service=calendar&email={email}'
    return RedirectResponse(url=success_url)


@router.post('/integrations/calendar/disconnect')
async def disconnect_calendar(user: CurrentUser = Depends(get_current_user)):
    success = google_auth_manager.revoke_credentials('calendar', str(user.user_id))
    if success:
        return {
            'status': 'disconnected',
            'message': 'Calendar disconnected successfully'
        }
    raise HTTPException(status_code=404, detail='No Calendar connection found')
