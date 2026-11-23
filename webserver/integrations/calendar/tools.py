import json
from datetime import datetime, timedelta, timezone
from typing import Dict
from zoneinfo import ZoneInfo

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from langchain_core.tools import tool

from integrations.google import google_auth_manager


def get_calendar_service(user_id: str = 'default'):
    """Get or create Google Calendar API service for a user.

    Reads from `google_auth_manager`'s store (hydrated from
    `integration_credentials` on startup, resolves the real authenticated
    user, handles refresh) rather than a tools-local cache — see
    `integrations/gmail/tools.py`'s `get_gmail_service` for why.

    Args:
        user_id: User identifier for credential management

    Returns:
        Calendar API service instance or None if not authenticated
    """
    creds = google_auth_manager.get_credentials('calendar', user_id)
    if not creds or not creds.valid:
        return None
    return build('calendar', 'v3', credentials=creds)


def _get_calendar_timezone(service) -> str:
    """Return the user's real primary-calendar timezone (e.g. "America/Guayaquil").

    Every write/local-time computation in this file used to hardcode UTC,
    which only looks correct for a user actually in UTC. Confirmed live:
    creating an event with start_time='...T10:00:00' (what a user means by
    "10am", no offset) against a real Guayaquil (UTC-5) calendar landed at
    5:00 AM local time -- a 5-hour scheduling error on the one capability
    this whole product's premise depends on ("show up to the meeting").
    Falls back to UTC only if the API call itself fails, which shouldn't
    happen for a connected calendar.
    """
    try:
        return service.calendars().get(calendarId='primary').execute().get('timeZone', 'UTC')
    except HttpError:
        return 'UTC'


def set_user_credentials(user_id: str, credentials: Credentials):
    """Set Calendar credentials for a user.

    Args:
        user_id: User identifier
        credentials: Google OAuth2 credentials
    """
    google_auth_manager.store_credentials('calendar', user_id, credentials)


def _format_event(event: Dict) -> Dict:
    """Format a calendar event for display.

    Args:
        event: Raw event from Calendar API

    Returns:
        Formatted event dictionary
    """
    start = event.get('start', {})
    end = event.get('end', {})

    start_time = start.get('dateTime', start.get('date', ''))
    end_time = end.get('dateTime', end.get('date', ''))

    return {
        'id': event.get('id', ''),
        'summary': event.get('summary', 'No title'),
        'description': event.get('description', ''),
        'start': start_time,
        'end': end_time,
        'location': event.get('location', ''),
        'status': event.get('status', ''),
        'attendees': [
            {
                'email': a.get('email', ''),
                'response': a.get('responseStatus', ''),
                'organizer': a.get('organizer', False)
            }
            for a in event.get('attendees', [])
        ],
        'html_link': event.get('htmlLink', ''),
        'hangout_link': event.get('hangoutLink', ''),
    }


@tool
def calendar_get_events(
    days_ahead: int = 7,
    max_results: int = 20,
    user_id: str = 'default'
) -> str:
    """Get upcoming calendar events.

    Args:
        days_ahead: Number of days to look ahead (default: 7)
        max_results: Maximum number of events to return (default: 20, max: 50)
        user_id: User identifier for credential management

    Returns:
        JSON string with upcoming events

    Examples:
        - Get events for next week: days_ahead=7
        - Get events for tomorrow: days_ahead=1
        - Get events for next month: days_ahead=30
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    max_results = min(max_results, 50)
    now = datetime.now(timezone.utc)
    time_min = now.isoformat()
    time_max = (now + timedelta(days=days_ahead)).isoformat()

    try:
        events_result = service.events().list(
            calendarId='primary', timeMin=time_min, timeMax=time_max,
            maxResults=max_results, singleEvents=True, orderBy='startTime'
        ).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    events = events_result.get('items', [])
    # Surfaced so the agent can answer "what timezone is my calendar in"
    # with the real IANA zone instead of guessing one from a bare "-05:00"
    # offset (confirmed live: it guessed "Central Time" for a calendar
    # actually set to America/Guayaquil -- same offset, wrong zone).
    calendar_timezone = _get_calendar_timezone(service)
    if not events:
        return json.dumps({
            'days_ahead': days_ahead,
            'calendar_timezone': calendar_timezone,
            'total_events': 0,
            'events': [],
            'message': f'No upcoming events found in the next {days_ahead} days.',
        }, indent=2)

    formatted_events = [_format_event(event) for event in events]
    return json.dumps({
        'days_ahead': days_ahead,
        'calendar_timezone': calendar_timezone,
        'total_events': len(formatted_events),
        'events': formatted_events
    }, indent=2)


@tool
def calendar_get_event(event_id: str, user_id: str = 'default') -> str:
    """Get detailed information about a specific calendar event.

    Args:
        event_id: Calendar event ID
        user_id: User identifier for credential management

    Returns:
        JSON string with event details
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    try:
        event = service.events().get(calendarId='primary', eventId=event_id).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    return json.dumps(_format_event(event), indent=2)


