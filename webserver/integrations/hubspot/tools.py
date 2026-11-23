import json
from typing import Dict

from langchain_core.tools import tool

from integrations.hubspot.auth import HubSpotCredentials
from integrations.hubspot.auth import hubspot_auth_manager
from integrations.hubspot.service import HubSpotAPIError
from integrations.hubspot.service import HubSpotService
from services.run_async import run_async as _run_async

# Global credentials cache for tools
_credentials_cache: Dict[str, HubSpotCredentials] = {}


def set_user_credentials(user_id: str, credentials: HubSpotCredentials):
    """Set HubSpot credentials for a user.

    Args:
        user_id: User identifier
        credentials: HubSpot OAuth2 credentials
    """
    _credentials_cache[user_id] = credentials
    hubspot_auth_manager.store_credentials(user_id, credentials)


def _get_service(user_id: str = 'default') -> HubSpotService:
    """Get HubSpot service for a user.

    Args:
        user_id: User identifier

    Returns:
        HubSpot service instance
    """
    return HubSpotService(user_id=user_id)


@tool
def hubspot_search_contacts(
    query: str,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search HubSpot contacts by name, email, or company.

    Args:
        query: Search query (name, email, or company). Leave empty ('') to
            list without filtering -- useful for "how many contacts total".
        max_results: Maximum number of contacts to return (default: 10, max: 100)
        user_id: User identifier for credential management

    Returns:
        JSON with `total_matches_in_hubspot` (the real total, even if more
        than were returned), `returned_count`, `truncated` (true if there
        are more than were shown), and `contacts` (up to max_results of
        them). Always report `total_matches_in_hubspot` when asked "how
        many" -- never the length of the `contacts` list, which is capped.

    Examples:
        - Search by name: 'John Smith'
        - Search by email: 'john@example.com'
        - Search by company: 'Acme Corp'
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        contacts, total = _run_async(service.search_contacts(query, max_results))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    if not contacts:
        return f'No contacts found matching query: {query}'

    results = []
    for contact in contacts:
        results.append({
            'id': contact.id,
            'email': contact.email,
            'first_name': contact.first_name,
            'last_name': contact.last_name,
            'company': contact.company,
            'phone': contact.phone,
            'job_title': contact.job_title,
            'lifecycle_stage': contact.lifecycle_stage,
        })

    return json.dumps({
        'query': query,
        'total_matches_in_hubspot': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'contacts': results
    }, indent=2)


@tool
def hubspot_get_contact(contact_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a HubSpot contact.

    Args:
        contact_id: HubSpot contact ID (obtained from search results)
        user_id: User identifier for credential management

    Returns:
        JSON string with full contact details including email, name, company, phone
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        contact = _run_async(service.get_contact(contact_id))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'id': contact.id,
        'email': contact.email,
        'first_name': contact.first_name,
        'last_name': contact.last_name,
        'company': contact.company,
        'phone': contact.phone,
        'job_title': contact.job_title,
        'lifecycle_stage': contact.lifecycle_stage,
        'created_at': contact.created_at,
        'updated_at': contact.updated_at,
    }, indent=2)


@tool
def hubspot_create_contact(
    email: str,
    first_name: str,
    last_name: str,
    company: str = '',
    phone: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new contact in HubSpot.

    Args:
        email: Contact email address (required)
        first_name: Contact first name (required)
        last_name: Contact last name (required)
        company: Company name (optional)
        phone: Phone number (optional)
        user_id: User identifier for credential management

    Returns:
        JSON string with created contact information including the new contact ID
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        contact = _run_async(service.create_contact(
            email=email,
            first_name=first_name,
            last_name=last_name,
            company=company if company else None,
            phone=phone if phone else None,
        ))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'status': 'success',
        'message': f'Contact created successfully with ID: {contact.id}',
        'contact': {
            'id': contact.id,
            'email': contact.email,
            'first_name': contact.first_name,
            'last_name': contact.last_name,
            'company': contact.company,
            'phone': contact.phone,
        }
    }, indent=2)


