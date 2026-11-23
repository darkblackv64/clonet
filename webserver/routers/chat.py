"""Chat endpoints: send messages to the orchestrator, persist to DB.

Both `/message` (non-streaming) and `/stream` (SSE) load the existing
conversation from `chat_messages`, pass it to the agent, and then append the
new user and assistant rows. Every request is scoped to the authenticated
user — sessions belonging to another user return 404.
"""

import json
import logging
import re
import uuid
from typing import AsyncGenerator
from typing import Optional
from uuid import UUID

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import status
from langchain_core.messages import AIMessage
from langchain_core.messages import BaseMessage
from langchain_core.messages import HumanMessage
from langchain_core.messages import SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from agents.context import AgentRequestContext
from agents.context import use_agent_context
from agents.proposal_tools import PROPOSAL_TOOL_NAMES
from auth import CurrentUser
from auth import get_current_user
from database import ChatMessage
from database import ChatSession
from database import Deal
from database import get_db
from database.connection import get_session_factory
from database.repositories import chat_messages as messages_repo
from database.repositories import chat_sessions as sessions_repo
from database.repositories import crm_audit as crm_audit_repo
from database.repositories import deals as deals_repo
from deps import get_orchestrator
from models import ChatRequest
from models import ChatResponse
from models import CrmConfirmationEnvelope
from services import crm_proposals
from services import deal_memory as deal_memory_service
from services import team_context as team_context_service
from services import untrusted
from services.rate_limit import rate_limit


log = logging.getLogger(__name__)


router = APIRouter()


def _create_sse_event(event_type: str, data: dict) -> dict:
    return {'event': event_type, 'data': json.dumps(data)}


def _extract_tool_name(event: dict, data: dict) -> str:
    return data.get('name') or event.get('name') or 'tool'


def _create_tool_info(event: dict, data: dict) -> dict:
    tool_input = data.get('input', {})
    return {
        'id': event.get('run_id', str(uuid.uuid4())),
        'name': _extract_tool_name(event, data),
        'args': tool_input if isinstance(tool_input, dict) else {'input': tool_input},
        'status': 'pending',
    }


def _handle_token_event(chunk, full_response: str) -> tuple[str, dict | None]:
    if not chunk or not hasattr(chunk, 'content') or not chunk.content:
        return full_response, None
    content = chunk.content
    if not isinstance(content, str):
        return full_response, None
    return (
        full_response + content,
        _create_sse_event('token', {'content': content}),
    )


def _handle_tool_end_event(event: dict, data: dict, tool_calls_info: list[dict]) -> dict | None:
    tool_id = event.get('run_id', '')
    output = data.get('output', '')
    for tool_call in tool_calls_info:
        if tool_call['id'] == tool_id:
            tool_call['status'] = 'completed'
            tool_call['result'] = str(output)[:500] if output else ''
            return _create_sse_event('tool_end', tool_call)
    return None


def _parse_proposal_payload(raw: object) -> Optional[UUID]:
    """Pull `audit_id` out of a proposal tool's JSON output, else None.

    Proposal tools return a JSON-encoded dict with `audit_id`. Any tool
    output that doesn't match (non-JSON, missing key, malformed UUID) is
    silently ignored so a downstream error never poisons the response.
    """
    if hasattr(raw, 'content'):
        raw = raw.content
    if not isinstance(raw, str):
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(parsed, dict):
        return None
    audit_raw = parsed.get('audit_id')
    if not isinstance(audit_raw, str):
        return None
    try:
        return UUID(audit_raw)
    except ValueError:
        return None


def _collect_proposal_audit_ids(messages_out: list) -> list[UUID]:
    """Inspect agent output messages and extract audit_ids of proposal tools."""
    audit_ids: list[UUID] = []
    seen: set[UUID] = set()
    for msg in messages_out:
        name = getattr(msg, 'name', None)
        if name not in PROPOSAL_TOOL_NAMES:
            continue
        audit_id = _parse_proposal_payload(msg)
        if audit_id is not None and audit_id not in seen:
            seen.add(audit_id)
            audit_ids.append(audit_id)
    return audit_ids


_PROVIDER_ALIASES: dict[str, tuple[str, ...]] = {
    'hubspot': ('hubspot',),
    'salesforce': ('salesforce',),
    'calendar': ('calendar',),
    'gmail': ('gmail',),
    'drive': ('drive', 'google drive'),
    'slack': ('slack',),
    'notion': ('notion',),
}


