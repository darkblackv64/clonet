"""Best-effort recipient timezone inference.

No part of the pipeline previously knew the recipient's timezone at
all -- the only timezone-aware code (integrations/calendar/tools.py)
only ever reasoned about the SENDER's own calendar. A phone number's
country code is the one signal we usually have before ever talking to
a lead, and libphonenumber's own timezone mapping
(`phonenumbers.timezone`) is the standard tool for reading it.

Deliberately conservative: a number that could belong to more than one
timezone (common for many US/Canada area codes, for example) returns
None rather than guessing -- a wrong timezone silently baked into a
meeting proposal is worse than admitting it's unknown. Callers that get
None should ask the lead for their timezone/availability instead of
assuming one.
"""

from __future__ import annotations

from typing import Optional

import phonenumbers
from phonenumbers import timezone as phonenumbers_timezone


def infer_timezone_from_phone(phone: Optional[str]) -> Optional[str]:
    """Return a single IANA timezone name, or None if unknown/ambiguous.

    Only numbers in full international format (a leading '+' and
    country code) can be resolved -- a bare local number has no country
    code to infer from, and `phonenumbers` requires an explicit default
    region we don't have for an arbitrary CSV row.
    """
    if not phone or not phone.strip():
        return None
    try:
        parsed = phonenumbers.parse(phone, None)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    zones = phonenumbers_timezone.time_zones_for_number(parsed)
    if len(zones) != 1:
        return None
    return zones[0]
