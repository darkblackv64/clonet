"""CRM write proposals: orchestrates the propose/confirm/execute flow.

The agent always goes through `record_proposal()` when it wants to write
to an external system. The endpoint in `routers/crm_confirmations.py`
calls `execute_proposal()` once the user clicks "Confirm" in the UI.

Separation of concerns:
  * `database.repositories.crm_audit` owns persistence.
  * `services.crm_executors` owns the real API calls.
  * This module glues them together + renders human summaries.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import datetime
from typing import Any
from typing import Optional
from uuid import UUID

import asyncpg
from sqlalchemy.ext.asyncio import AsyncSession

from agents.context import AgentRequestContext
from agents.context import use_agent_context
from database.connection import get_session_factory
from database.models import CrmAuditLog
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import lead_messages as lead_messages_repo
from services import crm_executors
from services import draft_lint
from services import lead_pipeline
from services import send_guard


class ProposalNotFoundError(Exception):
    """The audit row does not exist or does not belong to the user."""


class ProposalStateError(Exception):
    """The audit row is not in a state that allows this transition."""


class ProposalInvalidError(Exception):
    """The proposal is still pending but its content can't be sent as written."""


class ProposalNotEditableError(Exception):
    """The proposal's (provider, action) has no editable fields, or an
    unsupported field was requested for it."""


# Which payload fields can be revised before a proposal is confirmed, per
# (provider, action). Deliberately narrow: e.g. an email's subject/body
# are fair game (fixing a typo, tightening the pitch), but its `to`
# address is not -- changing who a message goes to should be a new,
# deliberate proposal, not a quick edit on an existing one.
EDITABLE_PAYLOAD_FIELDS: dict[tuple[str, str], frozenset[str]] = {
    ('gmail', 'send_email'): frozenset({'subject', 'body'}),
    ('gmail', 'create_draft'): frozenset({'subject', 'body'}),
}


# ---------------------------------------------------------------------------
# Human-readable summaries
# ---------------------------------------------------------------------------
#
# These strings are what the UI shows in the confirmation card, so they
# should be concise and unambiguous. We intentionally keep them simple:
# "Create HubSpot contact: Juan Perez <juan@acme.com>".


def _fmt_hubspot(action: str, p: dict[str, Any]) -> str:
    if action == 'create_contact':
        name = ' '.join(filter(None, [p.get('first_name'), p.get('last_name')])).strip()
        return f'Create HubSpot contact: {name or "?"} <{p.get("email", "?")}>'
    if action == 'update_contact':
        changes = ', '.join(
            f'{k}={v}' for k, v in p.items() if k not in {'contact_id', 'user_id'} and v
        )
        return f'Update HubSpot contact {p.get("contact_id")}: {changes or "(no changes)"}'
    if action == 'create_deal':
        return (
            f'Create HubSpot deal: {p.get("name", "?")} '
            f'(amount: {p.get("amount", "n/a")}, stage: {p.get("stage", "n/a")})'
        )
    if action == 'update_deal':
        changes = ', '.join(
            f'{k}={v}' for k, v in p.items() if k not in {'deal_id', 'user_id'} and v
        )
        return f'Update HubSpot deal {p.get("deal_id")}: {changes or "(no changes)"}'
    return f'HubSpot {action}'


def _fmt_salesforce(action: str, p: dict[str, Any]) -> str:
    if action == 'create_lead':
        name = ' '.join(filter(None, [p.get('first_name'), p.get('last_name')])).strip()
        return (
            f'Create Salesforce lead: {name or "?"} '
            f'<{p.get("email", "?")}> at {p.get("company", "?")}'
        )
    if action == 'update_lead':
        return f'Update Salesforce lead {p.get("lead_id")}'
    if action == 'create_opportunity':
        return (
            f'Create Salesforce opportunity: {p.get("name", "?")} '
            f'(amount: {p.get("amount", "n/a")}, stage: {p.get("stage_name", "n/a")})'
        )
    if action == 'update_opportunity':
        return f'Update Salesforce opportunity {p.get("opportunity_id")}'
    if action == 'create_account':
        return f'Create Salesforce account: {p.get("name", "?")}'
    if action == 'update_account':
        return f'Update Salesforce account {p.get("account_id")}'
    if action == 'create_contact':
        name = ' '.join(filter(None, [p.get('first_name'), p.get('last_name')])).strip()
        return f'Create Salesforce contact: {name or "?"}'
    if action == 'update_contact':
        return f'Update Salesforce contact {p.get("contact_id")}'
    return f'Salesforce {action}'


