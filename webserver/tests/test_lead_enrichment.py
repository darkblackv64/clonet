"""Tests for services.lead_enrichment — web research on a lead."""

import asyncio
from unittest.mock import MagicMock
from unittest.mock import patch

from services import lead_enrichment
from services.lead_enrichment import enrich_lead


def _fake_tool(result=None, exc=None):
    tool = MagicMock()
    if exc:
        tool.func.side_effect = exc
    else:
        tool.func.return_value = result
    return tool


class TestEnrichLead:
    async def test_no_company_skips_research_without_calling_the_agent(self):
        tool = _fake_tool('x')
        with patch.object(lead_enrichment, 'deep_research', tool):
            out = await enrich_lead(name='Ana', company_name=None)
        assert 'no company_name' in out['error'] and 'summary' not in out
        tool.func.assert_not_called()

    async def test_empty_company_string_is_treated_as_missing(self):
        with patch.object(lead_enrichment, 'deep_research', _fake_tool('x')):
            assert 'error' in await enrich_lead(name='Ana', company_name='')

    async def test_success_returns_summary_and_timestamp(self):
        with patch.object(lead_enrichment, 'deep_research', _fake_tool('Acme sells anvils.')):
            out = await enrich_lead(name='Ana Ruiz', company_name='Acme')
        assert out['summary'] == 'Acme sells anvils.' and out['generated_at']
        assert 'error' not in out

    async def test_query_names_the_person_and_company(self):
        tool = _fake_tool('ok')
        with patch.object(lead_enrichment, 'deep_research', tool):
            await enrich_lead(name='Ana Ruiz', company_name='Acme')
        query = tool.func.call_args.args[0]
        assert 'Ana Ruiz' in query and 'Acme' in query

    async def test_agent_exception_becomes_an_error_snapshot_not_a_crash(self):
        with patch.object(lead_enrichment, 'deep_research', _fake_tool(exc=RuntimeError('tavily 500'))):
            out = await enrich_lead(name='Ana', company_name='Acme')
        assert out['error'] == 'tavily 500' and 'summary' not in out

    async def test_long_error_messages_are_truncated(self):
        with patch.object(lead_enrichment, 'deep_research', _fake_tool(exc=RuntimeError('x' * 1000))):
            out = await enrich_lead(name='Ana', company_name='Acme')
        assert len(out['error']) == 300

    async def test_timeout_is_reported_as_timeout(self):
        with patch.object(lead_enrichment, 'deep_research', _fake_tool('late')), \
             patch.object(lead_enrichment, '_RESEARCH_TIMEOUT_SECONDS', 0.01), \
             patch.object(lead_enrichment.asyncio, 'to_thread',
                          lambda *a, **k: asyncio.sleep(1)):
            out = await enrich_lead(name='Ana', company_name='Acme')
        assert out['error'] == 'timeout'
