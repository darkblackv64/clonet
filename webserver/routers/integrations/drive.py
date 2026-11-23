import os

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from deps import CurrentUser
from deps import get_current_user
from integrations.drive.tools import set_user_credentials
from integrations.google import google_auth_manager
from models import ServiceAuthResponse
from models import ServiceStatusResponse

router = APIRouter()


@router.get('/integrations/drive/status', response_model=ServiceStatusResponse)
async def get_drive_status(user: CurrentUser = Depends(get_current_user)):
    user_id = str(user.user_id)
    is_connected = google_auth_manager.is_authenticated('drive', user_id)
    email = google_auth_manager.get_user_email('drive', user_id) if is_connected else None
    return ServiceStatusResponse(connected=is_connected, email=email)


@router.get('/integrations/drive/auth', response_model=ServiceAuthResponse)
async def initiate_drive_auth(user: CurrentUser = Depends(get_current_user)):
    """Initiate Google Drive OAuth2 authentication flow."""
    authorization_url, state = google_auth_manager.create_authorization_url(
        'drive',
        str(user.user_id)
    )
    return ServiceAuthResponse(authorization_url=authorization_url, state=state)


@router.get('/auth/drive/callback')
async def drive_auth_callback(code: str, state: str, scope: str = ''):
    """Handle Google Drive OAuth2 callback.

    The provider calls this endpoint without a JWT, so the user id comes
    from `exchange_code_for_credentials`, which resolves it from `state`
    via the server-side oauth_state store rather than trusting it
    verbatim.
    """
    granted_scopes = scope.split() if scope else None
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    try:
        user_id, credentials = google_auth_manager.exchange_code_for_credentials(
            'drive', code, state, granted_scopes=granted_scopes
        )
    except Exception as e:
        error_url = f'{frontend_url}/integration-success?service=drive&status=error&message={str(e)}'
        return RedirectResponse(url=error_url)
    set_user_credentials(user_id, credentials)
    email = google_auth_manager.get_user_email('drive', user_id)
    success_url = f'{frontend_url}/integration-success?service=drive&email={email}'
    return RedirectResponse(url=success_url)


@router.post('/integrations/drive/disconnect')
async def disconnect_drive(user: CurrentUser = Depends(get_current_user)):
    success = google_auth_manager.revoke_credentials('drive', str(user.user_id))
    if success:
        return {
            'status': 'disconnected',
            'message': 'Google Drive disconnected successfully'
        }
    raise HTTPException(status_code=404, detail='No Google Drive connection found')
