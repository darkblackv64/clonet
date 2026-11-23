import json
from typing import Dict

from langchain_core.tools import tool

from integrations.salesforce.auth import SalesforceCredentials
from integrations.salesforce.auth import salesforce_auth_manager
from integrations.salesforce.service import SalesforceAPIError
from integrations.salesforce.service import SalesforceService
from services.run_async import run_async as _run_async

# Global credentials cache for tools
_credentials_cache: Dict[str, SalesforceCredentials] = {}


def set_user_credentials(user_id: str, credentials: SalesforceCredentials):
    """Set Salesforce credentials for a user.
    Args:
        user_id: User identifier
        credentials: Salesforce OAuth2 credentials
    """
    _credentials_cache[user_id] = credentials
    salesforce_auth_manager.store_credentials(user_id, credentials)


def _get_service(user_id: str = 'default') -> SalesforceService:
    """Get Salesforce service for a user.
    Args:
        user_id: User identifier
    Returns:
        Salesforce service instance
    """
    return SalesforceService(user_id=user_id)


@tool
def salesforce_search_leads(
    query: str,
    max_results: int = 10,
    status: str = '',
    user_id: str = 'default'
) -> str:
    """Search Salesforce leads by name, email, or company, optionally filtered by status.
    Args:
        query: Search query (name, email, or company). Pass '' to match all leads.
        max_results: Maximum number of leads to return (default: 10, max: 100)
        status: Exact Status picklist value to filter on (optional, e.g. 'New').
            Look up this org's real values via a lead search first if unsure --
            picklist values vary by org.
        user_id: User identifier for credential management
    Returns:
        JSON string with lead search results including id, name, email, company,
        status, and total_matches_in_salesforce (the real total match count --
        always report this for "how many" questions, never the length of the
        `leads` list, which is capped at max_results)
    Examples:
        - Search by name: 'John Smith'
        - Search by email: 'john@example.com'
        - Search by company: 'Acme Corp'
        - Filter by status: query='', status='New'
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        leads, total = _run_async(service.search_leads(query, max_results, status or None))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    if not leads:
        return f'No leads found matching query: {query}' + (f' and status: {status}' if status else '')
    results = []
    for lead in leads:
        results.append({
            'id': lead.id,
            'first_name': lead.first_name,
            'last_name': lead.last_name,
            'email': lead.email,
            'company': lead.company,
            'phone': lead.phone,
            'status': lead.status,
            'title': lead.title,
        })
    return json.dumps({
        'query': query,
        'status_filter': status,
        'total_matches_in_salesforce': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'leads': results
    }, indent=2)


@tool
def salesforce_get_lead(lead_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a Salesforce lead.
    Args:
        lead_id: Salesforce lead ID (obtained from search results)
        user_id: User identifier for credential management
    Returns:
        JSON string with full lead details including name, email, company, phone, status
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'

    service = _get_service(user_id)
    try:
        lead = _run_async(service.get_lead(lead_id))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'id': lead.id,
        'first_name': lead.first_name,
        'last_name': lead.last_name,
        'email': lead.email,
        'company': lead.company,
        'phone': lead.phone,
        'status': lead.status,
        'title': lead.title,
        'created_date': lead.created_date,
        'last_modified_date': lead.last_modified_date,
    }, indent=2)


@tool
def salesforce_create_lead(
    first_name: str,
    last_name: str,
    company: str,
    email: str = '',
    phone: str = '',
    status: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new lead in Salesforce.
    Args:
        first_name: Lead first name (required)
        last_name: Lead last name (required)
        company: Company name (required)
        email: Email address (optional)
        phone: Phone number (optional)
        status: Exact Status picklist value (optional). When omitted,
            Salesforce applies this org's own configured default.
        user_id: User identifier for credential management
    Returns:
        JSON string with created lead information including the new lead ID
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        lead = _run_async(service.create_lead(
            first_name=first_name,
            last_name=last_name,
            company=company,
            email=email if email else None,
            phone=phone if phone else None,
            status=status if status else None,
        ))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Lead created successfully with ID: {lead.id}',
        'lead': {
            'id': lead.id,
            'first_name': lead.first_name,
            'last_name': lead.last_name,
            'email': lead.email,
            'company': lead.company,
            'phone': lead.phone,
            'status': lead.status,
        }
    }, indent=2)


@tool
def salesforce_update_lead(
    lead_id: str,
    first_name: str = '',
    last_name: str = '',
    email: str = '',
    company: str = '',
    phone: str = '',
    status: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing lead in Salesforce.
    Args:
        lead_id: Salesforce lead ID to update
        first_name: New first name (optional)
        last_name: New last name (optional)
        email: New email address (optional)
        company: New company name (optional)
        phone: New phone number (optional)
        status: New lead status (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with updated lead information
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    properties = {}
    if first_name:
        properties['FirstName'] = first_name
    if last_name:
        properties['LastName'] = last_name
    if email:
        properties['Email'] = email
    if company:
        properties['Company'] = company
    if phone:
        properties['Phone'] = phone
    if status:
        properties['Status'] = status
    if not properties:
        return 'Error: No properties provided to update.'
    service = _get_service(user_id)
    try:
        lead = _run_async(service.update_lead(lead_id, properties))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Lead {lead_id} updated successfully',
        'lead': {
            'id': lead.id,
            'first_name': lead.first_name,
            'last_name': lead.last_name,
            'email': lead.email,
            'company': lead.company,
            'phone': lead.phone,
            'status': lead.status,
        }
    }, indent=2)


@tool
def salesforce_search_opportunities(
    query: str = '',
    stage: str = '',
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Salesforce opportunities by name or stage.
    Args:
        query: Search query for opportunity name (optional)
        stage: Filter by stage name (optional, e.g., 'Prospecting', 'Qualification', 'Closed Won')
        max_results: Maximum number of opportunities to return (default: 10, max: 100)
        user_id: User identifier for credential management
    Returns:
        JSON string with opportunity search results including id, name, amount,
        stage, and total_matches_in_salesforce (the real total match count --
        always report this for "how many" questions, never the length of the
        `opportunities` list, which is capped at max_results)
    Examples:
        - Search by name: query='Enterprise Deal'
        - Filter by stage: stage='Prospecting'
        - Combine: query='Acme', stage='Closed Won'
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        opportunities, total = _run_async(service.search_opportunities(query, stage, max_results))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    if not opportunities:
        filter_desc = []
        if query:
            filter_desc.append(f'query: {query}')
        if stage:
            filter_desc.append(f'stage: {stage}')
        filter_str = ', '.join(filter_desc) if filter_desc else 'no filters'
        return f'No opportunities found matching criteria ({filter_str})'
    results = []
    for opp in opportunities:
        results.append({
            'id': opp.id,
            'name': opp.name,
            'amount': opp.amount,
            'stage_name': opp.stage_name,
            'close_date': opp.close_date,
            'probability': opp.probability,
            'account_id': opp.account_id,
        })
    return json.dumps({
        'query': query,
        'stage_filter': stage,
        'total_matches_in_salesforce': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'opportunities': results
    }, indent=2)


@tool
def salesforce_get_opportunity(opportunity_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a Salesforce opportunity.
    Args:
        opportunity_id: Salesforce opportunity ID (obtained from search results)
        user_id: User identifier for credential management
    Returns:
        JSON string with full opportunity details including name, amount, stage, close date
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        opp = _run_async(service.get_opportunity(opportunity_id))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'id': opp.id,
        'name': opp.name,
        'amount': opp.amount,
        'stage_name': opp.stage_name,
        'close_date': opp.close_date,
        'probability': opp.probability,
        'account_id': opp.account_id,
        'owner_id': opp.owner_id,
        'created_date': opp.created_date,
        'last_modified_date': opp.last_modified_date,
    }, indent=2)


@tool
def salesforce_create_opportunity(
    name: str,
    amount: float,
    stage_name: str,
    close_date: str,
    account_id: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new opportunity in Salesforce.
    Args:
        name: Opportunity name (required)
        amount: Deal amount in dollars (required)
        stage_name: Stage name (required, e.g., 'Prospecting', 'Qualification', 'Proposal')
        close_date: Expected close date in ISO format YYYY-MM-DD (required)
        account_id: Associated account ID (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with created opportunity information including the new opportunity ID
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        opp = _run_async(service.create_opportunity(
            name=name,
            amount=amount,
            stage_name=stage_name,
            close_date=close_date,
            account_id=account_id if account_id else None,
        ))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Opportunity created successfully with ID: {opp.id}',
        'opportunity': {
            'id': opp.id,
            'name': opp.name,
            'amount': opp.amount,
            'stage_name': opp.stage_name,
            'close_date': opp.close_date,
        }
    }, indent=2)


@tool
def salesforce_update_opportunity(
    opportunity_id: str,
    name: str = '',
    amount: float = 0,
    stage_name: str = '',
    close_date: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing opportunity in Salesforce.
    Args:
        opportunity_id: Salesforce opportunity ID to update
        name: New opportunity name (optional)
        amount: New deal amount (optional, 0 means no change)
        stage_name: New stage name (optional)
        close_date: New close date in ISO format YYYY-MM-DD (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with updated opportunity information
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    properties = {}
    if name:
        properties['Name'] = name
    if amount > 0:
        properties['Amount'] = amount
    if stage_name:
        properties['StageName'] = stage_name
    if close_date:
        properties['CloseDate'] = close_date
    if not properties:
        return 'Error: No properties provided to update.'
    service = _get_service(user_id)
    try:
        opp = _run_async(service.update_opportunity(opportunity_id, properties))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Opportunity {opportunity_id} updated successfully',
        'opportunity': {
            'id': opp.id,
            'name': opp.name,
            'amount': opp.amount,
            'stage_name': opp.stage_name,
            'close_date': opp.close_date,
        }
    }, indent=2)


@tool
def salesforce_search_accounts(
    query: str,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Salesforce accounts by name.
    Args:
        query: Search query (account name)
        max_results: Maximum number of accounts to return (default: 10, max: 100)
        user_id: User identifier for credential management
    Returns:
        JSON string with account search results including id, name, industry,
        phone, and total_matches_in_salesforce (the real total match count --
        always report this for "how many" questions, never the length of the
        `accounts` list, which is capped at max_results)
    Examples:
        - Search by name: 'Acme Corporation'
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        accounts, total = _run_async(service.search_accounts(query, max_results))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    if not accounts:
        return f'No accounts found matching query: {query}'
    results = []
    for account in accounts:
        results.append({
            'id': account.id,
            'name': account.name,
            'phone': account.phone,
            'website': account.website,
            'industry': account.industry,
            'billing_city': account.billing_city,
            'billing_country': account.billing_country,
        })
    return json.dumps({
        'query': query,
        'total_matches_in_salesforce': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'accounts': results
    }, indent=2)


@tool
def salesforce_get_account(account_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a Salesforce account.
    Args:
        account_id: Salesforce account ID (obtained from search results)
        user_id: User identifier for credential management
    Returns:
        JSON string with full account details including name, industry, phone, website
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        account = _run_async(service.get_account(account_id))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'id': account.id,
        'name': account.name,
        'phone': account.phone,
        'website': account.website,
        'industry': account.industry,
        'billing_city': account.billing_city,
        'billing_country': account.billing_country,
        'created_date': account.created_date,
    }, indent=2)


@tool
def salesforce_create_account(
    name: str,
    industry: str = '',
    website: str = '',
    phone: str = '',
    billing_city: str = '',
    billing_country: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new account (company) in Salesforce.
    Args:
        name: Account/company name (required)
        industry: Exact Industry picklist value (optional) -- search
            existing accounts first if unsure which values this org accepts
        website: Website URL (optional)
        phone: Phone number (optional)
        billing_city: Billing city (optional)
        billing_country: Full country name, e.g. "United States" -- NOT an
            abbreviation like "USA", which this org's address validation
            rejects outright (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with created account information including the new account ID
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        account = _run_async(service.create_account(
            name=name,
            industry=industry if industry else None,
            website=website if website else None,
            phone=phone if phone else None,
            billing_city=billing_city if billing_city else None,
            billing_country=billing_country if billing_country else None,
        ))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Account created successfully with ID: {account.id}',
        'account': {
            'id': account.id,
            'name': account.name,
            'industry': account.industry,
            'website': account.website,
            'phone': account.phone,
        }
    }, indent=2)


@tool
def salesforce_update_account(
    account_id: str,
    name: str = '',
    industry: str = '',
    website: str = '',
    phone: str = '',
    billing_city: str = '',
    billing_country: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing account in Salesforce.
    Args:
        account_id: Salesforce account ID to update
        name: New account name (optional)
        industry: New exact Industry picklist value (optional)
        website: New website URL (optional)
        phone: New phone number (optional)
        billing_city: New billing city (optional)
        billing_country: New full country name, e.g. "United States" (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with updated account information
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    properties = {}
    if name:
        properties['Name'] = name
    if industry:
        properties['Industry'] = industry
    if website:
        properties['Website'] = website
    if phone:
        properties['Phone'] = phone
    if billing_city:
        properties['BillingCity'] = billing_city
    if billing_country:
        properties['BillingCountry'] = billing_country
    if not properties:
        return 'Error: No properties provided to update.'
    service = _get_service(user_id)
    try:
        account = _run_async(service.update_account(account_id, properties))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Account {account_id} updated successfully',
        'account': {
            'id': account.id,
            'name': account.name,
            'industry': account.industry,
            'website': account.website,
            'phone': account.phone,
        }
    }, indent=2)


@tool
def salesforce_search_contacts(
    query: str,
    max_results: int = 10,
    user_id: str = 'default'
) -> str:
    """Search Salesforce contacts (people tied to an Account) by name or email.

    Distinct from salesforce_search_leads: a Lead is an unqualified prospect,
    a Contact is a person already tied to an Account (typically created by
    converting a Lead, or added directly). Use this one when the user asks
    about "contacts" specifically, not "leads".
    Args:
        query: Search query (name or email)
        max_results: Maximum number of contacts to return (default: 10, max: 100)
        user_id: User identifier for credential management
    Returns:
        JSON string with contact search results including id, name, email,
        title, account_id, and total_matches_in_salesforce (the real total
        match count -- always report this for "how many" questions, never
        the length of the `contacts` list, which is capped at max_results)
    Examples:
        - Search by name: 'John Smith'
        - Search by email: 'john@example.com'
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        contacts, total = _run_async(service.search_contacts(query, max_results))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    if not contacts:
        return f'No contacts found matching query: {query}'
    results = []
    for contact in contacts:
        results.append({
            'id': contact.id,
            'first_name': contact.first_name,
            'last_name': contact.last_name,
            'email': contact.email,
            'phone': contact.phone,
            'title': contact.title,
            'account_id': contact.account_id,
        })
    return json.dumps({
        'query': query,
        'total_matches_in_salesforce': total,
        'returned_count': len(results),
        'truncated': total > len(results),
        'contacts': results
    }, indent=2)


