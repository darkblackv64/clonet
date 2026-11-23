import os

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi.responses import RedirectResponse

from deps import CurrentUser
from deps import get_current_user
from integrations.notion import notion_auth_manager
from integrations.notion import set_user_credentials
from models import ServiceAuthResponse
from models import ServiceStatusResponse

router = APIRouter()


@router.get('/integrations/notion/status', response_model=ServiceStatusResponse)
async def get_notion_status(user: CurrentUser = Depends(get_current_user)):
    user_id = str(user.user_id)
    is_connected = notion_auth_manager.is_authenticated(user_id)
    workspace_info = None
    if is_connected:
        workspace_info = notion_auth_manager.get_workspace_info(user_id)
    email = workspace_info.get('workspace_name') if workspace_info else None
    return ServiceStatusResponse(connected=is_connected, email=email)


@router.get('/integrations/notion/auth', response_model=ServiceAuthResponse)
async def initiate_notion_auth(user: CurrentUser = Depends(get_current_user)):
    try:
        authorization_url, state = notion_auth_manager.create_authorization_url(str(user.user_id))
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return ServiceAuthResponse(authorization_url=authorization_url, state=state)


@router.get('/auth/notion/callback')
async def notion_auth_callback(code: str, state: str):
    """The provider calls this endpoint with no JWT, so the user id comes
    from `exchange_code_for_credentials`, which resolves it from `state`
    via the server-side oauth_state store rather than trusting it
    verbatim."""
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    try:
        user_id, credentials = await notion_auth_manager.exchange_code_for_credentials(
            code, state
        )
    except Exception as e:
        error_url = f'{frontend_url}/integration-success?service=notion&status=error&message={str(e)}'
        return RedirectResponse(url=error_url)
    set_user_credentials(user_id, credentials)
    workspace_info = notion_auth_manager.get_workspace_info(user_id)
    workspace_name = workspace_info.get('workspace_name') if workspace_info else None
    success_url = f'{frontend_url}/integration-success?service=notion'
    if workspace_name:
        success_url += f'&email={workspace_name}'
    return RedirectResponse(url=success_url)


@router.post('/integrations/notion/disconnect')
async def disconnect_notion(user: CurrentUser = Depends(get_current_user)):
    success = notion_auth_manager.revoke_credentials(str(user.user_id))
    if success:
        return {
            'status': 'disconnected',
            'message': 'Notion disconnected successfully'
        }
    raise HTTPException(status_code=404, detail='No Notion connection found')