def _fmt_notion(action: str, p: dict[str, Any]) -> str:
    if action == 'create_page':
        return f'Create Notion page: "{p.get("title", "?")}" under {p.get("parent_id", "?")}'
    if action == 'update_page':
        return f'Update Notion page {p.get("page_id")}'
    if action == 'create_database':
        return f'Create Notion database: "{p.get("title", "?")}" under {p.get("parent_page_id", "?")}'
    if action == 'update_database':
        changes = ', '.join(
            f'{k}={v}' for k, v in p.items() if k not in {'database_id', 'user_id'} and v
        )
        return f'Update Notion database {p.get("database_id")}: {changes or "(no changes)"}'
    if action == 'create_database_item':
        return f'Create Notion DB item in {p.get("database_id", "?")}'
    if action == 'update_database_item':
        return f'Update Notion DB item {p.get("item_id")}'
    if action == 'append_content':
        return f'Append content to Notion page {p.get("page_id")}'
    return f'Notion {action}'


def _fmt_calendar(action: str, p: dict[str, Any]) -> str:
    if action == 'create_event':
        return (
            f'Create calendar event: "{p.get("title", "?")}" '
            f'on {p.get("start_time", "?")}'
        )
    if action == 'update_event':
        return f'Update calendar event {p.get("event_id")}'
    if action == 'delete_event':
        return f'Delete calendar event {p.get("event_id")}'
    return f'Calendar {action}'


def _fmt_gmail(action: str, p: dict[str, Any]) -> str:
    if action == 'create_draft':
        return f'Create Gmail draft to {p.get("to", "?")}: "{p.get("subject", "(no subject)")}"'
    if action == 'send_email':
        return f'Send Gmail to {p.get("to", "?")}: "{p.get("subject", "(no subject)")}"'
    return f'Gmail {action}'


def _fmt_slack(action: str, p: dict[str, Any]) -> str:
    if action == 'send_message':
        channel = str(p.get('channel', '?')).lstrip('#')
        text = p.get('text', '')
        preview = text if len(text) <= 60 else text[:57] + '...'
        return f'Send Slack message to #{channel}: "{preview}"'
    return f'Slack {action}'


def _fmt_clonett(action: str, p: dict[str, Any]) -> str:
    if action == 'share_context':
        n = len(p.get('items') or [])
        who = f' about {p["company"]}' if p.get('company') else ''
        return (f'Share {n} email summar{"y" if n == 1 else "ies"}{who} with the project team '
                '(summaries only, never the emails themselves)')
    return f'clonett {action}'


_SUMMARY_BUILDERS = {
    'clonett': _fmt_clonett,
    'hubspot': _fmt_hubspot,
    'salesforce': _fmt_salesforce,
    'notion': _fmt_notion,
    'calendar': _fmt_calendar,
    'gmail': _fmt_gmail,
    'slack': _fmt_slack,
}


def build_summary(provider: str, action: str, payload: dict[str, Any]) -> str:
    """Return a one-line human summary for the confirmation card."""
    fmt = _SUMMARY_BUILDERS.get(provider)
    if fmt is None:
        return f'{provider} {action}'
    return fmt(action, payload)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _raw_database_url() -> str:
    """Return a plain asyncpg-compatible URL (strip the `+asyncpg` marker)."""
    url = os.getenv('DATABASE_URL')
    if not url:
        raise RuntimeError('DATABASE_URL is not configured')
    return url.replace('postgresql+asyncpg://', 'postgresql://', 1)


_IDENTITY_FIELD_NAMES = {'email', 'first_name', 'last_name', 'name', 'company'}


def _is_identity_field(key: str) -> bool:
    return key.endswith('_id') or key in _IDENTITY_FIELD_NAMES


def _looks_like_same_target(old_payload: dict, new_payload: dict) -> bool:
    """Whether two payloads for the same (session, provider, action) plausibly
    describe the same intended record, rather than two different ones.

    Used to detect "no wait, make it X instead" corrections to a draft the
    user hasn't confirmed yet, so the stale draft gets superseded instead of
    sitting alongside the corrected one in the confirmation queue. Found via
    live QA: correcting an unconfirmed lead's status before confirming left
    BOTH the stale and corrected drafts pending -- confirming the wrong card
    would apply outdated data, confirming both would create a duplicate
    record. Matches on any shared non-empty "identity" field (an *_id field,
    or email/first_name/last_name/name/company) with no identity field
    actually conflicting -- a differing identity field (e.g. a different
    first_name at the same account_id) means a genuinely different record,
    not a correction, and must never be superseded.
    """
    matched_identity_field = False
    for key, new_val in new_payload.items():
        if not new_val or not _is_identity_field(key):
            continue
        old_val = old_payload.get(key)
        if not old_val:
            continue
        if old_val != new_val:
            return False
        matched_identity_field = True
    return matched_identity_field


