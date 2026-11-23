import os

from fastapi import APIRouter
from fastapi import Depends
from fastapi.responses import RedirectResponse

from deps import CurrentUser
from deps import get_current_user
from integrations.slack import set_user_credentials
from integrations.slack import slack_auth_manager
from models import ServiceAuthResponse
from models import ServiceStatusResponse

router = APIRouter()


@router.get('/integrations/slack/status', response_model=ServiceStatusResponse)
async def get_slack_status(user: CurrentUser = Depends(get_current_user)):
    """Get Slack connection status for a user."""
    user_id = str(user.user_id)
    is_connected = slack_auth_manager.is_authenticated(user_id)
    workspace_info = await slack_auth_manager.get_workspace_info(user_id) if is_connected else None
    return ServiceStatusResponse(
        connected=is_connected,
        user_email=workspace_info.get('team_name') if workspace_info else None
    )


@router.get('/integrations/slack/auth', response_model=ServiceAuthResponse)
async def get_slack_auth_url(user: CurrentUser = Depends(get_current_user)):
    """Get Slack OAuth authorization URL."""
    try:
        auth_url, state = slack_auth_manager.create_authorization_url(str(user.user_id))
    except ValueError as e:
        raise ValueError(str(e))
    return ServiceAuthResponse(
        authorization_url=auth_url,
        state=state
    )


@router.get('/auth/slack/callback')
async def slack_callback(code: str, state: str):
    """Handle Slack OAuth callback.

    The provider calls this endpoint with no JWT, so the user id comes
    from `exchange_code_for_credentials`, which resolves it from `state`
    via the server-side oauth_state store rather than trusting it
    verbatim.
    """
    frontend_url = os.getenv('FRONTEND_URL', 'http://localhost:3000')
    try:
        user_id, credentials = await slack_auth_manager.exchange_code_for_credentials(code, state)
    except Exception as e:
        error_url = f'{frontend_url}/integration-success?service=slack&status=error&message={str(e)}'
        return RedirectResponse(url=error_url)
    set_user_credentials(user_id, credentials)
    success_url = f'{frontend_url}/integration-success?service=slack'
    return RedirectResponse(url=success_url)


@router.post('/integrations/slack/disconnect')
async def disconnect_slack(user: CurrentUser = Depends(get_current_user)):
    """Disconnect Slack integration for a user."""
    success = slack_auth_manager.revoke_credentials(str(user.user_id))
    return {
        'success': success,
        'message': 'Slack disconnected successfully' if success else 'No Slack connection found'
    }
