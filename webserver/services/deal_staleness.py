"""Proactive "this project has gone quiet" notifications.

Every external write Clonett makes on the user's behalf (an email to a
lead, a CRM update, a message posted to a shared Slack channel) goes
through the human-approval gate in services.crm_proposals -- that's the
whole point of the approval queue. A direct Slack DM from Clonett to the
very user who connected it is a different kind of thing: it's Clonett
informing its own user, not acting on their behalf towards anyone else,
so there's nothing to approve -- the user can simply ignore it. This is
the one proactive channel in the app that deliberately bypasses
crm_proposals for exactly that reason.

Mirrors main.py's existing reply-sync background job in shape: a
periodic APScheduler job, one DB session, never raises (a failure
checking or notifying one user must not stop the others).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Deal
from database.repositories import deal_team as deal_team_repo
from database.repositories import deals as deals_repo
from integrations.slack.auth import slack_auth_manager
from integrations.slack.service import get_slack_service


log = logging.getLogger(__name__)

# How long a deal can go without real contact (chat activity or a memory
# refresh -- see deals_repo.get_last_contacted_map) before it's flagged.
STALE_THRESHOLD_DAYS = 7


def _format_days(days: float) -> str:
    whole = max(1, int(days))
    return f"{whole} day{'s' if whole != 1 else ''}"


async def check_and_notify_stale_deals(db: AsyncSession) -> int:
    """Scan every deal across every user; DM the connected user via Slack
    about any that just crossed STALE_THRESHOLD_DAYS since last real
    contact. Returns how many deals triggered a notification this run.

    "Just crossed" matters: a deal already notified for this exact quiet
    period (stale_notified_at >= its last-contacted time) is skipped, so
    the same silence doesn't get re-announced every scan cycle. A fresh
    interaction afterwards naturally re-arms the check for the next time
    it goes quiet -- no explicit reset needed anywhere.
    """
    all_deals = await deals_repo.list_all(db)
    if not all_deals:
        return 0

    # Alerts go to the deal's CURRENT owner (it changes on handoff), falling back
    # to the creator for any deal without an owner row.
    owners = await deal_team_repo.owner_map(db, [d.id for d in all_deals])
    by_user: dict[UUID, list[Deal]] = defaultdict(list)
    for deal in all_deals:
        by_user[owners.get(deal.id, deal.user_id)].append(deal)

    now = datetime.now(timezone.utc)
    threshold = timedelta(days=STALE_THRESHOLD_DAYS)
    notified_count = 0

    for user_id, deals in by_user.items():
        last_contacted = await deals_repo.get_last_contacted_map(db, deals=deals)
        newly_stale: list[tuple[Deal, datetime]] = []
        for deal in deals:
            contacted_at = last_contacted[deal.id]
            if now - contacted_at < threshold:
                continue
            if deal.stale_notified_at is not None and deal.stale_notified_at >= contacted_at:
                continue
            newly_stale.append((deal, contacted_at))

        if not newly_stale:
            continue

        try:
            sent = await _notify_user(user_id=user_id, stale_deals=newly_stale, now=now)
        except Exception:
            log.exception('deal_staleness: failed to notify user %s', user_id)
            continue

        if sent:
            for deal, _contacted_at in newly_stale:
                await deals_repo.mark_stale_notified(db, deal=deal, notified_at=now)
            notified_count += len(newly_stale)

    return notified_count


async def _notify_user(
    *, user_id: UUID, stale_deals: list[tuple[Deal, datetime]], now: datetime,
) -> bool:
    """DM the user via Slack about every newly-stale deal in one message.

    Returns False (not an error -- nothing to deliver through) if Slack
    isn't connected for this user, so the caller doesn't mark deals as
    notified when nothing was actually sent.
    """
    user_id_str = str(user_id)
    if not slack_auth_manager.is_authenticated(user_id_str):
        return False
    creds = slack_auth_manager.get_credentials(user_id_str)
    slack_user_id = (creds.authed_user or {}).get('id') if creds else None
    if not slack_user_id:
        log.warning(
            'deal_staleness: user %s has Slack connected but no authed_user '
            'id on file; cannot resolve who to DM', user_id,
        )
        return False

    lines = ["Projects that have gone quiet:"]
    for deal, contacted_at in stale_deals:
        days = (now - contacted_at).total_seconds() / 86400
        # Not bolding deal.name deliberately -- it's free-text the user
        # typed (DealCreate.name), and Slack's mrkdwn treats `*` as a bold
        # delimiter; a name containing one would mangle the message.
        lines.append(f'- {deal.name} -- {_format_days(days)} since last contact')
    text = '\n'.join(lines)

    service = get_slack_service(user_id_str)
    await service.send_message(channel=slack_user_id, text=text)
    return True