async def record_proposal(
    *,
    user_id: UUID,
    provider: str,
    action: str,
    payload: dict[str, Any],
    session_id: Optional[UUID] = None,
    deal_id: Optional[UUID] = None,
    lead_id: Optional[UUID] = None,
) -> CrmAuditLog:
    """Insert a pending audit row and return a hydrated `CrmAuditLog`.

    Called from the proposal tools which run inside the agent worker
    thread on a fresh event loop. Using the shared SQLAlchemy engine
    from a different loop blows up ("Future attached to a different
    loop"), so we open a one-shot asyncpg connection instead. The
    resulting `CrmAuditLog` is built manually from the inserted row —
    it is intentionally detached from any Session.

    When `session_id` is given and an existing PENDING proposal in this
    same session, for the same (provider, action), looks like the same
    target record (see `_looks_like_same_target`), that stale proposal is
    cancelled first. The returned row then carries a non-persisted
    `superseded_audit_id` attribute so the caller can tell the user what
    happened. `session_id` is never set by the batch lead-drafting
    pipeline (only interactive chat proposals set it), so this never
    touches those.
    """
    if not crm_executors.is_supported(provider, action):
        raise ValueError(f'Unsupported CRM write: {provider}.{action}')

    audit_id = uuid.uuid4()
    now = datetime.utcnow()
    payload_json = json.dumps(payload)

    conn = await asyncpg.connect(_raw_database_url())
    superseded_id: Optional[UUID] = None
    try:
        if session_id is not None:
            candidates = await conn.fetch(
                """
                SELECT id, payload FROM crm_audit_log
                WHERE user_id = $1 AND session_id = $2 AND provider = $3
                  AND action = $4 AND status = 'pending'
                ORDER BY created_at DESC
                """,
                user_id, session_id, provider, action,
            )
            for cand in candidates:
                cand_payload = json.loads(cand['payload']) if cand['payload'] else {}
                if _looks_like_same_target(cand_payload, payload):
                    await conn.execute(
                        "UPDATE crm_audit_log SET status = 'cancelled', updated_at = $2 WHERE id = $1",
                        cand['id'], now,
                    )
                    superseded_id = cand['id']
                    break

        row = await conn.fetchrow(
            """
            INSERT INTO crm_audit_log (
                id, user_id, session_id, deal_id, lead_id,
                provider, action, payload, result, status,
                created_at, updated_at
            )
            VALUES (
                $1, $2, $3, $4, $5,
                $6, $7, $8::jsonb, NULL, 'pending',
                $9, $10
            )
            RETURNING id, user_id, session_id, deal_id, lead_id, provider, action,
                      payload, result, status, created_at, updated_at
            """,
            audit_id, user_id, session_id, deal_id, lead_id,
            provider, action, payload_json, now, now,
        )
    finally:
        await conn.close()

    result_row = CrmAuditLog(
        id=row['id'],
        user_id=row['user_id'],
        session_id=row['session_id'],
        deal_id=row['deal_id'],
        lead_id=row['lead_id'],
        provider=row['provider'],
        action=row['action'],
        payload=json.loads(row['payload']) if row['payload'] else {},
        result=json.loads(row['result']) if row['result'] else None,
        status=row['status'],
        created_at=row['created_at'],
        updated_at=row['updated_at'],
    )
    result_row.superseded_audit_id = superseded_id
    return result_row


def _outreach_texts(row) -> Optional[tuple[str, str]]:
    """(subject, body) of a lead-linked outreach email, else None."""
    if row.provider != 'gmail' or row.action != 'send_email' or row.lead_id is None:
        return None
    payload = row.payload or {}
    return str(payload.get('subject') or ''), str(payload.get('body') or '')


def outreach_review_notes(row) -> list[str]:
    """Review notes for a pending lead outreach email; empty for anything else."""
    texts = _outreach_texts(row)
    if texts is None or row.status != 'pending':
        return []
    return draft_lint.review_notes(*texts)


