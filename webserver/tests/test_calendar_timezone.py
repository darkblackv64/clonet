"""Regression tests for Google Calendar timezone bugs found via live
testing against a real (non-UTC, America/Guayaquil) calendar:

1. calendar_create_event / calendar_update_event hardcoded `timeZone:
   'UTC'` on every write. A naive "10:00:00" (what a user means by
   "10am") was silently created at 10am UTC -- 5am local for this
   calendar, a 5-hour scheduling error on the one capability this whole
   product's premise depends on.
2. calendar_find_free_slots unconditionally raised "can't compare
   offset-naive and offset-aware datetimes" -- `now` was tz-aware (UTC)
   but generated slots were naive. This tool never successfully returned
   a result for anyone.
3. Even past that crash, slots were generated from literal hour numbers
   with no timezone concept, and busy times had their real UTC offset
   discarded via `.replace(tzinfo=None)` instead of converted --
   "9 AM" meant 9 AM UTC, not 9 AM where the owner actually is.
4. calendar_check_availability forced the given date's day boundary to
   UTC midnight instead of the owner's local midnight, shifting the
   whole day window by the owner's UTC offset.

All four fixed by reading the calendar's own real timezone
(`calendars().get(calendarId='primary')`) instead of assuming UTC.
"""

import json
from datetime import datetime
from unittest.mock import MagicMock
from unittest.mock import patch

from integrations.calendar.tools import calendar_check_availability
from integrations.calendar.tools import calendar_create_event
from integrations.calendar.tools import calendar_find_free_slots
from integrations.calendar.tools import calendar_get_events
from integrations.calendar.tools import calendar_update_event


def _fake_service(timezone='America/Guayaquil'):
    service = MagicMock()
    service.calendars.return_value.get.return_value.execute.return_value = {'timeZone': timezone}
    return service


