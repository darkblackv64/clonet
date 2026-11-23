"""Read-only views of a person's Projects and of the whole team, for the assistant.

Used by the assistant's tools so "which of my projects need attention?" and
"which of my reps have quiet deals?" can be answered from real data. Same
rules as the screens: a person sees the Projects they work; an org ADMIN also
sees every Project in their org, read-only. Never returns raw mail, Slack
text or action payloads, only CRM facts, owners, activity and handoff notes.
"""

from __future__ import annotations

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Any
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import access
from database.models import Deal
from database.models import DealHandoff
from database.repositories import admin_overview
from database.repositories import deal_team
from database.repositories import deals as deals_repo
from services import team_context
from services.deal_staleness import STALE_THRESHOLD_DAYS

MAX_ROWS = 25
NOTE_CHARS = 280


class NotAdminError(Exception):
    """Only an admin of a team can ask team-wide questions."""


def _close_date(deal: dict[str, Any]) -> Optional[datetime]:
    raw = deal.get('close_date') or deal.get('closedate')
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw)[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def crm_snapshot(memory: Optional[dict[str, Any]], now: Optional[datetime] = None) -> dict[str, Any]:
    """What the CRM says about a Project, across ALL of its deals.

    Found with a real HubSpot portal: one company had a stale deal long past its close
    date next to a live $210k contract, and another had a deal already won listed first.
    Looking at a single deal gave the wrong headline both times. So this reports:
      * the headline deal: the LARGEST open one (else the first closed one),
      * how many deals are open and their combined amount,
      * how many open deals are past their close date, and the oldest by how many days,
      * the next upcoming close (date, days away, amount).
    Day counts are computed here so the assistant never has to do date arithmetic.
    """
    memory = memory or {}
    now = now or datetime.now(timezone.utc)
    for crm, key, stage_keys in (
        ('hubspot', 'deals', ('stage_label', 'stage')),
        ('salesforce', 'opportunities', ('stage_name', 'stage')),
    ):
        deals = [d for d in ((memory.get(crm) or {}).get(key) or []) if isinstance(d, dict)]
        if not deals:
            continue
        open_deals = [d for d in deals if not d.get('is_closed')]

        def amount(d: dict[str, Any]) -> float:
            v = d.get('amount')
            return float(v) if isinstance(v, (int, float)) else 0.0

        primary = max(open_deals, key=amount) if open_deals else deals[0]
        dated = [(d, _close_date(d)) for d in open_deals]
        overdue = [(d, c) for d, c in dated if c is not None and c < now.replace(hour=0, minute=0, second=0, microsecond=0)]
        upcoming = sorted(((c, d) for d, c in dated if c is not None and c not in {x[1] for x in overdue}), key=lambda t: t[0])
        nxt = upcoming[0] if upcoming else None
        primary_close = _close_date(primary)
        return {
            'crm': crm,
            'stage': next((primary.get(k) for k in stage_keys if primary.get(k)), None),
            'amount': primary.get('amount'),
            'closed': not open_deals,
            'close_date': primary.get('close_date') or primary.get('closedate'),
            'days_to_close': (primary_close - now).days if primary_close and open_deals else None,
            'open_deals': len(open_deals),
            'open_amount': sum(amount(d) for d in open_deals) or None,
            'overdue_open_deals': len(overdue),
            'oldest_overdue_days': max(((now - c).days for _, c in overdue), default=None),
            'next_close_date': nxt[0].strftime('%Y-%m-%d') if nxt else None,
            'days_to_next_close': (nxt[0] - now).days if nxt else None,
            'next_close_amount': nxt[1].get('amount') if nxt else None,
        }
    return {}


HANDOFF_FRESH_DAYS = 3
CLOSE_SOON_DAYS = 21


def _days_until(date_text: Optional[str], now: datetime) -> Optional[int]:
    """Whole days from now until an ISO date (negative if past); None if unparseable."""
    if not date_text:
        return None
    try:
        when = datetime.fromisoformat(str(date_text)[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (when - now).days


def attention(
    *, quiet: bool, days_quiet: int, role: Optional[str], snapshot: dict[str, Any],
    handoff: Optional[DealHandoff], user_id: UUID, from_name: Optional[str], now: datetime,
) -> tuple[int, list[str]]:
    """Why a Project needs this person's attention, as a score and plain reasons.
    Computed here so the assistant ranks projects instead of asking the user what
    "attention" means."""
    score, reasons = 0, []
    if quiet:
        score += 30 + min(days_quiet, 60)
        reasons.append(f'no activity for {days_quiet} days')
    if handoff and role == 'owner' and handoff.to_user_id == user_id:
        age = (now - handoff.created_at).days
        if age <= HANDOFF_FRESH_DAYS:
            score += 25
            who = f' from {from_name}' if from_name else ''
            reasons.append(f'handed to you{who} {"today" if age == 0 else f"{age}d ago"}')
    if snapshot and not snapshot.get('closed'):
        overdue = snapshot.get('overdue_open_deals') or 0
        if overdue:
            score += 20
            n = 'open deal is' if overdue == 1 else 'open deals are'
            reasons.append(f'{overdue} {n} past the close date (oldest by {snapshot.get("oldest_overdue_days")} days)')
        left = snapshot.get('days_to_next_close')
        if left is not None and left <= CLOSE_SOON_DAYS:
            score += 15
            amt = snapshot.get('next_close_amount')
            reasons.append(f'next deal closes in {left} days' + (f' (${int(amt):,})' if isinstance(amt, (int, float)) else ''))
        stage = (snapshot.get('stage') or '').lower()
        if 'proposal' in stage and days_quiet >= 3:
            score += 10
            reasons.append(f'proposal sent, no movement for {days_quiet} days')
        open_amount = snapshot.get('open_amount')
        if isinstance(open_amount, (int, float)) and open_amount >= 50000:
            score += 5
            reasons.append(f'large open pipeline (${int(open_amount):,})')
    return score, reasons


def strip_contact_details(crm: dict[str, Any]) -> dict[str, Any]:
    """CRM facts without contact emails or phone numbers: an admin asking "how is
    this deal going" needs names, titles and stages, not people's contact details."""
    cleaned: dict[str, Any] = {}
    for source, payload in crm.items():
        if not isinstance(payload, dict):
            cleaned[source] = payload
            continue
        cleaned[source] = {
            key: (
                [{k: v for k, v in item.items() if k not in ('email', 'phone', 'mobile', 'mobilephone')}
                 if isinstance(item, dict) else item for item in value]
                if isinstance(value, list) else value
            )
            for key, value in payload.items()
        }
    return cleaned


def _ago(moment: datetime, now: datetime) -> str:
    days = (now - moment).days
    if days >= 1:
        return f'{days}d ago'
    return 'today'


def _matches(text: str, *fields: Optional[str]) -> bool:
    needle = text.strip().lower()
    return not needle or any(needle in (f or '').lower() for f in fields)


async def my_projects(
    db: AsyncSession, *, user_id: UUID, query: str = '', quiet_only: bool = False
) -> dict[str, Any]:
    """The Projects this person works, quiet ones first, with owner, activity,
    CRM stage and the latest handoff note."""
    deals = await deals_repo.list_for_user(db, user_id=user_id, limit=500)
    last = await deals_repo.get_last_contacted_map(db, deals=deals)
    team = await deals_repo.get_team_info(db, deals=deals, user_id=user_id)
    owners = {d_id: o for d_id, (_, o, _) in team.items() if o}
    names = await team_context.names_for(db, set(owners.values()))
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=STALE_THRESHOLD_DAYS)
    handoffs = {}
    if deals:
        rows = (
            await db.execute(
                select(DealHandoff)
                .where(DealHandoff.deal_id.in_([d.id for d in deals]))
                .order_by(DealHandoff.created_at.desc())
            )
        ).scalars().all()
        for h in rows:
            handoffs.setdefault(h.deal_id, h)
    people = {h.from_user_id for h in handoffs.values()} | {h.to_user_id for h in handoffs.values()}
    names.update(await team_context.names_for(db, people - set(names)))

    items = []
    for d in deals:
        if not _matches(query, d.name, d.company_name):
            continue
        quiet = last[d.id] <= cutoff
        if quiet_only and not quiet:
            continue
        role, owner_id, count = team.get(d.id, (None, None, 1))
        h = handoffs.get(d.id)
        snap = crm_snapshot(d.memory, now)
        score, reasons = attention(
            quiet=quiet, days_quiet=(now - last[d.id]).days, role=role, snapshot=snap,
            handoff=h, user_id=user_id, from_name=names.get(h.from_user_id) if h else None, now=now,
        )
        items.append({
            'id': str(d.id), 'name': d.name, 'company': d.company_name, 'my_role': role,
            'owner': names.get(owner_id) if owner_id else None,
            'people_on_it': count,
            'last_activity': _ago(last[d.id], now), 'quiet': quiet,
            'days_quiet': (now - last[d.id]).days,
            'needs_attention': bool(reasons), 'attention_reasons': reasons, '_score': score,
            **snap,
            'latest_handoff': None if not h else {
                'from': names.get(h.from_user_id), 'to': names.get(h.to_user_id),
                'when': h.created_at.strftime('%Y-%m-%d'),
                'note': (h.note or '')[:NOTE_CHARS] or None,
            },
        })
    items.sort(key=lambda i: (-i['_score'], -i['days_quiet']))
    for i in items:
        i.pop('_score', None)
    return {
        'needing_attention': sum(1 for i in items if i['needs_attention']),
        'total_matching': len(items),
        'quiet_count': sum(1 for i in items if i['quiet']),
        'quiet_means': f'no activity for {STALE_THRESHOLD_DAYS}+ days',
        'projects': items[:MAX_ROWS],
        'showing': min(len(items), MAX_ROWS),
    }


async def _admin_org(db: AsyncSession, user_id: UUID) -> UUID:
    membership = await access.get_membership(db, user_id)
    if membership is None or membership.permission != 'admin':
        raise NotAdminError()
    return membership.org_id


async def team_projects(
    db: AsyncSession, *, user_id: UUID, owner_query: str = '', query: str = '',
    quiet_only: bool = False,
) -> dict[str, Any]:
    """Every Project in the admin's team, quiet ones first, with owner and function."""
    org_id = await _admin_org(db, user_id)
    total, rows = await admin_overview.list_projects(
        db, org_id=org_id, quiet_only=quiet_only, sort='quiet', limit=500
    )
    now = datetime.now(timezone.utc)
    memories = {
        d_id: mem for d_id, mem in (
            await db.execute(select(Deal.id, Deal.memory).where(Deal.id.in_([r['id'] for r in rows])))
        ).all()
    } if rows else {}
    items = []
    for r in rows:
        if not _matches(owner_query, r['owner_email']) or not _matches(query, r['name'], r['company_name']):
            continue
        days_quiet = (now - r['last_activity_at']).days
        snap = crm_snapshot(memories.get(r['id']), now)
        score, reasons = attention(
            quiet=r['is_quiet'], days_quiet=days_quiet, role=None, snapshot=snap,
            handoff=None, user_id=None, from_name=None, now=now,
        )
        items.append({
            'id': str(r['id']), 'name': r['name'], 'company': r['company_name'],
            'owner': (r['owner_email'] or 'unassigned').split('@')[0],
            'owner_function': r['owner_function'], 'people_on_it': r['member_count'],
            'last_activity': _ago(r['last_activity_at'], now), 'quiet': r['is_quiet'],
            'days_quiet': days_quiet,
            'needs_attention': bool(reasons), 'attention_reasons': reasons,
            'last_handoff': r['last_handoff_at'].strftime('%Y-%m-%d') if r['last_handoff_at'] else None,
            **snap, '_score': score,
        })
    items.sort(key=lambda i: (-i['_score'], -i['days_quiet']))
    for i in items:
        i.pop('_score', None)
    summary = await admin_overview.summary(db, org_id=org_id)
    return {
        'team_totals': {'projects': summary['projects'], 'quiet': summary['quiet']},
        'per_owner': [
            {'owner': (o['email'] or 'unassigned').split('@')[0], 'function': o['function'],
             'projects': o['projects'], 'quiet': o['quiet']}
            for o in summary['by_owner']
        ],
        'quiet_means': f'no activity for {STALE_THRESHOLD_DAYS}+ days',
        'total_matching': len(items),
        'needing_attention': sum(1 for i in items if i['needs_attention']),
        'projects': items[:MAX_ROWS],
        'showing': min(len(items), MAX_ROWS),
    }


async def team_project_detail(
    db: AsyncSession, *, user_id: UUID, name_query: str
) -> dict[str, Any]:
    """Read-only detail of one team Project found by name: team, handoff notes,
    CRM facts. Admins only."""
    org_id = await _admin_org(db, user_id)
    needle = name_query.strip().lower()
    if not needle:
        return {'error': 'Give a project or company name.'}
    result = await db.execute(select(Deal).where(Deal.org_id == org_id))
    matches = [d for d in result.scalars().all()
               if needle in d.name.lower() or needle in (d.company_name or '').lower()]
    if not matches:
        return {'error': f'No project in your team matches "{name_query}".'}
    if len(matches) > 1:
        return {'ambiguous': True, 'matches': [
            {'id': str(d.id), 'name': d.name, 'company': d.company_name} for d in matches[:10]]}
    deal = matches[0]
    members = await deal_team.list_members_unchecked(db, deal_id=deal.id)
    handoffs = await deal_team.list_handoffs_unchecked(db, deal_id=deal.id)
    person = await team_context.names_for(
        db, {m.user_id for m, _, _ in members}
        | {h.from_user_id for h in handoffs} | {h.to_user_id for h in handoffs})
    last = (await deals_repo.get_last_contacted_map(db, deals=[deal]))[deal.id]
    now = datetime.now(timezone.utc)
    memory = deal.memory or {}
    return {
        'id': str(deal.id), 'name': deal.name, 'company': deal.company_name,
        'last_activity': _ago(last, now), 'quiet': last <= now - timedelta(days=STALE_THRESHOLD_DAYS),
        'team': [{'person': person.get(m.user_id), 'role': m.role} for m, _, _ in members],
        'handoffs': [{'from': person.get(h.from_user_id), 'to': person.get(h.to_user_id),
                      'when': h.created_at.strftime('%Y-%m-%d'), 'note': (h.note or '')[:NOTE_CHARS] or None}
                     for h in handoffs],
        'crm_facts': strip_contact_details({k: v for k, v in memory.items() if k in ('hubspot', 'salesforce')}),
        'email_and_slack': 'Not shared. Only counts are stored; the people on the project hold the content.',
    }