def outreach_blocking_notes(row) -> list[str]:
    texts = _outreach_texts(row)
    if texts is None:
        return []
    return [f'Fix before sending: {p.detail}' for p in draft_lint.blocking(draft_lint.find_problems(*texts))]


async def execute_proposal(
    *,
    audit_id: UUID,
    user_id: UUID,
) -> CrmAuditLog:
    """Run the real CRM call for a pending proposal, persist the outcome."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        # Refuse unfinished text BEFORE claiming: a rejected confirm leaves the
        # proposal pending, so the rep can fix the draft and confirm again.
        # (Failing after the claim would burn the proposal.)
        pending = await crm_audit_repo.get_for_user(db, audit_id=audit_id, user_id=user_id)
        if pending is not None and pending.status == 'pending':
            unfinished = outreach_blocking_notes(pending)
            if unfinished:
                raise ProposalInvalidError(' '.join(unfinished))
        # Atomic pending->confirmed claim, not a plain SELECT + Python-side
        # status check -- closes a double-execute race (double-click,
        # client retry, two tabs) where two concurrent confirms could both
        # see 'pending' and both run the real external write. See
        # `crm_audit_repo.claim_pending`.
        row = await crm_audit_repo.claim_pending(
            db, audit_id=audit_id, user_id=user_id
        )
        if row is None:
            existing = await crm_audit_repo.get_for_user(
                db, audit_id=audit_id, user_id=user_id
            )
            if existing is None:
                raise ProposalNotFoundError(str(audit_id))
            raise ProposalStateError(
                f'Proposal {audit_id} is already {existing.status}'
            )
        blocked = await send_guard.check_outreach_send(db, row=row)
        if blocked:
            failed = await crm_audit_repo.mark_failed(db, row=row, error=blocked)
            await _on_proposal_failed_or_cancelled(db, audit_row=failed)
            return failed
        try:
            # `crm_executors.execute` calls the underlying tool with no
            # explicit `user_id` (stripped from the payload on purpose --
            # a stored proposal shouldn't carry its own identity). Every
            # tool's credential lookup resolves the real user via
            # `credentials_store.resolve_user_id`, which reads the current
            # `AgentRequestContext` -- set by `routers/chat.py` during a
            # live turn, but never set here, since confirming happens from
            # a standalone endpoint click, not inside a chat invocation.
            # Without this, every confirm silently resolved to the literal
            # string "default" instead of `row.user_id`, so a connected
            # account's own write always failed as "not connected" --
            # found via live QA testing, verified with a real HubSpot
            # confirm before this fix existed.
            with use_agent_context(AgentRequestContext(
                user_id=row.user_id, deal_id=row.deal_id, session_id=row.session_id,
            )):
                # `execute` is a sync function whose tools internally do
                # `loop.run_until_complete(...)` -- fine when the agent
                # calls it from LangGraph's worker thread (no running loop
                # there), but confirming happens directly inside this
                # already-running request handler, where that raises
                # "This event loop is already running". Running it in a
                # real separate thread (not just awaiting it) reproduces
                # the environment tools actually expect; `asyncio.to_thread`
                # copies the current contextvars context into that thread,
                # so the `AgentRequestContext` set just above still resolves
                # correctly there. Found and verified via live QA testing.
                result = await asyncio.to_thread(
                    crm_executors.execute, row.provider, row.action, row.payload or {},
                )
        except crm_executors.CrmExecutionError as exc:
            executed = await crm_audit_repo.mark_failed(
                db, row=row, error=str(exc),
            )
            await _on_proposal_failed_or_cancelled(db, audit_row=executed)
            return executed
        except Exception as exc:
            executed = await crm_audit_repo.mark_failed(
                db, row=row, error=f'unexpected: {exc}'[:500],
            )
            await _on_proposal_failed_or_cancelled(db, audit_row=executed)
            return executed
        executed = await crm_audit_repo.mark_executed(db, row=row, result=result)
        await _on_proposal_executed(db, audit_row=executed)
        return executed


async def _on_proposal_executed(db: AsyncSession, *, audit_row: CrmAuditLog) -> None:
    """Dispatch a successfully-executed, lead-linked proposal to the right

    lead-pipeline hook. Not every lead-linked write is an outreach send —
    a confirmed meeting (`calendar.create_event`) means something different
    (the lead becomes a deal) than a sent email does.
    """
    if audit_row.lead_id is None:
        return
    if audit_row.provider == 'gmail' and audit_row.action == 'send_email':
        await lead_pipeline.on_outreach_sent(db, audit_row=audit_row)
    elif audit_row.provider == 'calendar' and audit_row.action == 'create_event':
        await lead_pipeline.on_meeting_scheduled(db, audit_row=audit_row)


async def _on_proposal_failed_or_cancelled(db: AsyncSession, *, audit_row: CrmAuditLog) -> None:
    """Same idea for a failed or cancelled proposal. Only an outreach send has

    a draft/lead state worth reverting (back to 'ready' for a retry) — a
    failed or cancelled calendar booking doesn't change anything about the
    lead's conversation state, so it's just left as-is for the human to
    retry proposing a time.
    """
    if audit_row.lead_id is None:
        return
    if audit_row.provider == 'gmail' and audit_row.action == 'send_email':
        if audit_row.status == 'failed':
            await lead_pipeline.on_outreach_failed(db, audit_row=audit_row)
        else:
            await lead_pipeline.on_outreach_cancelled(db, audit_row=audit_row)


async def cancel_proposal(
    *,
    audit_id: UUID,
    user_id: UUID,
) -> CrmAuditLog:
    """Flip a pending proposal to status='cancelled'."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        # Atomic pending->cancelled claim -- see `claim_pending`'s docstring
        # for the race this (and `execute_proposal`'s equivalent) closes,
        # including a "Cancel" landing after a concurrent "Confirm" already
        # started executing.
        cancelled = await crm_audit_repo.cancel_if_pending(
            db, audit_id=audit_id, user_id=user_id
        )
        if cancelled is None:
            existing = await crm_audit_repo.get_for_user(
                db, audit_id=audit_id, user_id=user_id
            )
            if existing is None:
                raise ProposalNotFoundError(str(audit_id))
            raise ProposalStateError(
                f'Proposal {audit_id} is already {existing.status}'
            )
        await _on_proposal_failed_or_cancelled(db, audit_row=cancelled)
        return cancelled