class TestCreateEventUsesRealTimezone:
    def test_event_body_tagged_with_real_calendar_timezone_not_utc(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.insert.return_value.execute.return_value = {
            'id': 'evt1', 'htmlLink': 'http://x',
        }
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            calendar_create_event.func(
                title="Call", start_time="2026-10-21T10:00:00", end_time="2026-10-21T10:30:00",
                user_id="u1",
            )
        _, kwargs = service.events.return_value.insert.call_args
        body = kwargs['body']
        assert body['start']['timeZone'] == 'America/Guayaquil'
        assert body['end']['timeZone'] == 'America/Guayaquil'
        assert body['start']['dateTime'] == '2026-10-21T10:00:00'

    def test_utc_calendar_still_gets_utc(self):
        service = _fake_service('UTC')
        service.events.return_value.insert.return_value.execute.return_value = {
            'id': 'evt1', 'htmlLink': 'http://x',
        }
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            calendar_create_event.func(
                title="Call", start_time="2026-10-21T10:00:00", end_time="2026-10-21T10:30:00",
                user_id="u1",
            )
        _, kwargs = service.events.return_value.insert.call_args
        assert kwargs['body']['start']['timeZone'] == 'UTC'


class TestUpdateEventUsesRealTimezone:
    def test_new_start_time_tagged_with_real_calendar_timezone(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.get.return_value.execute.return_value = {
            'id': 'evt1', 'summary': 'Old', 'start': {}, 'end': {},
        }
        service.events.return_value.update.return_value.execute.return_value = {'id': 'evt1'}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            calendar_update_event.func(event_id="evt1", start_time="2026-10-21T14:00:00", user_id="u1")
        _, kwargs = service.events.return_value.update.call_args
        assert kwargs['body']['start']['timeZone'] == 'America/Guayaquil'

    def test_does_not_fetch_timezone_when_no_time_change_requested(self):
        """Avoid the extra API call entirely when it's not needed."""
        service = _fake_service('America/Guayaquil')
        service.events.return_value.get.return_value.execute.return_value = {
            'id': 'evt1', 'summary': 'Old', 'start': {}, 'end': {},
        }
        service.events.return_value.update.return_value.execute.return_value = {'id': 'evt1'}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            calendar_update_event.func(event_id="evt1", title="New Title", user_id="u1")
        service.calendars.return_value.get.assert_not_called()


class TestFindFreeSlotsDoesNotCrashAndUsesRealTimezone:
    def test_does_not_raise_naive_vs_aware_comparison_error(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {'items': []}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_find_free_slots.func(user_id="u1")
        parsed = json.loads(raw)
        assert parsed['total_slots_found'] > 0

    def test_slots_are_tagged_with_the_real_calendar_offset(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {'items': []}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_find_free_slots.func(user_id="u1")
        parsed = json.loads(raw)
        assert all(slot['start'].endswith('-05:00') for slot in parsed['free_slots'])

    def test_busy_event_in_local_morning_blocks_a_local_morning_slot(self):
        """A busy event stored with its real UTC offset must correctly
        block the equivalent LOCAL slot, not a UTC-numbered one."""
        service = _fake_service('America/Guayaquil')
        tomorrow = datetime.now().date()
        busy_date = tomorrow.strftime('%Y-%m-%d')
        service.events.return_value.list.return_value.execute.return_value = {
            'items': [{
                'start': {'dateTime': f'{busy_date}T09:00:00-05:00'},
                'end': {'dateTime': f'{busy_date}T09:30:00-05:00'},
            }]
        }
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_find_free_slots.func(duration_minutes=30, days_ahead=1, user_id="u1")
        parsed = json.loads(raw)
        nine_am_slots = [s for s in parsed['free_slots'] if s['start'].startswith(f'{busy_date}T09:00:00')]
        assert nine_am_slots == []


class TestCheckAvailabilityUsesRealTimezone:
    def test_day_window_uses_real_calendar_timezone_not_utc_midnight(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {'items': []}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            calendar_check_availability.func(date="2026-10-21", user_id="u1")
        _, kwargs = service.events.return_value.list.call_args
        assert kwargs['timeMin'] == '2026-10-21T00:00:00-05:00'
        assert kwargs['timeMax'] == '2026-10-22T00:00:00-05:00'


class TestCalendarTimezoneIsExposedToTheAgent:
    """Before this, nothing surfaced the real IANA zone name anywhere --
    only bare "-05:00" offsets in event timestamps. Asked "what timezone
    is my calendar in," the agent confidently answered "Central Time" for
    a calendar actually set to America/Guayaquil (same offset, wrong
    zone): a hallucination caused by having no real data to answer from.
    Found via live conversation testing."""

    def test_get_events_includes_real_timezone_name(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {
            'items': [{'id': 'e1', 'summary': 'Call', 'start': {'dateTime': '2026-10-12T09:00:00-05:00'}, 'end': {'dateTime': '2026-10-12T09:30:00-05:00'}}]
        }
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_get_events.func(user_id="u1")
        parsed = json.loads(raw)
        assert parsed['calendar_timezone'] == 'America/Guayaquil'

    def test_get_events_includes_real_timezone_name_even_with_no_events(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {'items': []}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_get_events.func(user_id="u1")
        parsed = json.loads(raw)
        assert parsed['calendar_timezone'] == 'America/Guayaquil'
        assert parsed['total_events'] == 0

    def test_check_availability_includes_real_timezone_name(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {'items': []}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_check_availability.func(date="2026-10-21", user_id="u1")
        parsed = json.loads(raw)
        assert parsed['calendar_timezone'] == 'America/Guayaquil'

    def test_find_free_slots_includes_real_timezone_name(self):
        service = _fake_service('America/Guayaquil')
        service.events.return_value.list.return_value.execute.return_value = {'items': []}
        with patch(
            "integrations.calendar.tools.get_calendar_service", return_value=service,
        ):
            raw = calendar_find_free_slots.func(user_id="u1")
        parsed = json.loads(raw)
        assert parsed['calendar_timezone'] == 'America/Guayaquil'
