import asyncio
import json
from typing import Optional

from langchain.tools import tool

from integrations.stripe.auth import StripeCredentials
from integrations.stripe.auth import stripe_auth_manager
from integrations.stripe.service import get_stripe_service


def set_user_credentials(user_id: str, credentials: StripeCredentials):
    stripe_auth_manager.store_credentials(user_id, credentials)


@tool
def stripe_list_customers(
    email: Optional[str] = None,
    limit: int = 10,
    user_id: str = 'default',
) -> str:
    """List Stripe customers.
    Args:
        email: Filter by email address (optional)
        limit: Maximum number of customers to return (default: 10)
        user_id: User identifier for credential management
    Returns:
        JSON string with customer list
    """
    if not stripe_auth_manager.is_authenticated(user_id):
        return json.dumps({'error': 'Stripe not connected'})
    service = get_stripe_service(user_id)
    if not service:
        return json.dumps({'error': 'Stripe not connected'})
    try:
        customers = asyncio.run(service.list_customers(limit=limit, email=email))
    except Exception as e:
        return json.dumps({'error': str(e)})
    return json.dumps([
        {
            'id': c.id,
            'email': c.email,
            'name': c.name,
            'phone': c.phone,
            'balance': c.balance,
            'currency': c.currency,
        }
        for c in customers
    ], indent=2)


@tool
def stripe_get_customer(customer_id: str, user_id: str = 'default') -> str:
    """Get details of a specific Stripe customer.
    Args:
        customer_id: Stripe customer ID (e.g., cus_xxx)
        user_id: User identifier for credential management
    Returns:
        JSON string with customer details
    """
    if not stripe_auth_manager.is_authenticated(user_id):
        return json.dumps({'error': 'Stripe not connected'})
    service = get_stripe_service(user_id)
    if not service:
        return json.dumps({'error': 'Stripe not connected'})
    try:
        customer = asyncio.run(service.get_customer(customer_id))
    except Exception as e:
        return json.dumps({'error': str(e)})
    return json.dumps({
        'id': customer.id,
        'email': customer.email,
        'name': customer.name,
        'phone': customer.phone,
        'description': customer.description,
        'balance': customer.balance,
        'currency': customer.currency,
    }, indent=2)


@tool
def stripe_list_payments(
    customer_id: Optional[str] = None,
    limit: int = 10,
    user_id: str = 'default',
) -> str:
    """List Stripe payment intents.
    Args:
        customer_id: Filter by customer ID (optional)
        limit: Maximum number of payments to return (default: 10)
        user_id: User identifier for credential management
    Returns:
        JSON string with payment list
    """
    if not stripe_auth_manager.is_authenticated(user_id):
        return json.dumps({'error': 'Stripe not connected'})
    service = get_stripe_service(user_id)
    if not service:
        return json.dumps({'error': 'Stripe not connected'})
    try:
        payments = asyncio.run(service.list_payment_intents(limit=limit, customer=customer_id))
    except Exception as e:
        return json.dumps({'error': str(e)})
    return json.dumps([
        {
            'id': p.id,
            'amount': p.amount / 100,
            'currency': p.currency.upper(),
            'status': p.status,
            'customer': p.customer,
            'description': p.description,
        }
        for p in payments
    ], indent=2)


STRIPE_TOOLS = [
    stripe_list_customers,
    stripe_get_customer,
    stripe_list_payments,
]
