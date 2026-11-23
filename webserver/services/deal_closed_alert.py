"""Proactive "this project already looks closed in the CRM" notification.

Mirrors services.deal_staleness in shape and in its authorization
reasoning: a direct Slack DM from Clonett to the very user who connected it
is Clonett informing its own user, not acting on their behalf towards
anyone else, so it deliberately bypasses the crm_proposals approval gate
-- see deal_staleness's module docstring for the fuller argument.

What this catches that deal_staleness doesn't: a Project the rep still
treats as open in Clonett can already be Closed Won/Lost in the real CRM
-- closed by someone else, through a channel Clonett never saw, or just
not noticed. Deal Memory (services.deal_memory) only reflects the CRM as
of its last refresh (first chat message or a manual click), so a deal
nobody has opened in Clonett for weeks is exactly the one most likely to
have a stale, wrong "still open" picture. This re-fetches HubSpot/
Salesforce live on a timer instead of trusting cached memory.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Deal
from database.repositories import deal_team as deal_team_repo
from database.repositories import deals as deals_repo
from integrations.slack.auth import slack_auth_manager
from integrations.slack.service import get_slack_service
from services import deal_memory


log = logging.getLogger(__name__)

# Only these two sources carry a reliable closed/won signal today -- see
# services.deal_memory._fetch_hubspot/_fetch_salesforce for where
# is_closed/is_won get resolved.
_CLOSED_AWARE_SOURCES = ('hubspot', 'salesforce')


@dataclass(frozen=True)
class ClosedRecord:
    """One already-closed CRM record found for a deal."""

    source: str
    external_id: str
    name: str
    stage_label: str | None
    is_won: bool | None


async def _fetch_closed_records(user_id: str, deal: Deal) -> list[ClosedRecord]:
    """Live-query every closed-aware source this deal is configured for,
    returning the subset of its deals/opportunities already closed.

    Errors (not connected, rate limited, timeout) are skipped silently --
    deal_memory._safe_fetch already isolates and logs them; a connection
    problem with one source must never block checking another deal, let
    alone another user.
    """
    if not deal.company_name:
        return []
    sources = [s for s in (deal.data_sources or []) if s in _CLOSED_AWARE_SOURCES]
    records: list[ClosedRecord] = []
    open_count = 0  # deals/opportunities still open, across every source
    for source in sources:
        result = await deal_memory._safe_fetch(source, user_id, deal.company_name)
        data = result.data
        if 'error' in data:
            continue
        if source == 'hubspot':
            for d in data.get('deals', []):
                if d.get('is_closed') is not True:
                    open_count += 1
                if d.get('is_closed') is True:
                    records.append(ClosedRecord(
                        source='hubspot', external_id=str(d['id']), name=d.get('name', 'Untitled deal'),
                        stage_label=d.get('stage_label'), is_won=d.get('is_won'),
                    ))
        elif source == 'salesforce':
            for o in data.get('opportunities', []):
                if o.get('is_closed') is not True:
                    open_count += 1
                if o.get('is_closed') is True:
                    records.append(ClosedRecord(
                        source='salesforce', external_id=str(o['id']), name=o.get('name', 'Untitled opportunity'),
                        stage_label=o.get('stage_name'), is_won=o.get('is_won'),
                    ))
    # A company usually has history: old deals already won or lost next to a live one. Only
    # when NOTHING is open any more is "this project already closed in the CRM" true, so only
    # then is there anything to announce (found with a real HubSpot portal, where nearly every
    # project with history would otherwise have triggered an alert).
    if open_count > 0:
        return []
    return records


async def check_and_notify_closed_deals(db: AsyncSession) -> int:
    """Scan every deal across every user; DM the connected user via Slack
    about any CRM record under it that's closed and hasn't been announced
    yet. Returns how many records triggered a notification this run.
    """
    all_deals = await deals_repo.list_all(db)
    relevant_deals = [
        d for d in all_deals
        if d.company_name and any(s in _CLOSED_AWARE_SOURCES for s in (d.data_sources or []))
    ]
    if not relevant_deals:
        return 0

    # Alerts go to the deal's CURRENT owner (it changes on handoff), falling back
    # to the creator for any deal without an owner row.
    owners = await deal_team_repo.owner_map(db, [d.id for d in all_deals])
    by_user: dict[UUID, list[Deal]] = defaultdict(list)
    for deal in relevant_deals:
        by_user[owners.get(deal.id, deal.user_id)].append(deal)

    notified_count = 0
    for user_id, deals in by_user.items():
        newly_closed: list[tuple[Deal, list[ClosedRecord]]] = []
        for deal in deals:
            try:
                records = await _fetch_closed_records(str(user_id), deal)
            except Exception:
                log.exception('deal_closed_alert: fetch failed for deal %s', deal.id)
                continue
            already_notified = set(deal.closed_notified_ids or [])
            fresh = [r for r in records if r.external_id not in already_notified]
            if fresh:
                newly_closed.append((deal, fresh))

        if not newly_closed:
            continue

        try:
            sent = await _notify_user(user_id=user_id, closed_deals=newly_closed)
        except Exception:
            log.exception('deal_closed_alert: failed to notify user %s', user_id)
            continue

        if sent:
            for deal, records in newly_closed:
                await deals_repo.mark_closed_notified(
                    db, deal=deal, record_ids=[r.external_id for r in records],
                )
            notified_count += sum(len(records) for _, records in newly_closed)

    return notified_count


def _format_record(record: ClosedRecord) -> str:
    outcome = 'Won' if record.is_won else 'Lost' if record.is_won is False else 'Closed'
    stage = f' ({record.stage_label})' if record.stage_label else ''
    return f'{record.name}{stage} -- {outcome} in {record.source.capitalize()}'


async def _notify_user(
    *, user_id: UUID, closed_deals: list[tuple[Deal, list[ClosedRecord]]],
) -> bool:
    """DM the user via Slack about every newly-closed record in one message.

    Returns False (not an error) if Slack isn't connected for this user,
    so the caller doesn't mark records as notified when nothing was
    actually delivered.
    """
    user_id_str = str(user_id)
    if not slack_auth_manager.is_authenticated(user_id_str):
        return False
    creds = slack_auth_manager.get_credentials(user_id_str)
    slack_user_id = (creds.authed_user or {}).get('id') if creds else None
    if not slack_user_id:
        log.warning(
            'deal_closed_alert: user %s has Slack connected but no authed_user '
            'id on file; cannot resolve who to DM', user_id,
        )
        return False

    lines = ["Heads up -- these look already closed in the CRM:"]
    for deal, records in closed_deals:
        # Not bolding deal.name -- same reasoning as deal_staleness:
        # it's free-text the user typed and could contain a literal `*`.
        lines.append(f'{deal.name}:')
        for record in records:
            lines.append(f'  - {_format_record(record)}')
    text = '\n'.join(lines)

    service = get_slack_service(user_id_str)
    await service.send_message(channel=slack_user_id, text=text)
    return True
