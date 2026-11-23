from integrations.salesforce.auth import (
    SalesforceAuthManager,
    SalesforceCredentials,
    salesforce_auth_manager,
)
from integrations.salesforce.service import (
    AccountResponse,
    LeadResponse,
    OpportunityResponse,
    SalesforceAPIError,
    SalesforceService,
    get_salesforce_service,
)
from integrations.salesforce.tools import (
    SALESFORCE_TOOLS,
    set_user_credentials,
)

__all__ = [
    # Auth
    'SalesforceAuthManager',
    'SalesforceCredentials',
    'salesforce_auth_manager',
    # Service
    'SalesforceService',
    'SalesforceAPIError',
    'get_salesforce_service',
    'LeadResponse',
    'OpportunityResponse',
    'AccountResponse',
    # Tools
    'SALESFORCE_TOOLS',
    'set_user_credentials',
]








