from typing import Any
from typing import Optional

import httpx
from pydantic import BaseModel
from pydantic import Field

from integrations.hubspot.auth import HubSpotCredentials
from integrations.hubspot.auth import hubspot_auth_manager

# HubSpot API base URL
HUBSPOT_API_BASE = 'https://api.hubapi.com'


class ContactProperties(BaseModel):
    """HubSpot contact properties."""

    email: str
    firstname: Optional[str] = None
    lastname: Optional[str] = None
    phone: Optional[str] = None
    company: Optional[str] = None
    jobtitle: Optional[str] = None
    lifecyclestage: Optional[str] = None


class ContactCreate(BaseModel):
    """Request model for creating a contact."""

    email: str
    first_name: str = Field(..., alias='firstname')
    last_name: str = Field(..., alias='lastname')
    company: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = Field(None, alias='jobtitle')


class ContactResponse(BaseModel):
    """Response model for a HubSpot contact."""

    id: str
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    company: Optional[str] = None
    phone: Optional[str] = None
    job_title: Optional[str] = None
    lifecycle_stage: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    raw_data: Optional[dict] = None


class DealProperties(BaseModel):
    """HubSpot deal properties."""

    dealname: str
    amount: Optional[str] = None
    dealstage: Optional[str] = None
    pipeline: Optional[str] = None
    closedate: Optional[str] = None
    hubspot_owner_id: Optional[str] = None


class DealCreate(BaseModel):
    """Request model for creating a deal."""

    name: str
    amount: float
    stage: str
    pipeline: Optional[str] = 'default'
    close_date: Optional[str] = None
    contact_id: Optional[str] = None


class DealResponse(BaseModel):
    """Response model for a HubSpot deal."""

    id: str
    name: str
    amount: Optional[float] = None
    stage: Optional[str] = None
    pipeline: Optional[str] = None
    close_date: Optional[str] = None
    owner_id: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    raw_data: Optional[dict] = None


class CompanyResponse(BaseModel):
    """Response model for a HubSpot company."""

    id: str
    name: str
    domain: Optional[str] = None
    industry: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    created_at: Optional[str] = None
    raw_data: Optional[dict] = None


class SearchResult(BaseModel):
    """Generic search result model."""

    total: int
    results: list[dict]


