"""Last checks before an approved outreach email really goes out.

Human approval is the gate for *content*; this guards *sender reputation*
(docs/06-open-questions-and-risks.md, "Sending reputation risk"): a rep who
approves 200 drafts in one sitting, or a lead who opted out after the draft
was written, must not turn into a spam burst from the rep's own mailbox.
"""

from __future__ import annotations

import os
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import CrmAuditLog
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import lead_messages as lead_messages_repo
from database.repositories import leads as leads_repo


# Conservative default for a mailbox that is not warmed up. 0 disables the cap.
DEFAULT_DAILY_CAP = 30

# A lead in one of these states must never be emailed, even if a draft for
# them was approved earlier. 'awaiting_decision' is a paused lead whose reply
# looked like a "no": nothing goes out until the rep decides.
_BLOCKED_LEAD_STATUSES = {'do_not_contact', 'invalid_email', 'awaiting_decision'}


def daily_cap() -> int:
    try:
        return int(os.getenv('OUTREACH_DAILY_SEND_CAP', str(DEFAULT_DAILY_CAP)))
    except ValueError:
        return DEFAULT_DAILY_CAP


def is_outreach_send(row: CrmAuditLog) -> bool:
    return row.provider == 'gmail' and row.action == 'send_email' and row.lead_id is not None


async def check_outreach_send(db: AsyncSession, *, row: CrmAuditLog) -> Optional[str]:
    """Return a human-readable reason to block this send, or None to allow it."""
    if not is_outreach_send(row):
        return None

    lead = await leads_repo.get_for_user(db, lead_id=row.lead_id, user_id=row.user_id)
    if lead is not None and lead.status in _BLOCKED_LEAD_STATUSES:
        return f'Not sent: this lead is marked {lead.status.replace("_", " ")}.'

    draft = await lead_messages_repo.get_by_crm_audit_id(db, crm_audit_id=row.id)
    if draft is not None and draft.kind == 'followup':
        thread = await lead_messages_repo.list_for_lead(db, lead_id=row.lead_id, user_id=row.user_id)
        if any(m.direction == 'inbound' and m.created_at >= draft.created_at for m in thread):
            return 'Not sent: this lead replied after the follow-up was drafted. Read the reply first.'

    cap = daily_cap()
    if cap > 0:
        since = datetime.now(timezone.utc) - timedelta(hours=24)
        sent = await crm_audit_repo.count_executed_outreach_since(
            db, user_id=row.user_id, since=since
        )
        if sent >= cap:
            return (
                f'Not sent: daily outreach cap reached ({sent}/{cap} in the last 24h). '
                'Sending too much too fast from one mailbox hurts deliverability. '
                'Approve this draft again tomorrow.'
            )
    return None