@tool
def hubspot_update_contact(
    contact_id: str,
    email: str = '',
    first_name: str = '',
    last_name: str = '',
    company: str = '',
    phone: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing contact in HubSpot.

    Args:
        contact_id: HubSpot contact ID to update
        email: New email address (optional)
        first_name: New first name (optional)
        last_name: New last name (optional)
        company: New company name (optional)
        phone: New phone number (optional)
        user_id: User identifier for credential management

    Returns:
        JSON string with updated contact information
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    properties = {}
    if email:
        properties['email'] = email
    if first_name:
        properties['firstname'] = first_name
    if last_name:
        properties['lastname'] = last_name
    if company:
        properties['company'] = company
    if phone:
        properties['phone'] = phone

    if not properties:
        return 'Error: No properties provided to update.'

    service = _get_service(user_id)

    try:
        contact = _run_async(service.update_contact(contact_id, properties))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'status': 'success',
        'message': f'Contact {contact_id} updated successfully',
        'contact': {
            'id': contact.id,
            'email': contact.email,
            'first_name': contact.first_name,
            'last_name': contact.last_name,
            'company': contact.company,
            'phone': contact.phone,
        }
    }, indent=2)


@tool
def hubspot_search_deals(
    query: str = '',
    stage: str = '',
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search HubSpot deals by name or stage.

    Args:
        query: Search query for deal name (optional)
        stage: Filter by deal stage ID (optional, e.g., 'qualifiedtobuy', 'presentationscheduled')
        max_results: Maximum number of deals to return (default: 10, max: 100)
        user_id: User identifier for credential management

    Returns:
        JSON with `total_matches_in_hubspot` (the real total, even if more
        than were returned), `returned_count`, `truncated` (true if there
        are more than were shown), and `deals` (up to max_results of them).
        Always report `total_matches_in_hubspot` when asked "how many" --
        never the length of the `deals` list, which is capped.

    Examples:
        - Search by name: query='Enterprise Deal'
        - Filter by stage: stage='qualifiedtobuy'
        - Combine: query='Acme', stage='closedwon'
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        deals, total = _run_async(service.search_deals(query, stage, max_results))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    if not deals:
        filter_desc = []
        if query:
            filter_desc.append(f'query: {query}')
        if stage:
            filter_desc.append(f'stage: {stage}')
        filter_str = ', '.join(filter_desc) if filter_desc else 'no filters'
        return f'No deals found matching criteria ({filter_str})'

    results = []
    for deal in deals:
        results.append({
            'id': deal.id,
            'name': deal.name,
            'amount': deal.amount,
            'stage': deal.stage,
            'pipeline': deal.pipeline,
            'close_date': deal.close_date,
            'owner_id': deal.owner_id,
        })

    return json.dumps({
        'query': query,
        'stage_filter': stage,
        'total_matches_in_hubspot': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'deals': results
    }, indent=2)


@tool
def hubspot_get_deal(deal_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a HubSpot deal.

    Args:
        deal_id: HubSpot deal ID (obtained from search results)
        user_id: User identifier for credential management

    Returns:
        JSON string with full deal details including name, amount, stage, pipeline
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        deal = _run_async(service.get_deal(deal_id))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'id': deal.id,
        'name': deal.name,
        'amount': deal.amount,
        'stage': deal.stage,
        'pipeline': deal.pipeline,
        'close_date': deal.close_date,
        'owner_id': deal.owner_id,
        'created_at': deal.created_at,
        'updated_at': deal.updated_at,
    }, indent=2)


@tool
def hubspot_create_deal(
    name: str,
    amount: float,
    stage: str,
    pipeline: str = 'default',
    close_date: str = '',
    contact_id: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new deal in HubSpot.

    Args:
        name: Deal name (required)
        amount: Deal amount in dollars (required)
        stage: Deal stage ID (required, e.g., 'qualifiedtobuy', 'presentationscheduled')
        pipeline: Pipeline ID (default: 'default')
        close_date: Expected close date in ISO format YYYY-MM-DD (optional)
        contact_id: Associated contact ID (optional)
        user_id: User identifier for credential management

    Returns:
        JSON string with created deal information including the new deal ID
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        deal = _run_async(service.create_deal(
            name=name,
            amount=amount,
            stage=stage,
            pipeline=pipeline,
            close_date=close_date if close_date else None,
            contact_id=contact_id if contact_id else None,
        ))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'status': 'success',
        'message': f'Deal created successfully with ID: {deal.id}',
        'deal': {
            'id': deal.id,
            'name': deal.name,
            'amount': deal.amount,
            'stage': deal.stage,
            'pipeline': deal.pipeline,
            'close_date': deal.close_date,
        }
    }, indent=2)