def _mentions_provider(text: str, provider: str) -> bool:
    lowered = text.lower()
    return any(alias in lowered for alias in _PROVIDER_ALIASES.get(provider, ()))


def _build_connect_suppression_note(providers: list[str]) -> str:
    """Deterministic correction appended whenever a speculative
    `request_integration_connect` call gets suppressed.

    Found via live testing: the model's own reply text still says
    something like "I've opened the connection popup so you can
    reauthorize Salesforce" even when the backend gate above correctly
    suppressed the popup -- the model wrote that sentence believing its
    tool call succeeded, and nothing told it (or corrected the user)
    otherwise. The structured `integration_connect_requested` field the
    frontend actually uses was already correct (empty); the chat text
    was the only thing lying. This note is appended unconditionally
    whenever a suppression happens, rather than trying to detect and
    edit out the model's specific claim (fragile -- phrasing varies),
    since it's always true and never redundant in a way that reads as
    wrong.
    """
    names = ', '.join(provider.capitalize() for provider in providers)
    pronoun = 'it' if len(providers) == 1 else 'them'
    return (
        f"\n\n_(I can't open the connect popup for {names} automatically here -- "
        f"go to Settings → Connections to reconnect {pronoun}.)_"
    )


def _tool_output_text(raw: object) -> str:
    content = getattr(raw, 'content', raw)
    return content if isinstance(content, str) else str(content)


def _detect_not_connected_providers(messages_out: list) -> set[str]:
    """Which provider, if any, may license an implicit request_integration_connect.

    Only the FIRST real tool call of the turn counts. Live testing found a
    second-order version of the speculative-popup bug: the model would
    check HubSpot first (a real, successful "no results" answer), then
    proactively try Salesforce too on its own initiative, get a genuine
    "not connected" from THAT self-initiated attempt, and treat it as
    license to pop the connect dialog anyway. A `not connected` result
    only reflects the user's actual ask when it's the first thing tried
    this turn — anything the agent tried afterward on its own is a
    secondary, speculative lookup, not the primary request.
    """
    for msg in messages_out:
        name = getattr(msg, 'name', None)
        if not name or name == 'request_integration_connect':
            continue
        text = _tool_output_text(msg).lower()
        if 'not connected' not in text:
            return set()
        return {
            provider for provider, aliases in _PROVIDER_ALIASES.items()
            if any(alias in text for alias in aliases)
        }
    return set()


def _is_legitimate_connect_request(
    *, provider: str, user_message: str, not_connected_providers: set[str],
) -> bool:
    """Deterministic gate on request_integration_connect.

    The model's own prompt-following for "never call this speculatively"
    isn't reliable — identical input produced different behavior run to
    run in live testing. A disruptive, user-visible popup firing for the
    wrong reason needs a hard backend gate, not a soft instruction, same
    as every write in this app goes through `crm_proposals` instead of
    trusting the agent not to misfire.
    """
    if _mentions_provider(user_message, provider):
        return True
    return provider in not_connected_providers


def _implicit_connect_providers(messages_out: list, *, user_message: str) -> list[str]:
    """Providers whose popup should open without the model asking: the one that
    failed on the turn's first real tool call, plus any later "not connected"
    provider the user's own message named. Mirrors the streaming path."""
    providers = set(_detect_not_connected_providers(messages_out))
    for msg in messages_out:
        name = getattr(msg, 'name', None)
        if not name or name == 'request_integration_connect':
            continue
        text = _tool_output_text(msg).lower()
        if 'not connected' not in text:
            continue
        providers.update(
            provider for provider, aliases in _PROVIDER_ALIASES.items()
            if any(alias in text for alias in aliases) and _mentions_provider(user_message, provider)
        )
    return sorted(providers)


def _parse_integration_connect_payload(raw: object) -> Optional[str]:
    """Pull `provider` out of `request_integration_connect`'s JSON output."""
    if hasattr(raw, 'content'):
        raw = raw.content
    if not isinstance(raw, str):
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(parsed, dict) or parsed.get('status') != 'integration_connect_requested':
        return None
    provider = parsed.get('provider')
    return provider if isinstance(provider, str) else None


