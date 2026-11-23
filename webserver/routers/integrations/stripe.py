from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from pydantic import BaseModel

from deps import CurrentUser
from deps import get_current_user
from integrations.stripe import set_user_credentials
from integrations.stripe import stripe_auth_manager
from integrations.stripe.auth import StripeCredentials
from models import ServiceStatusResponse

router = APIRouter()


class StripeConnectRequest(BaseModel):
    """Request model for connecting Stripe."""
    api_key: str


@router.get('/integrations/stripe/status', response_model=ServiceStatusResponse)
async def get_stripe_status(user: CurrentUser = Depends(get_current_user)):
    user_id = str(user.user_id)
    is_connected = stripe_auth_manager.is_authenticated(user_id)
    email = stripe_auth_manager.get_account_email(user_id) if is_connected else None
    return ServiceStatusResponse(connected=is_connected, email=email)


@router.post('/integrations/stripe/connect')
async def connect_stripe(
    request: StripeConnectRequest,
    user: CurrentUser = Depends(get_current_user),
):
    user_id = str(user.user_id)
    success, error_message = await stripe_auth_manager.validate_and_store_key(
        user_id,
        request.api_key
    )
    if not success:
        raise HTTPException(status_code=400, detail=error_message)
    credentials = StripeCredentials(api_key=request.api_key)
    set_user_credentials(user_id, credentials)
    email = stripe_auth_manager.get_account_email(user_id)
    return {
        'status': 'success',
        'message': 'Stripe connected successfully',
        'email': email,
    }


@router.post('/integrations/stripe/disconnect')
async def disconnect_stripe(user: CurrentUser = Depends(get_current_user)):
    success = stripe_auth_manager.revoke_credentials(str(user.user_id))
    if success:
        return {
            'status': 'disconnected',
            'message': 'Stripe disconnected successfully'
        }
    raise HTTPException(status_code=404, detail='No Stripe connection found')
