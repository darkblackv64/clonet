"""Stripe's three tool functions used to have no `user_id` parameter at
all and called `get_stripe_service()` with zero arguments, silently
defaulting to the literal user 'default'. This happened to still resolve
the real connected user in a live chat turn, purely because the
auth-manager layer (`StripeAuthManager.get_credentials` ->
`credentials_store.resolve_user_id`) overrides whatever it's given with
the request's ContextVar-scoped user -- an implicit, easy-to-break
coincidence rather than an explicit contract (every other integration's
tools declare `user_id: str = 'default'` and check
`*_auth_manager.is_authenticated(user_id)` directly). These tests lock in
the now-explicit contract: the real user_id must reach both the
authentication check and the service lookup.
"""

from unittest.mock import MagicMock
from unittest.mock import patch

from integrations.stripe.tools import stripe_get_customer
from integrations.stripe.tools import stripe_list_customers
from integrations.stripe.tools import stripe_list_payments


class TestStripeToolsUseTheRealUserId:
    def test_list_customers_passes_user_id_to_is_authenticated_and_service(self):
        with (
            patch("integrations.stripe.tools.stripe_auth_manager.is_authenticated", return_value=True) as auth,
            patch("integrations.stripe.tools.get_stripe_service") as get_service,
        ):
            fake_service = MagicMock()
            fake_service.list_customers = MagicMock(return_value=_async_return([]))
            get_service.return_value = fake_service
            stripe_list_customers.invoke({"limit": 5, "user_id": "real-user-123"})
        auth.assert_called_once_with("real-user-123")
        get_service.assert_called_once_with("real-user-123")

    def test_get_customer_passes_user_id_to_is_authenticated_and_service(self):
        with (
            patch("integrations.stripe.tools.stripe_auth_manager.is_authenticated", return_value=True) as auth,
            patch("integrations.stripe.tools.get_stripe_service") as get_service,
        ):
            fake_service = MagicMock()
            # MagicMock(name=...) is special-cased (sets the mock's repr, not
            # a `.name` attribute) -- set it explicitly afterward instead.
            fake_customer = MagicMock(
                id="cus_1", email=None, phone=None, description=None,
                balance=0, currency="usd",
            )
            fake_customer.name = None
            fake_service.get_customer = MagicMock(return_value=_async_return(fake_customer))
            get_service.return_value = fake_service
            stripe_get_customer.invoke({"customer_id": "cus_1", "user_id": "real-user-123"})
        auth.assert_called_once_with("real-user-123")
        get_service.assert_called_once_with("real-user-123")

    def test_list_payments_passes_user_id_to_is_authenticated_and_service(self):
        with (
            patch("integrations.stripe.tools.stripe_auth_manager.is_authenticated", return_value=True) as auth,
            patch("integrations.stripe.tools.get_stripe_service") as get_service,
        ):
            fake_service = MagicMock()
            fake_service.list_payment_intents = MagicMock(return_value=_async_return([]))
            get_service.return_value = fake_service
            stripe_list_payments.invoke({"limit": 5, "user_id": "real-user-123"})
        auth.assert_called_once_with("real-user-123")
        get_service.assert_called_once_with("real-user-123")

    def test_not_authenticated_short_circuits_before_touching_the_service(self):
        """A disconnected user must never reach get_stripe_service at all --
        matches the hubspot/salesforce pattern of failing fast on the
        is_authenticated check."""
        with (
            patch("integrations.stripe.tools.stripe_auth_manager.is_authenticated", return_value=False),
            patch("integrations.stripe.tools.get_stripe_service") as get_service,
        ):
            result = stripe_list_customers.invoke({"user_id": "not-connected-user"})
        assert "not connected" in result.lower()
        get_service.assert_not_called()


async def _async_return(value):
    return value