def _collect_integration_connect_requests(
    messages_out: list, *, user_message: str,
) -> tuple[list[str], list[str]]:
    """Inspect agent output messages for legitimate `request_integration_connect`
    calls — filtering out any the model fired speculatively (see
    `_is_legitimate_connect_request`).

    Returns (legitimate_providers, suppressed_providers). The caller must
    use `suppressed_providers` to correct the response text via
    `_build_connect_suppression_note` -- the model's own reply text has no
    idea its tool call got suppressed, and will happily claim it opened a
    popup that never actually fires. See that function's docstring.
    """
    not_connected = _detect_not_connected_providers(messages_out)
    providers: list[str] = []
    suppressed: list[str] = []
    seen: set[str] = set()
    for msg in messages_out:
        if getattr(msg, 'name', None) != 'request_integration_connect':
            continue
        provider = _parse_integration_connect_payload(msg)
        if provider is None or provider in seen:
            continue
        if not _is_legitimate_connect_request(
            provider=provider, user_message=user_message, not_connected_providers=not_connected,
        ):
            log.warning(
                'Suppressed speculative request_integration_connect(%s): not '
                'user-requested and no matching "not connected" tool result this turn',
                provider,
            )
            seen.add(provider)
            suppressed.append(provider)
            continue
        seen.add(provider)
        providers.append(provider)
    return providers, suppressed


