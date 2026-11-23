"""Tests for services.lead_timezone -- phone-based recipient timezone
inference, added so outreach follow-ups can propose meeting times in
the recipient's own timezone instead of only ever knowing the sender's."""

from services.lead_timezone import infer_timezone_from_phone


class TestInferTimezoneFromPhone:
    def test_japan_number_resolves_to_asia_tokyo(self):
        assert infer_timezone_from_phone("+81-3-4567-8901") == "Asia/Tokyo"

    def test_uk_number_resolves_to_europe_london(self):
        assert infer_timezone_from_phone("+44 20 7946 0958") == "Europe/London"

    def test_us_number_in_a_single_timezone_area_code_resolves(self):
        # 415 is San Francisco -- unambiguously Pacific time.
        assert infer_timezone_from_phone("+1-415-555-0132") == "America/Los_Angeles"

    def test_none_phone_returns_none(self):
        assert infer_timezone_from_phone(None) is None

    def test_empty_phone_returns_none(self):
        assert infer_timezone_from_phone("") is None
        assert infer_timezone_from_phone("   ") is None

    def test_local_format_with_no_country_code_returns_none(self):
        """No default region to assume for an arbitrary CSV row -- a bare
        local number can't be resolved, and must not be guessed at."""
        assert infer_timezone_from_phone("415-555-0132") is None

    def test_garbage_input_returns_none_not_raises(self):
        assert infer_timezone_from_phone("not a phone number") is None

    def test_invalid_number_returns_none(self):
        assert infer_timezone_from_phone("+1-000-000-0000") is None