class HubSpotAPIError(Exception):
    """Custom exception for HubSpot API errors."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        """Initialize HubSpot API error.

        Args:
            message: Error message
            status_code: HTTP status code
        """
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class HubSpotService:
    """Service for interacting with HubSpot CRM API."""

    def __init__(self, user_id: str = 'default'):
        """Initialize HubSpot service.

        Args:
            user_id: User identifier for credential management
        """
        self.user_id = user_id
        self._client: Optional[httpx.AsyncClient] = None

    def _get_credentials(self) -> Optional[HubSpotCredentials]:
        """Get credentials for the current user.

        Returns:
            HubSpot credentials or None
        """
        return hubspot_auth_manager.get_credentials(self.user_id)

    def _get_headers(self) -> dict[str, str]:
        """Get authorization headers.

        Returns:
            Headers dict with authorization

        Raises:
            HubSpotAPIError: If not authenticated
        """
        creds = self._get_credentials()
        if not creds:
            raise HubSpotAPIError('HubSpot not connected', status_code=401)

        return {
            'Authorization': f'Bearer {creds.access_token}',
            'Content-Type': 'application/json',
        }

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict] = None,
        params: Optional[dict] = None
    ) -> dict:
        """Make an authenticated request to HubSpot API.

        Args:
            method: HTTP method
            endpoint: API endpoint
            data: Request body data
            params: Query parameters

        Returns:
            Response JSON data

        Raises:
            HubSpotAPIError: If request fails
        """
        headers = self._get_headers()
        url = f'{HUBSPOT_API_BASE}{endpoint}'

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
                raise HubSpotAPIError('Request timeout', status_code=408)

            if response.status_code == 401:
                # Try to refresh token
                new_creds = await hubspot_auth_manager.refresh_credentials(self.user_id)
                if not new_creds and not self._get_credentials():
                    raise HubSpotAPIError(
                        'HubSpot not connected: access expired or was revoked, reconnect it',
                        status_code=401,
                    )
                if new_creds:
                    headers['Authorization'] = f'Bearer {new_creds.access_token}'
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
                error_msg = error_data.get('message', f'HTTP {response.status_code}')
                raise HubSpotAPIError(error_msg, status_code=response.status_code)

            if response.status_code == 204:
                return {}

            return response.json()

    async def search_contacts(
        self,
        query: str,
        max_results: int = 10
    ) -> tuple[list[ContactResponse], int]:
        """Search contacts by name, email, or company.

        Args:
            query: Search query
            max_results: Maximum results to return

        Returns:
            (matching contacts on this page, HubSpot's real total match count)
        """
        search_body = {
            'query': query,
            'limit': min(max_results, 100),
            'properties': [
                'email',
                'firstname',
                'lastname',
                'phone',
                'company',
                'jobtitle',
                'lifecyclestage',
                'createdate',
                'lastmodifieddate',
            ],
        }

        result = await self._make_request(
            'POST',
            '/crm/v3/objects/contacts/search',
            data=search_body
        )

        contacts = []
        for item in result.get('results', []):
            props = item.get('properties', {})
            contact = ContactResponse(
                id=item['id'],
                email=props.get('email', ''),
                first_name=props.get('firstname'),
                last_name=props.get('lastname'),
                company=props.get('company'),
                phone=props.get('phone'),
                job_title=props.get('jobtitle'),
                lifecycle_stage=props.get('lifecyclestage'),
                created_at=props.get('createdate'),
                updated_at=props.get('lastmodifieddate'),
                raw_data=item,
            )
            contacts.append(contact)

        return contacts, result.get('total', len(contacts))

    async def get_contact(self, contact_id: str) -> ContactResponse:
        """Get a contact by ID.

        Args:
            contact_id: HubSpot contact ID

        Returns:
            Contact details
        """
        params = {
            'properties': ','.join([
                'email',
                'firstname',
                'lastname',
                'phone',
                'company',
                'jobtitle',
                'lifecyclestage',
                'createdate',
                'lastmodifieddate',
            ])
        }

        result = await self._make_request(
            'GET',
            f'/crm/v3/objects/contacts/{contact_id}',
            params=params
        )

        props = result.get('properties', {})
        return ContactResponse(
            id=result['id'],
            email=props.get('email', ''),
            first_name=props.get('firstname'),
            last_name=props.get('lastname'),
            company=props.get('company'),
            phone=props.get('phone'),
            job_title=props.get('jobtitle'),
            lifecycle_stage=props.get('lifecyclestage'),
            created_at=props.get('createdate'),
            updated_at=props.get('lastmodifieddate'),
            raw_data=result,
        )

    async def create_contact(
        self,
        email: str,
        first_name: str,
        last_name: str,
        company: Optional[str] = None,
        phone: Optional[str] = None
    ) -> ContactResponse:
        """Create a new contact.

        Args:
            email: Contact email
            first_name: First name
            last_name: Last name
            company: Company name
            phone: Phone number

        Returns:
            Created contact
        """
        properties = {
            'email': email,
            'firstname': first_name,
            'lastname': last_name,
        }

        if company:
            properties['company'] = company
        if phone:
            properties['phone'] = phone

        result = await self._make_request(
            'POST',
            '/crm/v3/objects/contacts',
            data={'properties': properties}
        )

        props = result.get('properties', {})
        return ContactResponse(
            id=result['id'],
            email=props.get('email', ''),
            first_name=props.get('firstname'),
            last_name=props.get('lastname'),
            company=props.get('company'),
            phone=props.get('phone'),
            created_at=props.get('createdate'),
            raw_data=result,
        )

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
        result = await self._make_request(
            'PATCH',
            f'/crm/v3/objects/contacts/{contact_id}',
            data={'properties': properties}
        )

        props = result.get('properties', {})
        return ContactResponse(
            id=result['id'],
            email=props.get('email', ''),
            first_name=props.get('firstname'),
            last_name=props.get('lastname'),
            company=props.get('company'),
            phone=props.get('phone'),
            created_at=props.get('createdate'),
            updated_at=props.get('lastmodifieddate'),
            raw_data=result,
        )

    async def search_deals(
        self,
        query: str = '',
        stage: str = '',
        max_results: int = 10
    ) -> tuple[list[DealResponse], int]:
        """Search deals by name or stage.

        Args:
            query: Search query for deal name
            stage: Filter by deal stage
            max_results: Maximum results to return

        Returns:
            (matching deals on this page, HubSpot's real total match count)
        """
        search_body: dict = {
            'limit': min(max_results, 100),
            'properties': [
                'dealname',
                'amount',
                'dealstage',
                'pipeline',
                'closedate',
                'hubspot_owner_id',
                'createdate',
                'hs_lastmodifieddate',
            ],
        }

        if query:
            search_body['query'] = query

        filters = []
        if stage:
            filters.append({
                'propertyName': 'dealstage',
                'operator': 'EQ',
                'value': stage,
            })

        if filters:
            search_body['filterGroups'] = [{'filters': filters}]

        result = await self._make_request(
            'POST',
            '/crm/v3/objects/deals/search',
            data=search_body
        )

        deals = []
        for item in result.get('results', []):
            props = item.get('properties', {})
            amount_str = props.get('amount')
            amount = float(amount_str) if amount_str else None

            deal = DealResponse(
                id=item['id'],
                name=props.get('dealname', ''),
                amount=amount,
                stage=props.get('dealstage'),
                pipeline=props.get('pipeline'),
                close_date=props.get('closedate'),
                owner_id=props.get('hubspot_owner_id'),
                created_at=props.get('createdate'),
                updated_at=props.get('hs_lastmodifieddate'),
                raw_data=item,
            )
            deals.append(deal)

        return deals, result.get('total', len(deals))

    async def get_deal(self, deal_id: str) -> DealResponse:
        """Get a deal by ID.

        Args:
            deal_id: HubSpot deal ID

        Returns:
            Deal details
        """
        params = {
            'properties': ','.join([
                'dealname',
                'amount',
                'dealstage',
                'pipeline',
                'closedate',
                'hubspot_owner_id',
                'createdate',
                'hs_lastmodifieddate',
            ])
        }

        result = await self._make_request(
            'GET',
            f'/crm/v3/objects/deals/{deal_id}',
            params=params
        )

        props = result.get('properties', {})
        amount_str = props.get('amount')
        amount = float(amount_str) if amount_str else None

        return DealResponse(
            id=result['id'],
            name=props.get('dealname', ''),
            amount=amount,
            stage=props.get('dealstage'),
            pipeline=props.get('pipeline'),
            close_date=props.get('closedate'),
            owner_id=props.get('hubspot_owner_id'),
            created_at=props.get('createdate'),
            updated_at=props.get('hs_lastmodifieddate'),
            raw_data=result,
        )

    async def create_deal(
        self,
        name: str,
        amount: float,
        stage: str,
        pipeline: str = 'default',
        close_date: Optional[str] = None,
        contact_id: Optional[str] = None
    ) -> DealResponse:
        """Create a new deal.

        Args:
            name: Deal name
            amount: Deal amount
            stage: Deal stage
            pipeline: Pipeline ID
            close_date: Expected close date (ISO format)
            contact_id: Associated contact ID

        Returns:
            Created deal
        """
        properties = {
            'dealname': name,
            'amount': str(amount),
            'dealstage': stage,
            'pipeline': pipeline,
        }

        if close_date:
            properties['closedate'] = close_date

        data: dict = {'properties': properties}

        if contact_id:
            data['associations'] = [
                {
                    'to': {'id': contact_id},
                    'types': [
                        {
                            'associationCategory': 'HUBSPOT_DEFINED',
                            'associationTypeId': 3,
                        }
                    ],
                }
            ]

        result = await self._make_request(
            'POST',
            '/crm/v3/objects/deals',
            data=data
        )

        props = result.get('properties', {})
        amount_str = props.get('amount')
        result_amount = float(amount_str) if amount_str else None

        return DealResponse(
            id=result['id'],
            name=props.get('dealname', ''),
            amount=result_amount,
            stage=props.get('dealstage'),
            pipeline=props.get('pipeline'),
            close_date=props.get('closedate'),
            created_at=props.get('createdate'),
            raw_data=result,
        )

    async def update_deal(
        self,
        deal_id: str,
        properties: dict
    ) -> DealResponse:
        """Update a deal.

        Args:
            deal_id: Deal ID
            properties: Properties to update

        Returns:
            Updated deal
        """
        result = await self._make_request(
            'PATCH',
            f'/crm/v3/objects/deals/{deal_id}',
            data={'properties': properties}
        )

        props = result.get('properties', {})
        amount_str = props.get('amount')
        amount = float(amount_str) if amount_str else None

        return DealResponse(
            id=result['id'],
            name=props.get('dealname', ''),
            amount=amount,
            stage=props.get('dealstage'),
            pipeline=props.get('pipeline'),
            close_date=props.get('closedate'),
            created_at=props.get('createdate'),
            updated_at=props.get('hs_lastmodifieddate'),
            raw_data=result,
        )

    async def search_companies(
        self,
        query: str,
        max_results: int = 10
    ) -> tuple[list[CompanyResponse], int]:
        """Search companies by name or domain.

        Args:
            query: Search query
            max_results: Maximum results to return

        Returns:
            (matching companies on this page, HubSpot's real total match count)
        """
        search_body = {
            'query': query,
            'limit': min(max_results, 100),
            'properties': [
                'name',
                'domain',
                'industry',
                'phone',
                'city',
                'country',
                'createdate',
            ],
        }

        result = await self._make_request(
            'POST',
            '/crm/v3/objects/companies/search',
            data=search_body
        )

        companies = []
        for item in result.get('results', []):
            props = item.get('properties', {})
            company = CompanyResponse(
                id=item['id'],
                name=props.get('name', ''),
                domain=props.get('domain'),
                industry=props.get('industry'),
                phone=props.get('phone'),
                city=props.get('city'),
                country=props.get('country'),
                created_at=props.get('createdate'),
                raw_data=item,
            )
            companies.append(company)

        return companies, result.get('total', len(companies))

    async def get_company(self, company_id: str) -> CompanyResponse:
        """Get a company by ID.

        Args:
            company_id: HubSpot company ID

        Returns:
            Company details
        """
        params = {
            'properties': ','.join([
                'name',
                'domain',
                'industry',
                'phone',
                'city',
                'country',
                'createdate',
            ])
        }

        result = await self._make_request(
            'GET',
            f'/crm/v3/objects/companies/{company_id}',
            params=params
        )

        props = result.get('properties', {})
        return CompanyResponse(
            id=result['id'],
            name=props.get('name', ''),
            domain=props.get('domain'),
            industry=props.get('industry'),
            phone=props.get('phone'),
            city=props.get('city'),
            country=props.get('country'),
            created_at=props.get('createdate'),
            raw_data=result,
        )

    async def get_deal_pipelines(self) -> list[dict]:
        """Get all deal pipelines.

        Returns:
            List of pipeline configurations
        """
        result = await self._make_request(
            'GET',
            '/crm/v3/pipelines/deals'
        )

        return result.get('results', [])

    async def get_stage_outcome_map(self) -> dict[str, dict[str, Any]]:
        """Map every deal stage id (across all pipelines) to its closed/won flags.

        HubSpot's `dealstage` property is a customizable id/label pair with
        no universal "this means closed" convention baked into the deal
        object itself -- that only exists on the pipeline's stage metadata
        (`metadata.isClosed`/the "Closed Won" vs "Closed Lost" probability
        of 1.0 vs 0.0). Keyed by stage id alone (not (pipeline, stage)) since
        a stage id is unique across pipelines in practice and callers only
        have the deal's bare `dealstage` value to look up.
        """
        pipelines = await self.get_deal_pipelines()
        outcome_map: dict[str, dict[str, Any]] = {}
        for pipeline in pipelines:
            for stage in pipeline.get('stages', []):
                stage_id = stage.get('id')
                if not stage_id:
                    continue
                metadata = stage.get('metadata', {}) or {}
                is_closed = str(metadata.get('isClosed', 'false')).lower() == 'true'
                try:
                    probability = float(metadata.get('probability', 0))
                except (TypeError, ValueError):
                    probability = 0.0
                outcome_map[stage_id] = {
                    'is_closed': is_closed,
                    'is_won': is_closed and probability >= 1.0,
                    'stage_label': stage.get('label'),
                }
        return outcome_map

    async def get_deal_stages(self, pipeline_id: str = 'default') -> list[dict]:
        """Get deal stages for a pipeline.

        Args:
            pipeline_id: Pipeline ID

        Returns:
            List of stage configurations
        """
        result = await self._make_request(
            'GET',
            f'/crm/v3/pipelines/deals/{pipeline_id}'
        )

        return result.get('stages', [])


def get_hubspot_service(user_id: str = 'default') -> HubSpotService:
    """Get HubSpot service instance for a user.

    Args:
        user_id: User identifier

    Returns:
        HubSpot service instance
    """
    return HubSpotService(user_id=user_id)