async def _load_confirmation_envelopes(
    db: AsyncSession,
    *,
    audit_ids: list[UUID],
    user_id: UUID,
) -> list[CrmConfirmationEnvelope]:
    """Fetch audit rows by id (ownership-checked) and wrap as envelopes."""
    envelopes: list[CrmConfirmationEnvelope] = []
    for audit_id in audit_ids:
        row = await crm_audit_repo.get_for_user(
            db, audit_id=audit_id, user_id=user_id,
        )
        if row is None:
            continue
        summary = crm_proposals.build_summary(
            row.provider, row.action, row.payload or {}
        )
        envelopes.append(
            CrmConfirmationEnvelope(
                id=row.id,
                user_id=row.user_id,
                session_id=row.session_id,
                deal_id=row.deal_id,
                lead_id=row.lead_id,
                provider=row.provider,
                action=row.action,
                status=row.status,
                summary=summary,
                payload=row.payload or {},
                result=row.result,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
        )
    return envelopes


def _derive_title(message_text: str) -> str:
    """Turn the first user message into a short session title."""
    snippet = message_text.strip().replace('\n', ' ')
    return (snippet[:50] + '...') if len(snippet) > 50 else snippet


def _messages_to_langchain_history(
    messages: list[ChatMessage],
    names: Optional[dict[UUID, str]] = None,
) -> list[BaseMessage]:
    """Convert stored messages into LangChain history.

    We only forward user/assistant turns to the agent — system/tool rows
    are metadata that the agent rebuilds from scratch each turn. In a shared
    Project chat (`names` given) each person's message is prefixed with their
    name so the model can tell who said what.
    """
    history: list[BaseMessage] = []
    for msg in messages:
        if msg.role == 'user':
            who = names.get(msg.author_user_id) if names and msg.author_user_id else None
            history.append(HumanMessage(content=f'[{who}]: {msg.content}' if who else msg.content))
        elif msg.role == 'assistant':
            history.append(AIMessage(content=msg.content))
    return history


def _format_memory_for_prompt(deal: Deal) -> Optional[str]:
    """Render a deal's memory snapshot as a compact system-prompt block.

    Returns None when there's nothing to inject (no memory or empty). Kept
    small: we truncate long JSON dumps so the context window stays sane.
    """
    if not deal.memory:
        return None
    memory_json = json.dumps(deal.memory, ensure_ascii=False, default=str)
    truncated = memory_json[:8000]
    updated = deal.memory_updated_at.isoformat() if deal.memory_updated_at else 'unknown'
    sources = ', '.join(deal.data_sources or []) or 'none'
    return (
        f'You are assisting on the deal "{untrusted.sanitize(deal.name, 120)}"'
        f' (company: {untrusted.sanitize(deal.company_name, 120) or "unknown"}).\n'
        f'Below is the most recent memory snapshot (sources: {sources}, '
        f'updated: {updated}).\n'
        'Answer using this memory first; only call tools if the user explicitly '
        'asks for fresh data or if the memory is insufficient.\n'
        f'{untrusted.RULE}\n\n'
        f'MEMORY:\n{untrusted.wrap("crm memory", truncated, 8000)}'
    )


async def _load_deal_for_session(
    db: AsyncSession,
    *,
    session_row: ChatSession,
    user_id: UUID,
) -> Optional[Deal]:
    """Return the deal a session belongs to, or None for general sessions.
    Access is the ACTING user's: a shared deal chat is open to every member,
    not just whoever started it."""
    if session_row.type != 'deal' or session_row.deal_id is None:
        return None
    return await deals_repo.get_for_user(
        db,
        deal_id=session_row.deal_id,
        user_id=user_id,
    )


def _deal_needs_memory_build(deal: Optional[Deal]) -> bool:
    """True when the deal is ready for a lazy memory snapshot.

    We only build when the user selected data sources and we know the
    company name — otherwise there's nothing to fetch against.
    """
    if deal is None or deal.memory is not None:
        return False
    return bool(deal.company_name and deal.data_sources)


async def _build_deal_memory(
    db: AsyncSession,
    *,
    deal_id: UUID,
    user_id: UUID,
    data_sources: list[str],
    company_name: str,
) -> Optional[Deal]:
    """Fetch the snapshot for a deal and persist it. Best-effort.

    Re-loads the deal inside `db` so callers can safely pass values
    captured from a different session. On any failure we log and fall
    back to whatever row we just re-loaded so the turn can still
    proceed — the agent can always call `refresh_deal_memory`.
    """
    fresh = await deals_repo.get_for_user(db, deal_id=deal_id, user_id=user_id)
    if fresh is None:
        return None
    try:
        snapshot = await deal_memory_service.build_memory(
            user_id=str(user_id),
            data_sources=data_sources,
            company_name=company_name,
        )
    except Exception:
        log.exception('deal %s: initial memory build failed', deal_id)
        return fresh
    return await deals_repo.set_memory(db, deal=fresh, memory=snapshot)


async def _ensure_deal_memory(
    db: AsyncSession,
    *,
    session_row: ChatSession,
    user_id: UUID,
) -> Optional[Deal]:
    """Convenience wrapper used by the non-streaming endpoint.

    The streaming endpoint splits this into `_load_deal_for_session` +
    `_deal_needs_memory_build` + `_build_deal_memory` so it can emit
    progress events around the build.
    """
    deal = await _load_deal_for_session(db, session_row=session_row, user_id=user_id)
    if not _deal_needs_memory_build(deal):
        return deal
    assert deal is not None  # _deal_needs_memory_build guards this.
    return await _build_deal_memory(
        db,
        deal_id=deal.id,
        user_id=user_id,
        data_sources=list(deal.data_sources),
        company_name=deal.company_name,
    )


def _prepend_deal_system_prompt(
    history: list[BaseMessage],
    deal: Optional[Deal],
    team_context: Optional[str] = None,
) -> list[BaseMessage]:
    """Prepend a memory system message when we have a deal with a snapshot, and
    the team/handoff context when the Project is shared."""
    if deal is None:
        return history
    blocks = [b for b in (_format_memory_for_prompt(deal), team_context) if b]
    if not blocks:
        return history
    return [SystemMessage(content='\n\n'.join(blocks)), *history]


async def _team_chat_context(
    db: AsyncSession,
    *,
    deal: Optional[Deal],
    prior: list[ChatMessage],
    user: CurrentUser,
) -> tuple[Optional[str], Optional[dict[UUID, str]]]:
    """(team context block, author names) for a shared Project chat; (None, None)
    for general chats and for Projects only one person works."""
    if deal is None:
        return None, None
    authors = {m.author_user_id for m in prior if m.role == 'user'}
    return await team_context_service.build(
        db, deal=deal, user_id=user.user_id, prior_authors=authors
    )


def _current_message(request_message: str, user: CurrentUser, names: Optional[dict[UUID, str]]) -> HumanMessage:
    who = names.get(user.user_id) if names else None
    return HumanMessage(content=f'[{who}]: {request_message}' if who else request_message)


async def _resolve_or_create_session(
    db: AsyncSession,
    *,
    user: CurrentUser,
    request: ChatRequest,
) -> ChatSession:
    """Return the session to chat against, creating one on the fly if missing."""
    if request.session_id is not None:
        session_row = await sessions_repo.get_for_user(
            db,
            session_id=request.session_id,
            user_id=user.user_id,
        )
        if session_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Session not found',
            )
        return session_row
    if request.session_type == 'deal':
        if request.deal_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='deal_id is required when session_type=deal',
            )
        deal = await deals_repo.get_for_user(
            db,
            deal_id=request.deal_id,
            user_id=user.user_id,
        )
        if deal is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Deal not found',
            )
    return await sessions_repo.create(
        db,
        user_id=user.user_id,
        type=request.session_type,
        deal_id=request.deal_id if request.session_type == 'deal' else None,
        title=_derive_title(request.message),
    )