async def edit_proposal(
    *,
    audit_id: UUID,
    user_id: UUID,
    field_updates: dict[str, Any],
) -> CrmAuditLog:
    """Revise a still-pending proposal's content before it's confirmed.

    The approval gate only ever offered Confirm or Cancel -- to change
    so much as a typo in a drafted email, the only option was to cancel
    the whole proposal and have the agent start over. Only a per-
    (provider, action) allowlist of fields can be touched (see
    EDITABLE_PAYLOAD_FIELDS) -- e.g. a gmail.send_email draft's
    subject/body, never its `to` address. If the proposal is lead-
    linked, the matching `lead_messages` row is kept in sync so the
    thread view never shows stale content next to an edited card.

    Raises:
        ProposalNotFoundError: no such proposal for this user.
        ProposalStateError: the proposal is no longer pending (already
            confirmed/executed/failed/cancelled, including by a
            concurrent request racing this edit).
        ProposalNotEditableError: this (provider, action) has no
            editable fields, or `field_updates` names one outside its
            allowlist.
    """
    session_factory = get_session_factory()
    async with session_factory() as db:
        row = await crm_audit_repo.get_for_user(db, audit_id=audit_id, user_id=user_id)
        if row is None:
            raise ProposalNotFoundError(str(audit_id))
        if row.status != 'pending':
            raise ProposalStateError(f'Proposal {audit_id} is already {row.status}')

        allowed = EDITABLE_PAYLOAD_FIELDS.get((row.provider, row.action))
        if not allowed:
            raise ProposalNotEditableError(
                f'{row.provider}.{row.action} proposals cannot be edited'
            )
        invalid = set(field_updates) - allowed
        if invalid:
            raise ProposalNotEditableError(
                f'Cannot edit field(s) {sorted(invalid)} on a {row.provider}.{row.action} '
                f'proposal; editable fields are {sorted(allowed)}'
            )

        updated = await crm_audit_repo.update_payload_if_pending(
            db, audit_id=audit_id, user_id=user_id, field_updates=field_updates,
        )
        if updated is None:
            # Lost a race with a concurrent confirm/cancel between the
            # status check above and the write.
            raise ProposalStateError(f'Proposal {audit_id} is no longer pending')

        if updated.lead_id is not None:
            message = await lead_messages_repo.get_by_crm_audit_id(db, crm_audit_id=updated.id)
            if message is not None:
                await lead_messages_repo.update_content(
                    db, message=message,
                    subject=field_updates.get('subject'),
                    body=field_updates.get('body'),
                )
        return updated