@tool
def salesforce_get_contact(contact_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a Salesforce contact.
    Args:
        contact_id: Salesforce contact ID (obtained from search results)
        user_id: User identifier for credential management
    Returns:
        JSON string with full contact details including name, email, phone, title, account
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        contact = _run_async(service.get_contact(contact_id))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'id': contact.id,
        'first_name': contact.first_name,
        'last_name': contact.last_name,
        'email': contact.email,
        'phone': contact.phone,
        'title': contact.title,
        'account_id': contact.account_id,
        'created_date': contact.created_date,
        'last_modified_date': contact.last_modified_date,
    }, indent=2)


@tool
def salesforce_create_contact(
    last_name: str,
    first_name: str = '',
    email: str = '',
    phone: str = '',
    title: str = '',
    account_id: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new contact in Salesforce.
    Args:
        last_name: Last name (required)
        first_name: First name (optional)
        email: Email address (optional)
        phone: Phone number (optional)
        title: Job title (optional)
        account_id: Associated account ID (optional, but a Contact is
            normally tied to an Account -- search accounts first to find it)
        user_id: User identifier for credential management
    Returns:
        JSON string with created contact information including the new contact ID
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    service = _get_service(user_id)
    try:
        contact = _run_async(service.create_contact(
            last_name=last_name,
            first_name=first_name if first_name else None,
            email=email if email else None,
            phone=phone if phone else None,
            title=title if title else None,
            account_id=account_id if account_id else None,
        ))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Contact created successfully with ID: {contact.id}',
        'contact': {
            'id': contact.id,
            'first_name': contact.first_name,
            'last_name': contact.last_name,
            'email': contact.email,
            'phone': contact.phone,
            'title': contact.title,
            'account_id': contact.account_id,
        }
    }, indent=2)