# A parenthetical/bracketed aside containing one of these verbs is the
# specific failure signature found via live testing: the model writes
# "(calling...)" or "[data pending]" instead of actually calling a tool
# and using its real result -- a cross-CRM question where only one
# system was connected, answered with a stub instead of the real number
# for the connected one. Found non-deterministic (2 of 3 repeated runs
# were correct) at temperature 0, so a prompt instruction alone doesn't
# reliably prevent it. This can't be a hard deterministic gate the way
# the integration-connect popup is -- there's no boolean to check on
# free-text prose -- so instead: detect the specific signature and
# retry once with a corrective nudge. Narrow and conservative by
# design: a false positive just costs one extra LLM round-trip, a false
# negative is the pre-existing status quo.
_LAZY_PLACEHOLDER_PATTERN = re.compile(
    r'[\(\[][^)\]\n]{0,50}\b(calling|fetching|checking|pending|loading|retrieving)\b[^)\]\n]{0,50}[\)\]]',
    re.IGNORECASE,
)

_PLACEHOLDER_CORRECTION_NUDGE = (
    'Your previous reply included a placeholder (like "(calling...)" or '
    '"[data pending]") instead of actually calling the tool and using its '
    'real result. Call the necessary tool(s) now and give the actual '
    'answer -- do not write another placeholder.'
)


def _looks_like_lazy_placeholder(text: str) -> bool:
    """Whether `text` contains the lazy-placeholder failure signature."""
    return bool(text) and bool(_LAZY_PLACEHOLDER_PATTERN.search(text))


@router.post('/message', response_model=ChatResponse, dependencies=[Depends(rate_limit('chat', 30, 60))])
async def send_message(
    request: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    orchestrator=Depends(get_orchestrator),
) -> ChatResponse:
    """Send a message and receive a single response (non-streaming)."""
    session_row = await _resolve_or_create_session(db, user=user, request=request)
    deal = await _ensure_deal_memory(db, session_row=session_row, user_id=user.user_id)
    prior = await messages_repo.list_for_session(db, session_id=session_row.id)
    team_ctx, names = await _team_chat_context(db, deal=deal, prior=prior, user=user)
    history = _messages_to_langchain_history(prior, names)
    history.append(_current_message(request.message, user, names))
    history = _prepend_deal_system_prompt(history, deal, team_ctx)
    await messages_repo.add(
        db,
        session_id=session_row.id,
        role='user',
        content=request.message,
        author_user_id=user.user_id,
    )
    agent_ctx = AgentRequestContext(
        user_id=user.user_id,
        deal_id=session_row.deal_id,
        session_id=session_row.id,
    )
    try:
        with use_agent_context(agent_ctx):
            result = await orchestrator.ainvoke({'messages': history})
    except Exception as exc:
        response_content = f'Error processing request: {exc}'
        assistant_row = await messages_repo.add(
            db,
            session_id=session_row.id,
            role='assistant',
            content=response_content,
        )
        return ChatResponse(
            session_id=session_row.id,
            message=response_content,
            created_at=assistant_row.created_at,
        )
    messages_out = result.get('messages', [])
    response_message = messages_out[-1] if messages_out else None
    response_content = (
        response_message.content
        if response_message is not None
        else 'No response from agent.'
    )
    if _looks_like_lazy_placeholder(response_content):
        log.warning(
            'Detected a lazy placeholder in the agent response; retrying once: %r',
            response_content[:200],
        )
        retry_history = history + [
            AIMessage(content=response_content),
            HumanMessage(content=_PLACEHOLDER_CORRECTION_NUDGE),
        ]
        try:
            with use_agent_context(agent_ctx):
                retry_result = await orchestrator.ainvoke({'messages': retry_history})
            retry_messages_out = retry_result.get('messages', [])
            retry_message = retry_messages_out[-1] if retry_messages_out else None
            if retry_message is not None and retry_message.content:
                result = retry_result
                messages_out = retry_messages_out
                response_content = retry_message.content
                if _looks_like_lazy_placeholder(response_content):
                    log.warning(
                        'Retry still contains a lazy placeholder; using it anyway '
                        '(no further retries): %r', response_content[:200],
                    )
        except Exception:
            log.exception(
                'Retry after lazy-placeholder detection failed; using original response'
            )
    connect_requests, suppressed_connects = _collect_integration_connect_requests(
        messages_out, user_message=request.message,
    )
    if suppressed_connects:
        response_content += _build_connect_suppression_note(suppressed_connects)
    # Same as the stream path: a "not connected" answer to the first tool call
    # opens the popup even if the model never calls request_integration_connect.
    for provider in _implicit_connect_providers(messages_out, user_message=request.message):
        if provider not in connect_requests:
            connect_requests.append(provider)
    assistant_row = await messages_repo.add(
        db,
        session_id=session_row.id,
        role='assistant',
        content=response_content,
    )
    await sessions_repo.touch(db, session_row=session_row)
    audit_ids = _collect_proposal_audit_ids(messages_out)
    confirmations = await _load_confirmation_envelopes(
        db, audit_ids=audit_ids, user_id=user.user_id,
    )
    return ChatResponse(
        session_id=session_row.id,
        message=response_content,
        created_at=assistant_row.created_at,
        confirmation_required=confirmations,
        integration_connect_requested=connect_requests,
    )


