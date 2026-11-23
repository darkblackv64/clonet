from typing import Optional

import httpx
from pydantic import BaseModel

from integrations.stripe.auth import StripeCredentials
from integrations.stripe.auth import stripe_auth_manager

STRIPE_API_BASE = 'https://api.stripe.com/v1'


class CustomerResponse(BaseModel):
    """Response model for a Stripe customer."""

    id: str
    email: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    description: Optional[str] = None
    created: int
    balance: int
    currency: Optional[str] = None
    raw_data: Optional[dict] = None


class PaymentResponse(BaseModel):
    """Response model for a Stripe payment intent."""

    id: str
    amount: int
    currency: str
    status: str
    customer: Optional[str] = None
    description: Optional[str] = None
    created: int
    receipt_email: Optional[str] = None
    raw_data: Optional[dict] = None


class StripeAPIError(Exception):
    """Exception raised when Stripe API calls fail."""

    pass


class StripeService:
    """Service for interacting with Stripe API."""

    def __init__(self, credentials: StripeCredentials):
        self.credentials = credentials
        self._client = httpx.AsyncClient(
            base_url=STRIPE_API_BASE,
            headers={
                'Authorization': f'Bearer {credentials.api_key}',
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            timeout=30.0,
        )

    async def _do_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict] = None,
        data: Optional[dict] = None
    ) -> httpx.Response:
        """Execute request and raise on HTTP errors. Returns response."""
        response = await self._client.request(
            method=method,
            url=endpoint,
            params=params,
            data=data
        )
        response.raise_for_status()
        return response

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict] = None,
        data: Optional[dict] = None
    ) -> dict:
        """Make authenticated request to Stripe API.
        Args:
            method: HTTP method
            endpoint: API endpoint path
            params: Query parameters
            data: Request body data
        Returns:
            API response as dict
        """
        try:
            response = await self._do_request(method, endpoint, params, data)
        except httpx.HTTPStatusError as e:
            error_data = e.response.json() if e.response else {}
            error_msg = error_data.get('error', {}).get('message', str(e))
            raise StripeAPIError(f'Stripe API error: {error_msg}')
        except httpx.HTTPError as e:
            raise StripeAPIError(f'Connection error: {str(e)}')
        return response.json()

    async def list_customers(
        self,
        limit: int = 10,
        email: Optional[str] = None
    ) -> list[CustomerResponse]:
        """List Stripe customers.
        Args:
            limit: Maximum number of customers to return
            email: Filter by email address
        Returns:
            List of customer responses
        """
        params = {'limit': limit}
        if email:
            params['email'] = email
        data = await self._make_request('GET', '/customers', params=params)
        customers = []
        for customer_data in data.get('data', []):
            customer = CustomerResponse(
                id=customer_data['id'],
                email=customer_data.get('email'),
                name=customer_data.get('name'),
                phone=customer_data.get('phone'),
                description=customer_data.get('description'),
                created=customer_data['created'],
                balance=customer_data.get('balance', 0),
                currency=customer_data.get('currency'),
                raw_data=customer_data,
            )
            customers.append(customer)
        return customers

    async def get_customer(self, customer_id: str) -> CustomerResponse:
        """Get a specific customer.
        Args:
            customer_id: Stripe customer ID
        Returns:
            Customer response
        """
        data = await self._make_request('GET', f'/customers/{customer_id}')
        return CustomerResponse(
            id=data['id'],
            email=data.get('email'),
            name=data.get('name'),
            phone=data.get('phone'),
            description=data.get('description'),
            created=data['created'],
            balance=data.get('balance', 0),
            currency=data.get('currency'),
            raw_data=data,
        )

    async def list_payment_intents(
        self,
        limit: int = 10,
        customer: Optional[str] = None
    ) -> list[PaymentResponse]:
        """List Stripe payment intents.
        Args:
            limit: Maximum number of payments to return
            customer: Filter by customer ID
        Returns:
            List of payment responses
        """
        params = {'limit': limit}
        if customer:
            params['customer'] = customer
        data = await self._make_request('GET', '/payment_intents', params=params)
        payments = []
        for payment_data in data.get('data', []):
            payment = PaymentResponse(
                id=payment_data['id'],
                amount=payment_data['amount'],
                currency=payment_data['currency'],
                status=payment_data['status'],
                customer=payment_data.get('customer'),
                description=payment_data.get('description'),
                created=payment_data['created'],
                receipt_email=payment_data.get('receipt_email'),
                raw_data=payment_data,
            )
            payments.append(payment)
        return payments

    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()


def get_stripe_service(user_id: str = 'default') -> Optional[StripeService]:
    """Get Stripe service instance for a user.
    Args:
        user_id: User identifier
    Returns:
        StripeService if authenticated, None otherwise
    """
    credentials = stripe_auth_manager.get_credentials(user_id)
    if not credentials:
        return None
    return StripeService(credentials)
