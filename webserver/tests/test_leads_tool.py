"""Tests for agents.leads_tool — the chat agent's view into Clonett's own
backlog, built after live testing found the agent had no way to answer
"what's pending my approval" or "what happened with <lead>" and guessed
at an unrelated external CRM instead.
"""

import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from agents.context import AgentRequestContext
from agents.leads_tool import _get_lead_detail_impl
from agents.leads_tool import _list_pending_approvals_impl
from agents.leads_tool import _search_leads_impl
from agents.leads_tool import get_lead_detail
from agents.leads_tool import list_pending_approvals
from agents.leads_tool import search_leads


def _fake_scoped_session():
    """A `create_scoped_session` replacement whose `async with
    create_scoped_session() as db` works, without touching a real
    database."""
    @asynccontextmanager
    async def _session():
        yield MagicMock()

    return _session()


def _make_lead(**overrides):
    # MagicMock(name=...) is special-cased (sets the mock's repr, not a
    # `.name` attribute) -- set it explicitly afterward instead.
    defaults = dict(
        id=uuid4(), email="maria@acme.com",
        company_name="Acme Corp", status="replied", priority_score=5.0,
        deal_id=None, last_contacted_at=None, research=None,
    )
    name = overrides.pop("name", "Maria Lopez")
    defaults.update(overrides)
    lead = MagicMock(**defaults)
    lead.name = name
    return lead


class TestSearchLeadsImpl:
    async def test_returns_error_outside_agent_context(self):
        with patch("agents.leads_tool.get_agent_context", return_value=None):
            result = await _search_leads_impl("", "")
        assert "error" in result

    async def test_filters_by_text_query_across_name_email_company(self):
        leads = [
            _make_lead(name="Maria Lopez", email="maria@acme.com", company_name="Acme Corp"),
            _make_lead(name="John Smith", email="john@other.com", company_name="Other Co"),
        ]
        with (
            patch("agents.leads_tool.get_agent_context", return_value=AgentRequestContext(user_id=uuid4())),
            patch("agents.leads_tool.create_scoped_session", side_effect=_fake_scoped_session),
            patch("agents.leads_tool.leads_repo.list_for_user", AsyncMock(return_value=leads)),
        ):
            result = await _search_leads_impl("acme", "")
        assert result["total_matching"] == 1
        assert result["leads"][0]["name"] == "Maria Lopez"

    async def test_empty_query_returns_all(self):
        leads = [_make_lead(), _make_lead(name="Second Lead", email="b@acme.com")]
        with (
            patch("agents.leads_tool.get_agent_context", return_value=AgentRequestContext(user_id=uuid4())),
            patch("agents.leads_tool.create_scoped_session", side_effect=_fake_scoped_session),
            patch("agents.leads_tool.leads_repo.list_for_user", AsyncMock(return_value=leads)),
        ):
            result = await _search_leads_impl("", "")
        assert result["total_matching"] == 2

    def test_tool_wrapper_returns_json_string(self):
        with patch("agents.leads_tool._run_async", return_value={"total_matching": 0, "leads": []}):
            raw = search_leads.func(query="x", status="")
        assert json.loads(raw) == {"total_matching": 0, "leads": []}


class TestGetLeadDetailImpl:
    async def test_returns_error_outside_agent_context(self):
        with patch("agents.leads_tool.get_agent_context", return_value=None):
            result = await _get_lead_detail_impl("maria")
        assert "error" in result

    async def test_no_match_returns_error(self):
        with (
            patch("agents.leads_tool.get_agent_context", return_value=AgentRequestContext(user_id=uuid4())),
            patch("agents.leads_tool.create_scoped_session", side_effect=_fake_scoped_session),
            patch("agents.leads_tool.leads_repo.list_for_user", AsyncMock(return_value=[])),
        ):
            result = await _get_lead_detail_impl("nobody")
        assert "error" in result

    async def test_multiple_matches_returns_disambiguation_list(self):
        leads = [
            _make_lead(name="Maria Lopez"),
            _make_lead(name="Maria Garcia", email="mg@acme.com"),
        ]
        with (
            patch("agents.leads_tool.get_agent_context", return_value=AgentRequestContext(user_id=uuid4())),
            patch("agents.leads_tool.create_scoped_session", side_effect=_fake_scoped_session),
            patch("agents.leads_tool.leads_repo.list_for_user", AsyncMock(return_value=leads)),
        ):
            result = await _get_lead_detail_impl("maria")
        assert result["ambiguous"] is True
        assert len(result["candidates"]) == 2

    async def test_exact_email_match_returns_full_detail_with_thread(self):
        lead = _make_lead(email="maria@acme.com", research={"summary": "Series B fintech"})
        message = MagicMock(
            direction="outbound", kind="initial", status="sent",
            subject="Hi", body="Hello there, " * 50,
        )
        message.created_at.isoformat.return_value = "2026-01-01T00:00:00"
        with (
            patch("agents.leads_tool.get_agent_context", return_value=AgentRequestContext(user_id=uuid4())),
            patch("agents.leads_tool.create_scoped_session", side_effect=_fake_scoped_session),
            patch("agents.leads_tool.leads_repo.list_for_user", AsyncMock(return_value=[lead])),
            patch("agents.leads_tool.lead_messages_repo.list_for_lead", AsyncMock(return_value=[message])),
        ):
            result = await _get_lead_detail_impl("maria@acme.com")
        assert result["research_summary"] == "Series B fintech"
        assert len(result["thread"]) == 1
        assert result["thread"][0]["subject"] == "Hi"

    def test_tool_wrapper_returns_json_string(self):
        with patch("agents.leads_tool._run_async", return_value={"error": "No lead found"}):
            raw = get_lead_detail.func(name_or_email="nobody")
        assert json.loads(raw) == {"error": "No lead found"}


class TestListPendingApprovalsImpl:
    async def test_returns_error_outside_agent_context(self):
        with patch("agents.leads_tool.get_agent_context", return_value=None):
            result = await _list_pending_approvals_impl()
        assert "error" in result

    async def test_summarizes_each_pending_row(self):
        row = MagicMock(
            id=uuid4(), provider="gmail", action="send_email",
            payload={"to": "lead@acme.com", "subject": "Hi"}, lead_id=uuid4(),
        )
        row.created_at.isoformat.return_value = "2026-01-01T00:00:00"
        with (
            patch("agents.leads_tool.get_agent_context", return_value=AgentRequestContext(user_id=uuid4())),
            patch("agents.leads_tool.create_scoped_session", side_effect=_fake_scoped_session),
            patch("agents.leads_tool.crm_audit_repo.list_for_user", AsyncMock(return_value=[row])),
        ):
            result = await _list_pending_approvals_impl()
        assert result["total_pending"] == 1
        assert "lead@acme.com" in result["items"][0]["summary"]
        assert result["items"][0]["lead_id"] == str(row.lead_id)

    def test_tool_wrapper_returns_json_string(self):
        with patch("agents.leads_tool._run_async", return_value={"total_pending": 0, "items": []}):
            raw = list_pending_approvals.func()
        assert json.loads(raw) == {"total_pending": 0, "items": []}