@router.options('/stream')
async def stream_options() -> dict:
    """CORS preflight for the SSE stream endpoint."""
    return {'status': 'ok'}


def _friendly_stream_error(exc: Exception) -> str:
    """Plain-language reason for an agent failure mid-stream.

    An unhandled exception used to kill the SSE connection, which the browser
    reports as the useless "network error". The usual real cause is the LLM
    provider refusing the call (free OpenRouter models are rate-limited).
    """
    text = f'{type(exc).__name__}: {exc}'
    if 'free-models-per-day' in text:
        return (
            'The free AI model hit its daily request limit (OpenRouter free accounts get 50 '
            'per day; it resets at midnight UTC). Try again after the reset, or add credit '
            'on OpenRouter to raise the limit.'
        )
    if 'RateLimit' in text or '429' in text:
        return (
            'The AI model is rate-limited right now (free-tier models often are). '
            'Wait a moment and send it again, or switch OPENROUTER_MODEL to a paid model.'
        )
    if '402' in text:
        return 'The AI provider refused the request: out of credit. Add credit and try again.'
    return 'Something went wrong while the assistant was working. Please try again.'


async def _stream_agent_events(orchestrator, payload: dict):
    """`orchestrator.astream_events`, but a failure becomes a final synthetic
    `_stream_error` event instead of an exception that drops the connection.
    Events already yielded (tool results, connect popups) still reach the user."""
    try:
        async for event in orchestrator.astream_events(payload, version='v2'):
            yield event
    except Exception as exc:
        log.exception('agent stream failed')
        yield {'event': '_stream_error', 'data': {'message': _friendly_stream_error(exc)}}


