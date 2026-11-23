from typing import Optional

import httpx
from pydantic import BaseModel

from integrations.salesforce.auth import SalesforceCredentials
from integrations.salesforce.auth import salesforce_auth_manager


def _escape_soql_literal(value: str) -> str:
    """Escape a value for safe interpolation into a single-quoted SOQL
    string literal.

    SOQL requires a literal single quote inside a quoted string to be
    backslash-escaped -- without this, any search query containing one
    (e.g. a company like "O'Brien & Sons") breaks the query outright with
    a MALFORMED_QUERY error, since every search_* method below builds its
    WHERE clause via raw f-string interpolation. Same escaping rule (and
    same bug class) as the Drive query injection fixed earlier this
    session -- see integrations/drive/tools.py's
    `_escape_drive_query_literal`.
    """
    return value.replace('\\', '\\\\').replace("'", "\\'")


class LeadResponse(BaseModel):
    """Response model for a Salesforce lead."""
    id: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None
    status: Optional[str] = None
    title: Optional[str] = None
    created_date: Optional[str] = None
    last_modified_date: Optional[str] = None
    raw_data: Optional[dict] = None


class OpportunityResponse(BaseModel):
    """Response model for a Salesforce opportunity."""
    id: str
    name: str
    amount: Optional[float] = None
    stage_name: Optional[str] = None
    is_closed: Optional[bool] = None
    is_won: Optional[bool] = None
    close_date: Optional[str] = None
    probability: Optional[int] = None
    account_id: Optional[str] = None
    owner_id: Optional[str] = None
    created_date: Optional[str] = None
    last_modified_date: Optional[str] = None
    raw_data: Optional[dict] = None


class AccountResponse(BaseModel):
    """Response model for a Salesforce account."""
    id: str
    name: str
    phone: Optional[str] = None
    website: Optional[str] = None
    industry: Optional[str] = None
    billing_city: Optional[str] = None
    billing_country: Optional[str] = None
    created_date: Optional[str] = None
    raw_data: Optional[dict] = None


class ContactResponse(BaseModel):
    """Response model for a Salesforce contact (distinct from Lead -- a
    Contact is a person tied to an existing Account, typically created by
    converting a Lead or added directly under an account)."""
    id: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    title: Optional[str] = None
    account_id: Optional[str] = None
    created_date: Optional[str] = None
    last_modified_date: Optional[str] = None
    raw_data: Optional[dict] = None