@tool
def hubspot_update_deal(
    deal_id: str,
    name: str = '',
    amount: float = 0,
    stage: str = '',
    close_date: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing deal in HubSpot.

    Args:
        deal_id: HubSpot deal ID to update
        name: New deal name (optional)
        amount: New deal amount (optional, 0 means no change)
        stage: New deal stage ID (optional)
        close_date: New close date in ISO format YYYY-MM-DD (optional)
        user_id: User identifier for credential management

    Returns:
        JSON string with updated deal information
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    properties = {}
    if name:
        properties['dealname'] = name
    if amount > 0:
        properties['amount'] = str(amount)
    if stage:
        properties['dealstage'] = stage
    if close_date:
        properties['closedate'] = close_date

    if not properties:
        return 'Error: No properties provided to update.'

    service = _get_service(user_id)

    try:
        deal = _run_async(service.update_deal(deal_id, properties))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'status': 'success',
        'message': f'Deal {deal_id} updated successfully',
        'deal': {
            'id': deal.id,
            'name': deal.name,
            'amount': deal.amount,
            'stage': deal.stage,
            'pipeline': deal.pipeline,
            'close_date': deal.close_date,
        }
    }, indent=2)


@tool
def hubspot_search_companies(
    query: str,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search HubSpot companies by name or domain.

    Args:
        query: Search query (company name or domain)
        max_results: Maximum number of companies to return (default: 10, max: 100)
        user_id: User identifier for credential management

    Returns:
        JSON with `total_matches_in_hubspot` (the real total, even if more
        than were returned), `returned_count`, `truncated` (true if there
        are more than were shown), and `companies` (up to max_results of
        them). Always report `total_matches_in_hubspot` when asked "how
        many" -- never the length of the `companies` list, which is capped.

    Examples:
        - Search by name: 'Acme Corporation'
        - Search by domain: 'acme.com'
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        companies, total = _run_async(service.search_companies(query, max_results))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    if not companies:
        return f'No companies found matching query: {query}'

    results = []
    for company in companies:
        results.append({
            'id': company.id,
            'name': company.name,
            'domain': company.domain,
            'industry': company.industry,
            'phone': company.phone,
            'city': company.city,
            'country': company.country,
        })

    return json.dumps({
        'query': query,
        'total_matches_in_hubspot': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'companies': results
    }, indent=2)


@tool
def hubspot_get_company(company_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a HubSpot company.

    Args:
        company_id: HubSpot company ID (obtained from search results)
        user_id: User identifier for credential management

    Returns:
        JSON string with full company details including name, domain, industry
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        company = _run_async(service.get_company(company_id))
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    return json.dumps({
        'id': company.id,
        'name': company.name,
        'domain': company.domain,
        'industry': company.industry,
        'phone': company.phone,
        'city': company.city,
        'country': company.country,
        'created_at': company.created_at,
    }, indent=2)


@tool
def hubspot_get_deal_pipelines(user_id: str = 'default') -> str:
    """Get all deal pipelines and their stages from HubSpot.

    Args:
        user_id: User identifier for credential management

    Returns:
        JSON string with pipeline configurations including stages

    Use this to discover available pipeline IDs and stage IDs for creating/updating deals.
    """
    if not hubspot_auth_manager.is_authenticated(user_id):
        return 'Error: HubSpot not connected. Please connect your HubSpot account first.'

    service = _get_service(user_id)

    try:
        pipelines = _run_async(service.get_deal_pipelines())
    except HubSpotAPIError as e:
        return f'HubSpot API error: {e.message}'

    results = []
    for pipeline in pipelines:
        stages = []
        for stage in pipeline.get('stages', []):
            stages.append({
                'id': stage.get('id'),
                'label': stage.get('label'),
                'display_order': stage.get('displayOrder'),
            })

        results.append({
            'id': pipeline.get('id'),
            'label': pipeline.get('label'),
            'stages': stages,
        })

    return json.dumps({
        'total_pipelines': len(results),
        'pipelines': results
    }, indent=2)


HUBSPOT_TOOLS = [
    hubspot_search_contacts,
    hubspot_get_contact,
    hubspot_create_contact,
    hubspot_update_contact,
    hubspot_search_deals,
    hubspot_get_deal,
    hubspot_create_deal,
    hubspot_update_deal,
    hubspot_search_companies,
    hubspot_get_company,
    hubspot_get_deal_pipelines,
]