@tool
def calendar_create_event(
    title: str,
    start_time: str,
    end_time: str,
    description: str = '',
    location: str = '',
    attendees: str = '',
    user_id: str = 'default'
) -> str:
    """Create a new calendar event.

    Args:
        title: Event title/summary
        start_time: Start time, no UTC offset, in the calendar owner's OWN
            timezone (e.g., '2024-01-15T10:00:00' means 10am in whatever
            timezone their Google Calendar is actually set to -- NOT UTC).
            If you have a specific IANA zone in mind instead, append an
            offset (e.g. '2024-01-15T10:00:00-05:00') and it's honored as-is.
        end_time: End time, same rules as start_time
        description: Event description (optional)
        location: Event location (optional)
        attendees: Comma-separated email addresses of attendees (optional)
        user_id: User identifier for credential management

    Returns:
        JSON string with created event information

    Examples:
        - Create meeting: title='Team Standup', start_time='2024-01-15T09:00:00',
          end_time='2024-01-15T09:30:00'
        - Create with attendees: attendees='john@example.com,jane@example.com'
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    # A naive "YYYY-MM-DDTHH:MM:SS" (what a user means by "10am") must be
    # tagged with the calendar's REAL timezone, not hardcoded UTC -- doing
    # that silently shifted every created event by the owner's UTC offset
    # (confirmed live: a Guayaquil, UTC-5 calendar put a requested 10am
    # meeting at 5am). An explicit offset already in the string (e.g.
    # '...-05:00') is left untouched; Calendar honors it regardless of the
    # `timeZone` field.
    calendar_timezone = _get_calendar_timezone(service)
    event_body = {
        'summary': title,
        'description': description,
        'location': location,
        'start': {'dateTime': start_time, 'timeZone': calendar_timezone},
        'end': {'dateTime': end_time, 'timeZone': calendar_timezone},
    }

    if attendees:
        attendee_list = [
            {'email': email.strip()}
            for email in attendees.split(',')
            if email.strip()
        ]
        if attendee_list:
            event_body['attendees'] = attendee_list

    try:
        event = service.events().insert(
            calendarId='primary', body=event_body, sendUpdates='all'
        ).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    return json.dumps({
        'status': 'success',
        'event_id': event.get('id'),
        'html_link': event.get('htmlLink'),
        'message': f"Event '{title}' created successfully."
    }, indent=2)


@tool
def calendar_update_event(
    event_id: str,
    title: str = '',
    start_time: str = '',
    end_time: str = '',
    description: str = '',
    location: str = '',
    user_id: str = 'default'
) -> str:
    """Update an existing calendar event.

    Args:
        event_id: Calendar event ID to update
        title: New event title (optional, keeps existing if empty)
        start_time: New start time, no UTC offset, in the calendar owner's
            OWN timezone (e.g. '10:00:00' means 10am their local time, NOT
            UTC) -- optional
        end_time: New end time, same rules as start_time -- optional
        description: New description (optional)
        location: New location (optional)
        user_id: User identifier for credential management

    Returns:
        JSON string with updated event information
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    try:
        event = service.events().get(calendarId='primary', eventId=event_id).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    if title:
        event['summary'] = title
    if description:
        event['description'] = description
    if location:
        event['location'] = location
    if start_time or end_time:
        # Same hardcoded-UTC bug as calendar_create_event -- see
        # `_get_calendar_timezone` for why this must be the real calendar
        # timezone, not a literal 'UTC'.
        calendar_timezone = _get_calendar_timezone(service)
        if start_time:
            event['start'] = {'dateTime': start_time, 'timeZone': calendar_timezone}
        if end_time:
            event['end'] = {'dateTime': end_time, 'timeZone': calendar_timezone}

    try:
        updated_event = service.events().update(
            calendarId='primary', eventId=event_id, body=event, sendUpdates='all'
        ).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    return json.dumps({
        'status': 'success',
        'event_id': updated_event.get('id'),
        'message': 'Event updated successfully.'
    }, indent=2)


