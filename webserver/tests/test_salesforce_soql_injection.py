"""Regression tests for unescaped SOQL string literals in every Salesforce
search method -- same bug class, and the same fix, as the Drive query
injection found and fixed earlier this session
(integrations/drive/tools.py's `_escape_drive_query_literal`).

search_leads/search_opportunities/search_accounts/search_contacts all
built their WHERE clause via raw f-string interpolation of the caller's
query (and, for leads/opportunities, the status/stage filter too)
straight into a single-quoted SOQL literal. Any value containing an
apostrophe -- a completely realistic company name like "O'Brien & Sons"
-- broke the query outright with a MALFORMED_QUERY error. Fixed with
`_escape_soql_literal`, SOQL's standard backslash-then-quote escaping.
"""

from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.salesforce.service import SalesforceService
from integrations.salesforce.service import _escape_soql_literal


def _empty_response():
    return {'totalSize': 0, 'done': True, 'records': []}


class TestEscapeSoqlLiteral:
    def test_escapes_a_single_apostrophe(self):
        assert _escape_soql_literal("O'Brien") == "O\\'Brien"

    def test_escapes_backslash_before_quote(self):
        assert _escape_soql_literal("a\\b'c") == "a\\\\b\\'c"

    def test_leaves_ordinary_text_untouched(self):
        assert _escape_soql_literal("Acme Corp") == "Acme Corp"


class TestSearchMethodsEscapeTheQueryInTheSentSoql:
    async def test_search_leads_escapes_query_and_status(self):
        service = SalesforceService(user_id='u1')
        with patch.object(service, '_make_request', AsyncMock(return_value=_empty_response())) as req:
            await service.search_leads(query="O'Brien", status="New's")
        sent_soql = req.call_args.kwargs['params']['q']
        assert "O\\'Brien" in sent_soql
        assert "New\\'s" in sent_soql
        assert "O'Brien" not in sent_soql.replace("O\\'Brien", "")

    async def test_search_opportunities_escapes_query_and_stage(self):
        service = SalesforceService(user_id='u1')
        with patch.object(service, '_make_request', AsyncMock(return_value=_empty_response())) as req:
            await service.search_opportunities(query="Raphael's Deal", stage="Won't Close")
        sent_soql = req.call_args.kwargs['params']['q']
        assert "Raphael\\'s Deal" in sent_soql
        assert "Won\\'t Close" in sent_soql

    async def test_search_accounts_escapes_query(self):
        service = SalesforceService(user_id='u1')
        with patch.object(service, '_make_request', AsyncMock(return_value=_empty_response())) as req:
            await service.search_accounts(query="O'Brien & Sons")
        sent_soql = req.call_args.kwargs['params']['q']
        assert "O\\'Brien & Sons" in sent_soql

    async def test_search_contacts_escapes_query(self):
        service = SalesforceService(user_id='u1')
        with patch.object(service, '_make_request', AsyncMock(return_value=_empty_response())) as req:
            await service.search_contacts(query="D'Angelo")
        sent_soql = req.call_args.kwargs['params']['q']
        assert "D\\'Angelo" in sent_soql