class SalesforceAPIError(Exception):
    """Custom exception for Salesforce API errors."""
    def __init__(self, message: str, status_code: Optional[int] = None):
        """Initialize Salesforce API error.
        Args:
            message: Error message
            status_code: HTTP status code
        """
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class SalesforceService:
    """Service for interacting with Salesforce CRM API."""
    def __init__(self, user_id: str = 'default'):
        """Initialize Salesforce service.
        Args:
            user_id: User identifier for credential management
        """
        self.user_id = user_id
        self._client: Optional[httpx.AsyncClient] = None

    def _get_credentials(self) -> Optional[SalesforceCredentials]:
        """Get credentials for the current user.
        Returns:
            Salesforce credentials or None
        """
        return salesforce_auth_manager.get_credentials(self.user_id)

    def _get_headers(self) -> dict[str, str]:
        """Get authorization headers.
        Returns:
            Headers dict with authorization
        Raises:
            SalesforceAPIError: If not authenticated
        """
        creds = self._get_credentials()
        if not creds:
            raise SalesforceAPIError('Salesforce not connected', status_code=401)
        return {
            'Authorization': f'{creds.token_type} {creds.access_token}',
            'Content-Type': 'application/json',
        }

    def _get_base_url(self) -> str:
        """Get Salesforce instance base URL.
        Returns:
            Base URL for API requests (e.g., https://na1.salesforce.com/services/data/v66.0)
        Raises:
            SalesforceAPIError: If not authenticated
        """
        creds = self._get_credentials()
        if not creds:
            raise SalesforceAPIError('Salesforce not connected', status_code=401)
        return f'{creds.instance_url}/services/data/v66.0'

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict] = None,
        params: Optional[dict] = None
    ) -> dict:
        """Make an authenticated request to Salesforce API.
        Args:
            method: HTTP method
            endpoint: API endpoint
            data: Request body data
            params: Query parameters
        Returns:
            Response JSON data
        Raises:
            SalesforceAPIError: If request fails
        """
        headers = self._get_headers()
        base_url = self._get_base_url()
        url = f'{base_url}{endpoint}'
        async with httpx.AsyncClient() as client:
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=data,
                    params=params,
                    timeout=30.0,
                )
            except httpx.TimeoutException:
                raise SalesforceAPIError('Request timeout', status_code=408)
            if response.status_code == 401:
                new_creds = await salesforce_auth_manager.refresh_credentials(self.user_id)
                if not new_creds and not self._get_credentials():
                    raise SalesforceAPIError(
                        'Salesforce not connected: access expired or was revoked, reconnect it',
                        status_code=401,
                    )
                if new_creds:
                    headers['Authorization'] = f'{new_creds.token_type} {new_creds.access_token}'
                    response = await client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        json=data,
                        params=params,
                        timeout=30.0,
                    )
            if response.status_code >= 400:
                error_data = response.json() if response.content else {}
                error_msg = error_data[0].get('message', f'HTTP {response.status_code}') if isinstance(error_data, list) else error_data.get('message', f'HTTP {response.status_code}')
                raise SalesforceAPIError(error_msg, status_code=response.status_code)
            if response.status_code == 204:
                return {}
            return response.json()

    async def search_leads(
        self,
        query: str,
        max_results: int = 10,
        status: Optional[str] = None,
    ) -> tuple[list[LeadResponse], int]:
        """Search leads by name, email, or company, optionally filtered by status.
        Args:
            query: Search query
            max_results: Maximum results to return
            status: Exact Status picklist value to filter on (optional)
        Returns:
            (matching leads on this page, Salesforce's real total match count)
        """
        # No LIMIT in the SOQL itself: a LIMIT clause caps `totalSize` along
        # with `records`, since it's a query-level restriction Salesforce
        # applies before counting -- the exact same silent-undercount bug
        # found and fixed in the HubSpot search tools. Slicing to
        # max_results happens client-side instead, after reading the real
        # total.
        escaped_query = _escape_soql_literal(query)
        name_match = (
            f"(FirstName LIKE '%{escaped_query}%' OR LastName LIKE '%{escaped_query}%'"
            f" OR Email LIKE '%{escaped_query}%' OR Company LIKE '%{escaped_query}%')"
        )
        where_clause = name_match
        if status:
            where_clause += f" AND Status = '{_escape_soql_literal(status)}'"
        soql = f"""
            SELECT Id, FirstName, LastName, Email, Company, Phone, Status, Title,
                   CreatedDate, LastModifiedDate
            FROM Lead
            WHERE {where_clause}
        """
        result = await self._make_request(
            'GET',
            '/query',
            params={'q': soql}
        )
        records = result.get('records', [])
        leads = []
        for record in records[:max_results]:
            lead = LeadResponse(
                id=record['Id'],
                first_name=record.get('FirstName'),
                last_name=record.get('LastName'),
                email=record.get('Email'),
                company=record.get('Company'),
                phone=record.get('Phone'),
                status=record.get('Status'),
                title=record.get('Title'),
                created_date=record.get('CreatedDate'),
                last_modified_date=record.get('LastModifiedDate'),
                raw_data=record,
            )
            leads.append(lead)
        return leads, result.get('totalSize', len(records))

    async def get_lead(self, lead_id: str) -> LeadResponse:
        """Get a lead by ID.
        Args:
            lead_id: Salesforce lead ID
        Returns:
            Lead details
        """
        result = await self._make_request(
            'GET',
            f'/sobjects/Lead/{lead_id}'
        )
        return LeadResponse(
            id=result['Id'],
            first_name=result.get('FirstName'),
            last_name=result.get('LastName'),
            email=result.get('Email'),
            company=result.get('Company'),
            phone=result.get('Phone'),
            status=result.get('Status'),
            title=result.get('Title'),
            created_date=result.get('CreatedDate'),
            last_modified_date=result.get('LastModifiedDate'),
            raw_data=result,
        )

    async def create_lead(
        self,
        first_name: str,
        last_name: str,
        company: str,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        status: Optional[str] = None,
    ) -> LeadResponse:
        """Create a new lead.
        Args:
            first_name: Lead first name
            last_name: Lead last name
            company: Company name
            email: Email address
            phone: Phone number
            status: Lead status. When omitted, Status is left out of the
                create payload entirely so Salesforce applies this org's own
                configured default -- hardcoding a literal default here
                ('Open - Not Contacted', the old value) silently created
                leads with a status that doesn't exist in a customized
                picklist (Salesforce accepts it as free text instead of
                rejecting it), making them invisible to any view or report
                filtered on the org's real picklist values. Found via live
                QA testing.
        Returns:
            Created lead
        """
        data = {
            'FirstName': first_name,
            'LastName': last_name,
            'Company': company,
        }
        if status:
            data['Status'] = status
        if email:
            data['Email'] = email
        if phone:
            data['Phone'] = phone
        result = await self._make_request(
            'POST',
            '/sobjects/Lead',
            data=data
        )
        return await self.get_lead(result['id'])

    async def update_lead(
        self,
        lead_id: str,
        properties: dict
    ) -> LeadResponse:
        """Update a lead.
        Args:
            lead_id: Lead ID
            properties: Properties to update
        Returns:
            Updated lead
        """
        await self._make_request(
            'PATCH',
            f'/sobjects/Lead/{lead_id}',
            data=properties
        )
        return await self.get_lead(lead_id)

    async def search_opportunities(
        self,
        query: str = '',
        stage: str = '',
        max_results: int = 10
    ) -> tuple[list[OpportunityResponse], int]:
        """Search opportunities by name or stage.
        Args:
            query: Search query for opportunity name
            stage: Filter by stage name
            max_results: Maximum results to return
        Returns:
            (matching opportunities on this page, Salesforce's real total match count)
        """
        conditions = []
        if query:
            conditions.append(f"Name LIKE '%{_escape_soql_literal(query)}%'")
        if stage:
            conditions.append(f"StageName = '{_escape_soql_literal(stage)}'")
        # SOQL (unlike SQL) rejects a literal boolean condition like
        # "WHERE 1=1" with "unexpected token: '1'" -- omit WHERE entirely
        # when there's nothing to filter on, instead of faking an
        # always-true clause. Pre-existing bug, found by testing an
        # unfiltered search (the realistic "show me all my opportunities"
        # case) against a real org.
        where_clause = f'WHERE {" AND ".join(conditions)}' if conditions else ''
        # No LIMIT here either -- see search_leads for why.
        soql = f"""
            SELECT Id, Name, Amount, StageName, IsClosed, IsWon, CloseDate, Probability,
                   AccountId, OwnerId, CreatedDate, LastModifiedDate
            FROM Opportunity
            {where_clause}
            ORDER BY CreatedDate DESC
        """
        result = await self._make_request(
            'GET',
            '/query',
            params={'q': soql}
        )
        records = result.get('records', [])
        opportunities = []
        for record in records[:max_results]:
            opp = OpportunityResponse(
                id=record['Id'],
                name=record['Name'],
                amount=record.get('Amount'),
                stage_name=record.get('StageName'),
                is_closed=record.get('IsClosed'),
                is_won=record.get('IsWon'),
                close_date=record.get('CloseDate'),
                probability=record.get('Probability'),
                account_id=record.get('AccountId'),
                owner_id=record.get('OwnerId'),
                created_date=record.get('CreatedDate'),
                last_modified_date=record.get('LastModifiedDate'),
                raw_data=record,
            )
            opportunities.append(opp)
        return opportunities, result.get('totalSize', len(records))

    async def get_opportunity(self, opportunity_id: str) -> OpportunityResponse:
        """Get an opportunity by ID.
        Args:
            opportunity_id: Salesforce opportunity ID
        Returns:
            Opportunity details
        """
        result = await self._make_request(
            'GET',
            f'/sobjects/Opportunity/{opportunity_id}'
        )
        return OpportunityResponse(
            id=result['Id'],
            name=result['Name'],
            amount=result.get('Amount'),
            stage_name=result.get('StageName'),
            is_closed=result.get('IsClosed'),
            is_won=result.get('IsWon'),
            close_date=result.get('CloseDate'),
            probability=result.get('Probability'),
            account_id=result.get('AccountId'),
            owner_id=result.get('OwnerId'),
            created_date=result.get('CreatedDate'),
            last_modified_date=result.get('LastModifiedDate'),
            raw_data=result,
        )

    async def create_opportunity(
        self,
        name: str,
        amount: float,
        stage_name: str,
        close_date: str,
        account_id: Optional[str] = None
    ) -> OpportunityResponse:
        """Create a new opportunity.
        Args:
            name: Opportunity name
            amount: Deal amount
            stage_name: Stage name
            close_date: Expected close date (YYYY-MM-DD)
            account_id: Associated account ID
        Returns:
            Created opportunity
        """
        data = {
            'Name': name,
            'Amount': amount,
            'StageName': stage_name,
            'CloseDate': close_date,
        }
        if account_id:
            data['AccountId'] = account_id
        result = await self._make_request(
            'POST',
            '/sobjects/Opportunity',
            data=data
        )
        return await self.get_opportunity(result['id'])

    async def update_opportunity(
        self,
        opportunity_id: str,
        properties: dict
    ) -> OpportunityResponse:
        """Update an opportunity.
        Args:
            opportunity_id: Opportunity ID
            properties: Properties to update
        Returns:
            Updated opportunity
        """
        await self._make_request(
            'PATCH',
            f'/sobjects/Opportunity/{opportunity_id}',
            data=properties
        )
        return await self.get_opportunity(opportunity_id)

    async def search_accounts(
        self,
        query: str,
        max_results: int = 10
    ) -> tuple[list[AccountResponse], int]:
        """Search accounts by name.
        Args:
            query: Search query
            max_results: Maximum results to return
        Returns:
            (matching accounts on this page, Salesforce's real total match count)
        """
        # No LIMIT here either -- see search_leads for why.
        soql = f"""
            SELECT Id, Name, Phone, Website, Industry, BillingCity, BillingCountry,
                   CreatedDate
            FROM Account
            WHERE Name LIKE '%{_escape_soql_literal(query)}%'
        """
        result = await self._make_request(
            'GET',
            '/query',
            params={'q': soql}
        )
        records = result.get('records', [])
        accounts = []
        for record in records[:max_results]:
            account = AccountResponse(
                id=record['Id'],
                name=record['Name'],
                phone=record.get('Phone'),
                website=record.get('Website'),
                industry=record.get('Industry'),
                billing_city=record.get('BillingCity'),
                billing_country=record.get('BillingCountry'),
                created_date=record.get('CreatedDate'),
                raw_data=record,
            )
            accounts.append(account)
        return accounts, result.get('totalSize', len(records))

    async def get_account(self, account_id: str) -> AccountResponse:
        """Get an account by ID.
        Args:
            account_id: Salesforce account ID
        Returns:
            Account details
        """
        result = await self._make_request(
            'GET',
            f'/sobjects/Account/{account_id}'
        )
        return AccountResponse(
            id=result['Id'],
            name=result['Name'],
            phone=result.get('Phone'),
            website=result.get('Website'),
            industry=result.get('Industry'),
            billing_city=result.get('BillingCity'),
            billing_country=result.get('BillingCountry'),
            created_date=result.get('CreatedDate'),
            raw_data=result,
        )

    async def create_account(
        self,
        name: str,
        industry: Optional[str] = None,
        website: Optional[str] = None,
        phone: Optional[str] = None,
        billing_city: Optional[str] = None,
        billing_country: Optional[str] = None,
    ) -> AccountResponse:
        """Create a new account.
        Args:
            name: Account/company name (required)
            industry: Exact Industry picklist value (optional)
            website: Website URL (optional)
            phone: Phone number (optional)
            billing_city: Billing city (optional)
            billing_country: Billing country -- use the full country name
                (e.g. "United States"), not an abbreviation; this org's
                address fields reject abbreviations like "USA" outright.
        Returns:
            Created account
        """
        data: dict = {'Name': name}
        if industry:
            data['Industry'] = industry
        if website:
            data['Website'] = website
        if phone:
            data['Phone'] = phone
        if billing_city:
            data['BillingCity'] = billing_city
        if billing_country:
            data['BillingCountry'] = billing_country
        result = await self._make_request(
            'POST',
            '/sobjects/Account',
            data=data
        )
        return await self.get_account(result['id'])

    async def update_account(
        self,
        account_id: str,
        properties: dict
    ) -> AccountResponse:
        """Update an account.
        Args:
            account_id: Account ID
            properties: Properties to update
        Returns:
            Updated account
        """
        await self._make_request(
            'PATCH',
            f'/sobjects/Account/{account_id}',
            data=properties
        )
        return await self.get_account(account_id)

    async def search_contacts(
        self,
        query: str,
        max_results: int = 10
    ) -> tuple[list[ContactResponse], int]:
        """Search contacts (people tied to an Account) by name or email.
        Args:
            query: Search query
            max_results: Maximum results to return
        Returns:
            (matching contacts on this page, Salesforce's real total match count)
        """
        escaped_query = _escape_soql_literal(query)
        soql = f"""
            SELECT Id, FirstName, LastName, Email, Phone, Title, AccountId,
                   CreatedDate, LastModifiedDate
            FROM Contact
            WHERE (FirstName LIKE '%{escaped_query}%' OR LastName LIKE '%{escaped_query}%'
                   OR Email LIKE '%{escaped_query}%')
        """
        result = await self._make_request(
            'GET',
            '/query',
            params={'q': soql}
        )
        records = result.get('records', [])
        contacts = []
        for record in records[:max_results]:
            contacts.append(ContactResponse(
                id=record['Id'],
                first_name=record.get('FirstName'),
                last_name=record.get('LastName'),
                email=record.get('Email'),
                phone=record.get('Phone'),
                title=record.get('Title'),
                account_id=record.get('AccountId'),
                created_date=record.get('CreatedDate'),
                last_modified_date=record.get('LastModifiedDate'),
                raw_data=record,
            ))
        return contacts, result.get('totalSize', len(records))

    async def get_contact(self, contact_id: str) -> ContactResponse:
        """Get a contact by ID.
        Args:
            contact_id: Salesforce contact ID
        Returns:
            Contact details
        """
        result = await self._make_request(
            'GET',
            f'/sobjects/Contact/{contact_id}'
        )
        return ContactResponse(
            id=result['Id'],
            first_name=result.get('FirstName'),
            last_name=result.get('LastName'),
            email=result.get('Email'),
            phone=result.get('Phone'),
            title=result.get('Title'),
            account_id=result.get('AccountId'),
            created_date=result.get('CreatedDate'),
            last_modified_date=result.get('LastModifiedDate'),
            raw_data=result,
        )

    async def create_contact(
        self,
        last_name: str,
        first_name: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        title: Optional[str] = None,
        account_id: Optional[str] = None,
    ) -> ContactResponse:
        """Create a new contact.
        Args:
            last_name: Last name (required -- the only field Contact
                requires beyond what Salesforce auto-assigns)
            first_name: First name (optional)
            email: Email address (optional)
            phone: Phone number (optional)
            title: Job title (optional)
            account_id: Associated account ID (optional -- a Contact can
                exist without one, but is normally tied to an Account)
        Returns:
            Created contact
        """
        data: dict = {'LastName': last_name}
        if first_name:
            data['FirstName'] = first_name
        if email:
            data['Email'] = email
        if phone:
            data['Phone'] = phone
        if title:
            data['Title'] = title
        if account_id:
            data['AccountId'] = account_id
        result = await self._make_request(
            'POST',
            '/sobjects/Contact',
            data=data
        )
        return await self.get_contact(result['id'])

    async def update_contact(
        self,
        contact_id: str,
        properties: dict
    ) -> ContactResponse:
        """Update a contact.
        Args:
            contact_id: Contact ID
            properties: Properties to update
        Returns:
            Updated contact
        """
        await self._make_request(
            'PATCH',
            f'/sobjects/Contact/{contact_id}',
            data=properties
        )
        return await self.get_contact(contact_id)


def get_salesforce_service(user_id: str = 'default') -> SalesforceService:
    """Get Salesforce service instance for a user.
    Args:
        user_id: User identifier
    Returns:
        Salesforce service instance
    """
    return SalesforceService(user_id=user_id)