@tool
def calendar_delete_event(event_id: str, user_id: str = 'default') -> str:
    """Delete a calendar event.

    Args:
        event_id: Calendar event ID to delete
        user_id: User identifier for credential management

    Returns:
        JSON string with deletion confirmation
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    try:
        service.events().delete(
            calendarId='primary', eventId=event_id, sendUpdates='all'
        ).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    return json.dumps({
        'status': 'success',
        'message': f'Event {event_id} deleted successfully.'
    }, indent=2)


@tool
def calendar_find_free_slots(
    duration_minutes: int = 30,
    days_ahead: int = 7,
    working_hours_start: int = 9,
    working_hours_end: int = 17,
    user_id: str = 'default'
) -> str:
    """Find available time slots in the calendar, in the calendar owner's
    own local timezone (working_hours_start/end are LOCAL hours, e.g. 9
    means 9am where the owner actually is, not 9am UTC).

    Args:
        duration_minutes: Required duration in minutes (default: 30)
        days_ahead: Number of days to search (default: 7)
        working_hours_start: Start of working hours, local time (default: 9 = 9 AM)
        working_hours_end: End of working hours, local time (default: 17 = 5 PM)
        user_id: User identifier for credential management

    Returns:
        JSON string with available time slots

    Examples:
        - Find 30-min slots: duration_minutes=30
        - Find 1-hour slots: duration_minutes=60
        - Search 2 weeks: days_ahead=14
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    # Two bugs fixed here, found via live testing against a real
    # (non-UTC) calendar:
    # 1. This unconditionally raised "can't compare offset-naive and
    #    offset-aware datetimes" on its very first real slot check --
    #    `now` was timezone-aware (UTC) but `slot_start` was naive. This
    #    tool has never successfully returned a result.
    # 2. Even past that, slots were generated as naive datetimes built
    #    from literal hour numbers with no timezone concept at all, while
    #    busy times had their real UTC offset silently stripped via
    #    `.replace(tzinfo=None)` instead of converted -- for anyone not
    #    actually in UTC, "9 AM" meant 9 AM UTC, not 9 AM where they are,
    #    and busy-time comparisons were comparing wall-clock numbers
    #    across two different, unstated timezones.
    # Fixed by doing everything -- "now", slot generation, and the busy-
    # time comparison -- in the calendar's own real timezone.
    calendar_timezone = _get_calendar_timezone(service)
    tz = ZoneInfo(calendar_timezone)
    now = datetime.now(tz)
    time_min = now.astimezone(timezone.utc).isoformat()
    time_max = (now + timedelta(days=days_ahead)).astimezone(timezone.utc).isoformat()

    try:
        events_result = service.events().list(
            calendarId='primary', timeMin=time_min, timeMax=time_max,
            singleEvents=True, orderBy='startTime'
        ).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    events = events_result.get('items', [])

    busy_times = []
    for event in events:
        start = event.get('start', {})
        end = event.get('end', {})
        start_dt = start.get('dateTime', start.get('date', ''))
        end_dt = end.get('dateTime', end.get('date', ''))

        if start_dt and end_dt and 'T' in start_dt:
            start_parsed = datetime.fromisoformat(start_dt.replace('Z', '+00:00'))
            end_parsed = datetime.fromisoformat(end_dt.replace('Z', '+00:00'))
            busy_times.append((start_parsed, end_parsed))

    free_slots = []
    current_day = now.date()

    for day_offset in range(days_ahead):
        check_date = current_day + timedelta(days=day_offset)

        if check_date.weekday() >= 5:
            continue

        for hour in range(working_hours_start, working_hours_end):
            slot_start = datetime(
                check_date.year, check_date.month, check_date.day, hour, 0, tzinfo=tz
            )
            slot_end = slot_start + timedelta(minutes=duration_minutes)

            if slot_start < now:
                continue

            is_free = True
            for busy_start, busy_end in busy_times:
                if slot_start < busy_end and slot_end > busy_start:
                    is_free = False
                    break

            if is_free:
                free_slots.append({
                    'start': slot_start.isoformat(),
                    'end': slot_end.isoformat(),
                    'date': check_date.strftime('%A, %B %d, %Y'),
                    'time': slot_start.strftime('%I:%M %p'),
                })

    free_slots = free_slots[:20]

    return json.dumps({
        'duration_minutes': duration_minutes,
        'days_searched': days_ahead,
        'calendar_timezone': calendar_timezone,
        'total_slots_found': len(free_slots),
        'free_slots': free_slots
    }, indent=2)


