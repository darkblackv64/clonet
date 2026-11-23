"""Tests for services.lead_reply_intent — reply classification."""

from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

from services.lead_reply_intent import _parse_intent
from services.lead_reply_intent import classify_reply


class TestParseIntent:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("interested", "interested"),
            ("Interested", "interested"),
            ("  interested  ", "interested"),
            ("interested.", "interested"),
            ("interested!", "interested"),
            ('"interested"', "interested"),
            ("meeting_time_proposed", "meeting_time_proposed"),
            ("declined", "declined"),
            ("opt_out", "opt_out"),
            ("out_of_office", "out_of_office"),
            ("unclear", "unclear"),
            # Multi-word model output: only the first token is consulted.
            ("interested, they want a call", "interested"),
        ],
    )
    def test_recognizes_valid_categories(self, raw, expected):
        assert _parse_intent(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "maybe",
            "objection",  # removed category — must no longer be recognized
            "question",  # removed category — must no longer be recognized
            "I'm not sure how to classify this one",
        ],
    )
    def test_defaults_to_unclear_on_anything_else(self, raw):
        assert _parse_intent(raw) == "unclear"


class TestClassifyReply:
    async def test_returns_parsed_intent_from_llm_response(self):
        fake_response = type("Resp", (), {"content": "meeting_time_proposed"})()
        fake_llm = AsyncMock()
        fake_llm.bind = MagicMock(return_value=fake_llm)  # .bind(max_tokens=...) keeps the same mock
        fake_llm.ainvoke.return_value = fake_response

        with patch("services.lead_reply_intent.get_llm", return_value=fake_llm):
            result = await classify_reply(
                reply_body="How about Tuesday at 2pm?",
                thread_context="No prior messages.",
            )

        assert result == "meeting_time_proposed"
        fake_llm.ainvoke.assert_awaited_once()

    async def test_never_raises_reports_classifier_error_on_llm_failure(self):
        fake_llm = AsyncMock()
        fake_llm.bind = MagicMock(return_value=fake_llm)  # .bind(max_tokens=...) keeps the same mock
        fake_llm.ainvoke.side_effect = RuntimeError("provider down")

        with patch("services.lead_reply_intent.get_llm", return_value=fake_llm):
            result = await classify_reply(reply_body="hi", thread_context="")

        # Not "unclear": that one converts the lead; a failed call must not.
        assert result == "classifier_error"


class TestCircuitBreaker:
    """A provider that refuses calls must not be hit again on every sync."""

    @pytest.fixture(autouse=True)
    def _reset(self):
        from services import lead_reply_intent

        lead_reply_intent._blocked_until = 0.0
        yield
        lead_reply_intent._blocked_until = 0.0

    @staticmethod
    def _llm(error):
        llm = AsyncMock()
        llm.bind = MagicMock(return_value=llm)
        llm.ainvoke.side_effect = error
        return llm

    async def test_a_daily_limit_stops_further_model_calls(self):
        llm = self._llm(RuntimeError("429 Rate limit exceeded: free-models-per-day"))
        with patch("services.lead_reply_intent.get_llm", return_value=llm):
            first = await classify_reply(reply_body="hi", thread_context="")
            second = await classify_reply(reply_body="hi", thread_context="")
        assert first == second == "classifier_error"
        assert llm.ainvoke.await_count == 1, "second call should not reach the model"

    async def test_an_unknown_error_keeps_trying(self):
        llm = self._llm(RuntimeError("connection reset"))
        with patch("services.lead_reply_intent.get_llm", return_value=llm):
            await classify_reply(reply_body="hi", thread_context="")
            await classify_reply(reply_body="hi", thread_context="")
        assert llm.ainvoke.await_count == 2

    def test_cooldowns_by_error_type(self):
        from services.lead_reply_intent import _cooldown_seconds

        assert 0 < _cooldown_seconds("free-models-per-day") <= 24 * 3600
        assert _cooldown_seconds("Error code: 402") == 30 * 60
        assert _cooldown_seconds("RateLimitError 429") == 10 * 60
        assert _cooldown_seconds("ValueError: boom") == 0
