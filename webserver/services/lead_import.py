"""Backlog CSV import.

Per docs/02-product-architecture.md: "the simplest common denominator is a
CSV importer that maps whatever columns exist onto the minimal schema"
(name, company, email) rather than building per-CRM integrations for v1.
Everything else in the row is kept in `raw_data` rather than discarded.
"""

from __future__ import annotations

import csv
import io
import re
from uuid import UUID
from zoneinfo import ZoneInfo
from zoneinfo import ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from database.repositories import leads as leads_repo
from models import LeadImportResult
from models import LeadImportSkip
from models import LeadResponse
from services.lead_timezone import infer_timezone_from_phone


_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

# Header variants we recognize, most-specific first within each group.
_HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    'name': ('name', 'full name', 'contact name', 'first name'),
    'last_name': ('last name', 'surname'),
    'company': ('company', 'company name', 'account', 'account name', 'organization', 'organisation'),
    'email': ('email', 'e-mail', 'email address', 'e-mail address', 'work email'),
    'phone': ('phone', 'phone number', 'mobile', 'telephone'),
    'timezone': ('timezone', 'time zone', 'tz'),
}


def _resolve_timezone(explicit: str, phone: str | None) -> str | None:
    """An explicit CSV column wins if it's a real IANA name; otherwise
    fall back to inferring one from the phone's country code (see
    services.lead_timezone -- deliberately returns None rather than
    guessing wrong when the phone can't be resolved to exactly one
    zone)."""
    explicit = explicit.strip()
    if explicit:
        try:
            ZoneInfo(explicit)
            return explicit
        except (ZoneInfoNotFoundError, ValueError):
            pass  # Garbage value -- fall through to phone inference.
    return infer_timezone_from_phone(phone)


def _normalize_header(header: str) -> str:
    """Lowercase and treat `-`/`_`/runs of spaces alike, so `E-mail Address`,
    `e_mail address` and `email address` compare equal. Also drops a UTF-8
    BOM, which Excel's "CSV UTF-8" export leaves glued to the first header."""
    header = header.replace('\ufeff', '').strip().lower()
    return re.sub(r'[\s_\-]+', ' ', header)


def _map_headers(fieldnames: list[str]) -> dict[str, str]:
    """Return {canonical_field: actual_csv_column_name} for whatever matches."""
    normalized = {_normalize_header(f): f for f in fieldnames}
    mapping: dict[str, str] = {}
    for canonical, synonyms in _HEADER_SYNONYMS.items():
        for synonym in synonyms:
            synonym = _normalize_header(synonym)
            if synonym in normalized:
                mapping[canonical] = normalized[synonym]
                break
    return mapping


def _sniff_delimiter(csv_text: str) -> str:
    """Excel in many locales exports `;`-separated "CSV"; tabs are common too.
    Pick whichever of `,` `;` tab appears most in the header line (default `,`)."""
    header_line = csv_text.lstrip('\ufeff').split('\n', 1)[0]
    counts = {d: header_line.count(d) for d in (',', ';', '\t')}
    best = max(counts, key=counts.get)
    return best if counts[best] else ','


def _skip_reason(email: str, row: dict, *, has_email_column: bool) -> str:
    """Say *why* a row has no usable email, so the rep can fix the file
    instead of guessing (e.g. a wrong delimiter or a LinkedIn-only export)."""
    if not has_email_column:
        return 'no email column found in this file (expected a header like "Email")'
    if not email:
        if any('linkedin.com' in (v or '').lower() for v in row.values() if isinstance(v, str)):
            return 'only a LinkedIn URL, no email (outreach is email-only for now)'
        return 'email is empty'
    return 'invalid email format'


def _first_email(cell: str) -> str:
    """A cell holding several addresses (`a@x.com; b@x.com`) -> the first one."""
    parts = re.split(r'[;,\s]+', cell.strip())
    return parts[0] if parts else ''


async def import_csv(
    db: AsyncSession,
    *,
    user_id: UUID,
    csv_text: str,
) -> LeadImportResult:
    """Parse `csv_text`, map columns onto the lead schema, and insert leads.

    Every input row ends up in exactly one bucket (MECE): imported,
    duplicate (already in this file or already in the backlog), or
    skipped (missing/invalid email — the one truly required field for an
    email-channel outreach agent).
    """
    csv_text = csv_text.lstrip('\ufeff')
    reader = csv.DictReader(io.StringIO(csv_text), delimiter=_sniff_delimiter(csv_text))
    if not reader.fieldnames:
        return LeadImportResult(total_rows=0)

    mapping = _map_headers(list(reader.fieldnames))
    mapped_columns = set(mapping.values())

    to_insert: list[dict] = []
    skipped: list[LeadImportSkip] = []
    duplicates = 0
    seen_emails: set[str] = set()
    total_rows = 0

    for row_number, row in enumerate(reader, start=2):  # row 1 is the header
        total_rows += 1

        email = _first_email(row.get(mapping.get('email', ''), '') or '').lower()
        if not email or not _EMAIL_RE.match(email):
            skipped.append(
                LeadImportSkip(
                    row_number=row_number,
                    reason=_skip_reason(email, row, has_email_column='email' in mapping),
                    raw_row=row,
                )
            )
            continue
        if email in seen_emails:
            duplicates += 1
            continue
        seen_emails.add(email)

        name = (row.get(mapping.get('name', ''), '') or '').strip()
        last_name = (row.get(mapping.get('last_name', ''), '') or '').strip()
        if last_name:
            name = f'{name} {last_name}'.strip()
        if not name:
            name = email.split('@', 1)[0]

        company_name = (row.get(mapping.get('company', ''), '') or '').strip() or None
        phone = (row.get(mapping.get('phone', ''), '') or '').strip() or None
        timezone = _resolve_timezone(row.get(mapping.get('timezone', ''), '') or '', phone)
        raw_data = {k: v for k, v in row.items() if k not in mapped_columns and v}

        to_insert.append(
            dict(
                user_id=user_id,
                name=name,
                email=email,
                company_name=company_name,
                phone=phone,
                timezone=timezone,
                source='csv',
                raw_data=raw_data,
            )
        )

    # Rows already in the backlog from a previous import come back missing.
    created = await leads_repo.create_many(db, to_insert) if to_insert else []
    duplicates += len(to_insert) - len(created)
    imported = [LeadResponse.model_validate(lead) for lead in created]

    return LeadImportResult(
        imported=imported,
        duplicates=duplicates,
        skipped=skipped,
        total_rows=total_rows,
    )