@tool
def calendar_check_availability(
    date: str,
    user_id: str = 'default'
) -> str:
    """Check availability for a specific date.

    Args:
        date: Date to check (format: YYYY-MM-DD)
        user_id: User identifier for credential management

    Returns:
        JSON string with availability information for the day

    Examples:
        - Check today: date='2024-01-15'
        - Check specific date: date='2024-02-01'
    """
    service = get_calendar_service(user_id)
    if not service:
        return 'Error: Calendar not connected. Please connect your Google Calendar first.'

    try:
        check_date = datetime.strptime(date, '%Y-%m-%d')
    except ValueError:
        return 'Invalid date format. Please use YYYY-MM-DD format.'

    # Same bug as calendar_find_free_slots: forcing the given date's
    # midnight-to-midnight boundary to be UTC (instead of the calendar
    # owner's real timezone) shifts the whole day window by the owner's
    # UTC offset -- for a UTC-5 calendar, this would miss the evening
    # hours of the real local day and pull in the tail end of the
    # previous local day instead.
    calendar_timezone = _get_calendar_timezone(service)
    tz = ZoneInfo(calendar_timezone)
    check_date = check_date.replace(tzinfo=tz)
    time_min = check_date.isoformat()
    time_max = (check_date + timedelta(days=1)).isoformat()

    try:
        events_result = service.events().list(
            calendarId='primary', timeMin=time_min, timeMax=time_max,
            singleEvents=True, orderBy='startTime'
        ).execute()
    except HttpError as error:
        return f'Calendar API error: {error}'

    events = events_result.get('items', [])
    formatted_events = [_format_event(event) for event in events]

    total_busy_minutes = 0
    for event in events:
        start_dt = event.get('start', {}).get('dateTime')
        end_dt = event.get('end', {}).get('dateTime')

        if start_dt and end_dt:
            start_parsed = datetime.fromisoformat(start_dt.replace('Z', '+00:00'))
            end_parsed = datetime.fromisoformat(end_dt.replace('Z', '+00:00'))
            duration = (end_parsed - start_parsed).total_seconds() / 60
            total_busy_minutes += duration

    busy_hours = total_busy_minutes / 60

    return json.dumps({
        'date': date,
        'day_of_week': check_date.strftime('%A'),
        'calendar_timezone': calendar_timezone,
        'total_events': len(formatted_events),
        'busy_hours': round(busy_hours, 1),
        'events': formatted_events
    }, indent=2)


CALENDAR_TOOLS = [
    calendar_get_events,
    calendar_get_event,
    calendar_create_event,
    calendar_update_event,
    calendar_delete_event,
    calendar_find_free_slots,
    calendar_check_availability,
]