@tool
def salesforce_update_contact(
    contact_id: str,
    first_name: str = '',
    last_name: str = '',
    email: str = '',
    phone: str = '',
    title: str = '',
    account_id: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing contact in Salesforce.
    Args:
        contact_id: Salesforce contact ID to update
        first_name: New first name (optional)
        last_name: New last name (optional)
        email: New email address (optional)
        phone: New phone number (optional)
        title: New job title (optional)
        account_id: New associated account ID (optional)
        user_id: User identifier for credential management
    Returns:
        JSON string with updated contact information
    """
    if not salesforce_auth_manager.is_authenticated(user_id):
        return 'Error: Salesforce not connected. Please connect your Salesforce account first.'
    properties = {}
    if first_name:
        properties['FirstName'] = first_name
    if last_name:
        properties['LastName'] = last_name
    if email:
        properties['Email'] = email
    if phone:
        properties['Phone'] = phone
    if title:
        properties['Title'] = title
    if account_id:
        properties['AccountId'] = account_id
    if not properties:
        return 'Error: No properties provided to update.'
    service = _get_service(user_id)
    try:
        contact = _run_async(service.update_contact(contact_id, properties))
    except SalesforceAPIError as e:
        return f'Salesforce API error: {e.message}'
    return json.dumps({
        'status': 'success',
        'message': f'Contact {contact_id} updated successfully',
        'contact': {
            'id': contact.id,
            'first_name': contact.first_name,
            'last_name': contact.last_name,
            'email': contact.email,
            'phone': contact.phone,
            'title': contact.title,
            'account_id': contact.account_id,
        }
    }, indent=2)


SALESFORCE_TOOLS = [
    salesforce_search_leads,
    salesforce_get_lead,
    salesforce_create_lead,
    salesforce_update_lead,
    salesforce_search_opportunities,
    salesforce_get_opportunity,
    salesforce_create_opportunity,
    salesforce_update_opportunity,
    salesforce_search_accounts,
    salesforce_get_account,
    salesforce_create_account,
    salesforce_update_account,
    salesforce_search_contacts,
    salesforce_get_contact,
    salesforce_create_contact,
    salesforce_update_contact,
]








