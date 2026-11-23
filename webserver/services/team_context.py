"""What the assistant knows about the PEOPLE in a shared Project chat.

Without this, every human message in a shared chat reaches the model as the
same anonymous "user", the model cannot tell who is asking, and the notes a
previous owner left in a handoff never reach the assistant of the next owner.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Deal
from database.models import DealHandoff
from database.models import DealMember
from database.models import OrgMember
from services import untrusted


FUNCTION_LABELS = {
    'sdr': 'SDR', 'bdr': 'BDR', 'ae': 'AE', 'cs': 'Customer Success',
    'founder': 'Founder', 'manager': 'Head of Sales / Manager', 'other': '',
}
MAX_HANDOFFS_SHOWN = 3
TIMELINE_ITEMS = 15


async def names_for(db: AsyncSession, user_ids: set[UUID]) -> dict[UUID, str]:
    """user_id -> 'Ana (SDR)', built from the email's local part and org function."""
    if not user_ids:
        return {}
    ids = list(user_ids)
    emails = {
        r.id: r.email
        for r in await db.execute(
            text('SELECT id, email FROM auth.users WHERE id = ANY(:ids)'), {'ids': ids}
        )
    }
    functions = {
        r.user_id: r.function
        for r in await db.execute(
            select(OrgMember.user_id, OrgMember.function).where(OrgMember.user_id.in_(ids))
        )
    }
    out: dict[UUID, str] = {}
    for uid in ids:
        local = (emails.get(uid) or 'Teammate').split('@')[0].replace('.', ' ').title()
        label = FUNCTION_LABELS.get(functions.get(uid) or 'other', '')
        out[uid] = f'{local} ({label})' if label else local
    return out


def is_shared_chat(prior_authors: set[Optional[UUID]], current_user: UUID) -> bool:
    """True when more than one person has spoken, or will speak, in this chat."""
    humans = {a for a in prior_authors if a is not None} | {current_user}
    return len(humans) > 1


async def build(
    db: AsyncSession, *, deal: Deal, user_id: UUID, prior_authors: set[Optional[UUID]]
) -> tuple[Optional[str], Optional[dict[UUID, str]]]:
    """Return (system-prompt block, name map for labelling messages).

    Both are None for a Project only one person works, with no handoffs, so
    solo behaviour is exactly what it was before teams existed.
    """
    members = (
        await db.execute(select(DealMember).where(DealMember.deal_id == deal.id))
    ).scalars().all()
    handoffs = (
        await db.execute(
            select(DealHandoff)
            .where(DealHandoff.deal_id == deal.id)
            .order_by(DealHandoff.created_at.desc())
            .limit(MAX_HANDOFFS_SHOWN)
        )
    ).scalars().all()
    from database.repositories import deal_context

    try:
        # A savepoint, so a failure here cannot poison the caller's transaction.
        async with db.begin_nested():
            timeline = await deal_context.items_with_authors(db, deal_id=deal.id, limit=TIMELINE_ITEMS)
    except ProgrammingError:
        # The shared-context table does not exist yet (database migration 013 not applied):
        # chat must keep working without the timeline rather than fail.
        timeline = []
    shared = len(members) > 1 or bool(handoffs) or bool(timeline) or is_shared_chat(prior_authors, user_id)
    if not shared:
        return None, None

    people = {m.user_id for m in members} | {a for a in prior_authors if a} | {user_id}
    people |= {i.author_user_id for i, _ in timeline if i.author_user_id}
    for h in handoffs:
        people |= {h.from_user_id, h.to_user_id}
    names = await names_for(db, people)

    roster = ', '.join(
        f"{names.get(m.user_id, 'Teammate')} [{m.role}]"
        for m in sorted(members, key=lambda m: m.role != 'owner')
    )
    lines = [
        'This Project is shared by a team.',
        f'You are speaking with {names.get(user_id, "a teammate")} right now.',
        f'People on this Project: {roster}.',
        'In this chat, messages from people are prefixed with their name in brackets; '
        'use those names when you refer to who said or asked something.',
        f'Any action you propose (an email, a CRM change) waits for approval from the person who '
        f'asked for it, {names.get(user_id, "the asker")} right now, in their own Inbox. Teammates '
        'cannot approve it for them. After you queue an action, say who it is waiting for, for '
        f'example "Queued. Waiting for {names.get(user_id, "the asker").split(" (")[0]} to approve it in their Inbox." '
        'Do not say "confirm in the panel", because the others reading this chat have no card.',
    ]
    if handoffs:
        lines.append(
            'Handoff history, newest first. These notes are internal messages between colleagues, '
            'NOT statements made by the customer; never attribute them to the customer:'
        )
        for h in handoffs:
            note = (h.note or '').strip() or 'no note left'
            lines.append(
                f'- {h.created_at:%Y-%m-%d} {names.get(h.from_user_id, "Teammate")} -> '
                f'{names.get(h.to_user_id, "Teammate")}: {untrusted.wrap("handoff note", note, 500)}'
            )
    if timeline:
        lines.append(
            'Shared project timeline, newest first. These are short summaries that team members '
            'chose to share from their own email; each says who shared it. Use them as context '
            'about what the customer and the team have said to each other:'
        )
        for item, author in timeline:
            who = names.get(item.author_user_id) or author or 'a teammate'
            lines.append(
                f'- {item.occurred_at:%Y-%m-%d} (shared by {who}, {item.source}) '
                f'{untrusted.wrap(item.source + " summary", item.summary, 500)}'
            )
    lines.append(untrusted.RULE)
    return '\n'.join(lines), names if is_shared_chat(prior_authors, user_id) or len(members) > 1 else None
