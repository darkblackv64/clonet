"""Tests for the lazy-placeholder detect-and-retry mechanism.

Live testing found a non-deterministic model failure (2 of 3 repeated
runs correct, at temperature 0): asked a question spanning two systems
where only one was connected, the model sometimes wrote a placeholder
like "(calling...)" instead of actually calling the tool for the
connected system and using its real result. A prompt instruction alone
doesn't reliably prevent this, so `_looks_like_lazy_placeholder` plus a
one-shot corrective retry backs it with something deterministic: if the
signature is detected, always retry once, regardless of model variance.
"""

from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.messages import HumanMessage

from auth.supabase import CurrentUser
from models import ChatRequest
from routers.chat import _looks_like_lazy_placeholder
from routers.chat import send_message


class TestLooksLikeLazyPlaceholder:
    def test_detects_calling_placeholder(self):
        assert _looks_like_lazy_placeholder("Total opportunities: (calling…)") is True

    def test_detects_bracketed_pending_placeholder(self):
        text = "Total opportunities: [availability pending actual data fetch after connection]"
        assert _looks_like_lazy_placeholder(text) is True

    def test_detects_fetching_and_checking_variants(self):
        assert _looks_like_lazy_placeholder("Revenue: (fetching now)") is True
        assert _looks_like_lazy_placeholder("Status: [checking...]") is True

    def test_real_content_is_not_flagged(self):
        assert _looks_like_lazy_placeholder("You have 23 deals worth $857,000.") is False

    def test_parenthetical_without_a_trigger_verb_is_not_flagged(self):
        assert _looks_like_lazy_placeholder("Closed Won (3 deals) this quarter.") is False

    def test_empty_text_is_not_flagged(self):
        assert _looks_like_lazy_placeholder("") is False


def _fake_session_row():
    row = MagicMock()
    row.id = uuid4()
    row.user_id = uuid4()
    row.deal_id = None
    return row


def _fake_message_row():
    row = MagicMock()
    row.created_at = "2026-01-01T00:00:00Z"
    return row


class TestSendMessageRetriesOnLazyPlaceholder:
    async def test_retries_once_and_uses_the_corrected_response(self):
        session_row = _fake_session_row()
        request = ChatRequest(message="What's my combined pipeline?")
        user = CurrentUser(user_id=session_row.user_id)
        orchestrator = MagicMock()
        orchestrator.ainvoke = AsyncMock(side_effect=[
            {"messages": [HumanMessage(content=request.message), AIMessage(content="Pipeline: (calling…)")]},
            {"messages": [HumanMessage(content=request.message), AIMessage(content="Pipeline: $857,000 across 23 deals.")]},
        ])

        with (
            patch("routers.chat._resolve_or_create_session", AsyncMock(return_value=session_row)),
            patch("routers.chat._ensure_deal_memory", AsyncMock(return_value=None)),
            patch("routers.chat.messages_repo.list_for_session", AsyncMock(return_value=[])),
            patch("routers.chat.messages_repo.add", AsyncMock(return_value=_fake_message_row())),
            patch("routers.chat.sessions_repo.touch", AsyncMock()),
            patch("routers.chat._load_confirmation_envelopes", AsyncMock(return_value=[])),
        ):
            response = await send_message(
                request=request, user=user, db=AsyncMock(), orchestrator=orchestrator,
            )

        assert orchestrator.ainvoke.await_count == 2
        assert response.message == "Pipeline: $857,000 across 23 deals."
        assert "(calling" not in response.message

    async def test_no_retry_when_response_is_already_fine(self):
        session_row = _fake_session_row()
        request = ChatRequest(message="How many deals do I have?")
        user = CurrentUser(user_id=session_row.user_id)
        orchestrator = MagicMock()
        orchestrator.ainvoke = AsyncMock(return_value={
            "messages": [HumanMessage(content=request.message), AIMessage(content="You have 23 deals.")]
        })

        with (
            patch("routers.chat._resolve_or_create_session", AsyncMock(return_value=session_row)),
            patch("routers.chat._ensure_deal_memory", AsyncMock(return_value=None)),
            patch("routers.chat.messages_repo.list_for_session", AsyncMock(return_value=[])),
            patch("routers.chat.messages_repo.add", AsyncMock(return_value=_fake_message_row())),
            patch("routers.chat.sessions_repo.touch", AsyncMock()),
            patch("routers.chat._load_confirmation_envelopes", AsyncMock(return_value=[])),
        ):
            response = await send_message(
                request=request, user=user, db=AsyncMock(), orchestrator=orchestrator,
            )

        assert orchestrator.ainvoke.await_count == 1
        assert response.message == "You have 23 deals."