async def _create_stream_generator(
    request: ChatRequest,
    user: CurrentUser,
    orchestrator,
) -> AsyncGenerator[dict, None]:
    """Build the SSE generator for the streaming endpoint.

    We can't hold a single AsyncSession across the whole stream because
    FastAPI would close it as soon as the dependency exits. We therefore
    open short-lived sessions for the DB writes we need (resolve, append
    user message, append assistant message).
    """
    session_factory = get_session_factory()

    async with session_factory() as db:
        session_row = await _resolve_or_create_session(db, user=user, request=request)
        deal = await _load_deal_for_session(db, session_row=session_row, user_id=user.user_id)
        prior = await messages_repo.list_for_session(db, session_id=session_row.id)
        team_ctx, names = await _team_chat_context(db, deal=deal, prior=prior, user=user)
        await messages_repo.add(
            db,
            session_id=session_row.id,
            role='user',
            content=request.message,
            author_user_id=user.user_id,
        )

    yield _create_sse_event('start', {'session_id': str(session_row.id)})

    # Lazy memory build for the first deal-chat turn. Emitting progress
    # events lets the UI show a 'Building project memory...' banner
    # during the 5-15s it can take to fan out to every integration.
    if _deal_needs_memory_build(deal):
        assert deal is not None
        build_deal_id = deal.id
        build_user_id = user.user_id
        build_sources = list(deal.data_sources or [])
        build_company = deal.company_name
        yield _create_sse_event(
            'memory_building',
            {
                'deal_id': str(build_deal_id),
                'company_name': build_company,
                'sources': build_sources,
            },
        )
        async with session_factory() as db:
            deal = await _build_deal_memory(
                db,
                deal_id=build_deal_id,
                user_id=build_user_id,
                data_sources=build_sources,
                company_name=build_company,
            )
        yield _create_sse_event(
            'memory_ready',
            {
                'deal_id': str(deal.id) if deal else None,
                'sources_fetched': list((deal.memory or {}).keys()) if deal else [],
            },
        )

    history = _messages_to_langchain_history(prior, names)
    history.append(_current_message(request.message, user, names))
    history = _prepend_deal_system_prompt(history, deal, team_ctx)

    agent_ctx = AgentRequestContext(
        user_id=user.user_id,
        deal_id=session_row.deal_id,
        session_id=session_row.id,
    )
    full_response = ''
    tool_calls_info: list[dict] = []
    pending_audit_ids: list[UUID] = []
    not_connected_providers: set[str] = set()
    suppressed_connect_providers: list[str] = []
    first_real_tool_seen = False
    emitted_connect_providers: set[str] = set()
    stream_error: str | None = None
    with use_agent_context(agent_ctx):
        async for event in _stream_agent_events(orchestrator, {'messages': history}):
            kind = event.get('event')
            data = event.get('data', {})
            if kind == '_stream_error':
                stream_error = data.get('message')
                yield _create_sse_event('error', {'error': stream_error})
            elif kind == 'on_chat_model_stream':
                full_response, sse_event = _handle_token_event(
                    data.get('chunk'), full_response
                )
                if sse_event:
                    yield sse_event
            elif kind == 'on_tool_start':
                tool_info = _create_tool_info(event, data)
                tool_calls_info.append(tool_info)
                yield _create_sse_event('tool_start', tool_info)
            elif kind == 'on_tool_end':
                sse_event = _handle_tool_end_event(event, data, tool_calls_info)
                if sse_event:
                    yield sse_event
                tool_name = _extract_tool_name(event, data)
                # Same "first real tool of the turn only" rule as
                # `_detect_not_connected_providers` -- a provider the agent
                # tried on its own AFTER an earlier tool already answered
                # doesn't license the connect popup. `tool` is the pseudo
                # name LangGraph sometimes reports before resolution; treat
                # it as not-yet-real rather than consuming the "first" slot.
                if tool_name not in ('request_integration_connect', 'tool'):
                    is_first_real_tool = not first_real_tool_seen
                    first_real_tool_seen = True
                    output_text = _tool_output_text(data.get('output')).lower()
                    if 'not connected' in output_text:
                        failed_providers = {
                            provider for provider, aliases in _PROVIDER_ALIASES.items()
                            if any(alias in output_text for alias in aliases)
                        }
                        if is_first_real_tool:
                            not_connected_providers = failed_providers
                        # Don't wait for the model to ask: a "not connected" answer
                        # is reason enough, and the model may never get another turn
                        # (rate limit, crash) or may just keep retrying the dead
                        # tool. Same legitimacy rule as the gate: the first real
                        # tool of the turn, or a provider the user named (so
                        # "check slack and gmail" still reaches the second one).
                        for provider in sorted(failed_providers):
                            if provider in emitted_connect_providers:
                                continue
                            if not (is_first_real_tool or _mentions_provider(request.message, provider)):
                                continue
                            emitted_connect_providers.add(provider)
                            yield _create_sse_event(
                                'integration_connect_requested', {'provider': provider},
                            )
                if tool_name in PROPOSAL_TOOL_NAMES:
                    audit_id = _parse_proposal_payload(data.get('output'))
                    if audit_id is not None:
                        pending_audit_ids.append(audit_id)
                elif tool_name == 'request_integration_connect':
                    provider = _parse_integration_connect_payload(data.get('output'))
                    if provider is not None and not _is_legitimate_connect_request(
                        provider=provider,
                        user_message=request.message,
                        not_connected_providers=not_connected_providers,
                    ):
                        log.warning(
                            'Suppressed speculative request_integration_connect(%s) '
                            'in stream: not user-requested and no matching "not '
                            'connected" tool result this turn', provider,
                        )
                        suppressed_connect_providers.append(provider)
                        provider = None
                    if provider is not None and provider not in emitted_connect_providers:
                        emitted_connect_providers.add(provider)
                        yield _create_sse_event(
                            'integration_connect_requested', {'provider': provider},
                        )

    if stream_error and not full_response:
        full_response = stream_error

    if suppressed_connect_providers:
        # Same issue as the lazy-placeholder correction below, same fix
        # shape: the model's own already-streamed text has no idea its
        # request_integration_connect call got suppressed and may well
        # claim it opened a popup that never fires (see
        # _build_connect_suppression_note). Can't un-stream what's
        # already shown, so append a correction token instead.
        note = _build_connect_suppression_note(suppressed_connect_providers)
        full_response += note
        yield _create_sse_event('token', {'content': note})

    if _looks_like_lazy_placeholder(full_response):
        # Can't retroactively un-stream tokens the user already saw, so
        # unlike the non-streaming endpoint this can't replace the bad
        # text -- it appends a correction to the same ongoing stream
        # instead (same turn, immediately after). Deliberately lighter
        # than the main loop above: relays tokens/tool events so the
        # correction is visible and any resulting proposal still reaches
        # the user, but skips the not-connected/integration-connect
        # bookkeeping, since this pass exists for data-retrieval
        # mistakes, not connection flows.
        log.warning(
            'Detected a lazy placeholder in the streamed response; appending '
            'a correction: %r', full_response[:200],
        )
        retry_history = history + [
            AIMessage(content=full_response),
            HumanMessage(content=_PLACEHOLDER_CORRECTION_NUDGE),
        ]
        try:
            with use_agent_context(agent_ctx):
                async for event in orchestrator.astream_events(
                    {'messages': retry_history}, version='v2'
                ):
                    kind = event.get('event')
                    data = event.get('data', {})
                    if kind == 'on_chat_model_stream':
                        full_response, sse_event = _handle_token_event(
                            data.get('chunk'), full_response
                        )
                        if sse_event:
                            yield sse_event
                    elif kind == 'on_tool_start':
                        tool_info = _create_tool_info(event, data)
                        tool_calls_info.append(tool_info)
                        yield _create_sse_event('tool_start', tool_info)
                    elif kind == 'on_tool_end':
                        sse_event = _handle_tool_end_event(event, data, tool_calls_info)
                        if sse_event:
                            yield sse_event
                        tool_name = _extract_tool_name(event, data)
                        if tool_name in PROPOSAL_TOOL_NAMES:
                            audit_id = _parse_proposal_payload(data.get('output'))
                            if audit_id is not None:
                                pending_audit_ids.append(audit_id)
        except Exception:
            log.exception(
                'Correction pass after lazy-placeholder detection failed; '
                'leaving the original streamed response as-is'
            )

    async with session_factory() as db:
        await messages_repo.add(
            db,
            session_id=session_row.id,
            role='assistant',
            content=full_response,
            tool_calls=tool_calls_info or None,
        )
        # Re-attach and touch so `updated_at` moves.
        refreshed = await sessions_repo.get_for_user(
            db,
            session_id=session_row.id,
            user_id=user.user_id,
        )
        if refreshed is not None:
            await sessions_repo.touch(db, session_row=refreshed)
        confirmations = await _load_confirmation_envelopes(
            db, audit_ids=pending_audit_ids, user_id=user.user_id,
        )
    for envelope in confirmations:
        yield _create_sse_event(
            'confirmation_required',
            json.loads(envelope.model_dump_json()),
        )
    yield _create_sse_event('complete', {'session_id': str(session_row.id)})


@router.post('/stream', dependencies=[Depends(rate_limit('chat', 30, 60))])
async def stream_message(
    request: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
    orchestrator=Depends(get_orchestrator),
):
    """Stream a response via SSE. Persists history to DB at start and end."""
    generator = _create_stream_generator(request, user, orchestrator)
    return EventSourceResponse(
        generator,
        ping=15,
        ping_message_factory=lambda: _create_sse_event('ping', {'status': 'alive'}),
    )
