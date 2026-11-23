"""Slack Socket Mode listener: lets a human @mention the bot in Slack and
get a real Clonett agent answer back -- no public URL needed at all, unlike
the Events API (a persistent WebSocket connection FROM this backend TO
Slack instead). Started once from `main.py`'s lifespan. Once a thread is
started with an @mention, plain follow-up replies in that same thread
keep the conversation going without re-mentioning the bot every turn
(see `_maybe_handle_thread_reply`).

Deliberately reuses `routers.chat.send_message` directly rather than
building any new agent/session/confirmation logic: it already resolves/
creates a `ChatSession`, invokes the orchestrator under the right
`AgentRequestContext`, includes the lazy-placeholder retry, persists
messages, and surfaces any pending CRM-write confirmation (which still
has to be confirmed in the Clonett web app -- there is no Slack-native
confirm button in this version, a stated limitation, not a gap).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from uuid import UUID

from slack_sdk.socket_mode.aiohttp import SocketModeClient
from slack_sdk.socket_mode.request import SocketModeRequest
from slack_sdk.socket_mode.response import SocketModeResponse
from slack_sdk.web.async_client import AsyncWebClient

from agents.orchestrator import create_orchestrator_agent
from auth.supabase import CurrentUser
from database.connection import get_session_factory
from integrations.slack.auth import slack_auth_manager
from integrations.slack.service import get_slack_service
from models import ChatRequest
from routers.chat import send_message

log = logging.getLogger(__name__)

_MENTION_PATTERN = re.compile(r'^\s*<@[A-Z0-9]+>\s*')
_MENTION_ANYWHERE_PATTERN = re.compile(r'<@[A-Z0-9]+>')

# (channel_id, thread_ts) -> Clonett session_id, for conversational
# continuity across a Slack thread. In-memory only -- resets on backend
# restart. Known MVP limitation: a thread's chat memory resets too after a
# restart (the agent can still re-derive context via its own CRM/backlog
# tools, it just loses turn-by-turn memory of that specific thread).
_THREAD_SESSIONS: dict[tuple[str, str], UUID] = {}

_orchestrator = None


def _get_orchestrator():
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = create_orchestrator_agent()
    return _orchestrator


def _is_the_connected_person(event: dict, user_id_str: str) -> bool:
    """True only when the Slack message was written by the person who connected
    Slack to Clonett. The bot answers with THAT person's tools (their mail,
    their CRM), so anyone else in the workspace must not be able to drive it:
    a teammate could otherwise ask it about the connector's private inbox and
    get the answer posted in the channel. Fails closed when the connecting
    person's Slack id is unknown."""
    creds = slack_auth_manager.get_credentials(user_id_str)
    connected = (creds.authed_user or {}).get('id') if creds else None
    return bool(connected) and event.get('user') == connected


_NOT_YOURS_REPLY = (
    "I'm connected to someone else's Clonett account, so I can only answer them here. "
    'Open Clonett to use your own assistant.'
)


async def _handle_app_mention(event: dict) -> None:
    """Resolve the Clonett user, run the real chat pipeline, reply in-thread."""
    if event.get('bot_id'):
        return  # defensive; app_mention shouldn't naturally self-trigger
    team_id = event.get('team')
    channel = event.get('channel')
    if not team_id or not channel:
        log.warning('app_mention event missing team or channel: %r', event)
        return

    user_id_str = slack_auth_manager.find_user_id_by_team(team_id)
    if user_id_str is None:
        log.warning(
            'Received an app_mention for Slack team %s with no connected '
            'Clonett user; dropping', team_id,
        )
        return

    thread_ts = event.get('thread_ts') or event.get('ts')
    if not _is_the_connected_person(event, user_id_str):
        log.info('Ignoring Slack message from someone other than the connected user (team %s)', team_id)
        if _MENTION_ANYWHERE_PATTERN.search(event.get('text', '')):
            try:
                await get_slack_service(user_id_str).send_message(
                    channel=channel, text=_NOT_YOURS_REPLY, thread_ts=thread_ts
                )
            except Exception:
                log.exception('Failed to post the not-yours notice for team %s', team_id)
        return
    text = _MENTION_PATTERN.sub('', event.get('text', ''), count=1).strip()
    if not text:
        text = "What's up?"

    session_key = (channel, thread_ts)
    session_id = _THREAD_SESSIONS.get(session_key)

    try:
        session_factory = get_session_factory()
        async with session_factory() as db:
            request = ChatRequest(message=text, session_id=session_id)
            user = CurrentUser(user_id=UUID(user_id_str))
            response = await send_message(
                request=request, user=user, db=db, orchestrator=_get_orchestrator(),
            )
        _THREAD_SESSIONS[session_key] = response.session_id
        reply_text = response.message
    except Exception:
        log.exception('Failed to handle Slack app_mention for team %s', team_id)
        reply_text = 'Something went wrong answering that -- please try again.'

    try:
        slack_service = get_slack_service(user_id_str)
        await slack_service.send_message(channel=channel, text=reply_text, thread_ts=thread_ts)
    except Exception:
        log.exception('Failed to post Slack reply for team %s', team_id)


async def _maybe_handle_thread_reply(event: dict) -> None:
    """A plain message (no @mention) inside a thread Clonett already
    started via an app_mention -- lets a human keep talking in the same
    thread without re-mentioning the bot every turn.

    Subscribing to `message.channels` delivers EVERY message in every
    channel the bot is in, not just replies to it, so this only acts when
    the message is a reply inside a thread already tracked in
    `_THREAD_SESSIONS` -- everything else (unrelated channel chatter) is
    ignored. Also skips anything that still contains an @mention: Slack
    fires a separate `app_mention` event for that same message, and
    `_handle_app_mention` already handles it -- processing it here too
    would double-reply.
    """
    if event.get('bot_id') or event.get('subtype'):
        return  # bot's own messages, edits, deletes, channel-join notices, etc.
    if _MENTION_ANYWHERE_PATTERN.search(event.get('text', '')):
        return
    channel = event.get('channel')
    thread_ts = event.get('thread_ts')
    if not channel or not thread_ts or (channel, thread_ts) not in _THREAD_SESSIONS:
        return
    await _handle_app_mention(event)


async def _process_request(client: SocketModeClient, req: SocketModeRequest) -> None:
    # Ack immediately -- Slack's socket-mode ack window is a few seconds,
    # far shorter than a real agent turn (can be 10-40s with tool calls),
    # so the actual work happens as a separate task after acking, never
    # blocking it.
    await client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
    if req.type != 'events_api':
        return
    event = req.payload.get('event', {})
    event_type = event.get('type')
    if event_type == 'app_mention':
        asyncio.create_task(_handle_app_mention(event))
    elif event_type == 'message':
        asyncio.create_task(_maybe_handle_thread_reply(event))


async def start() -> None:
    """Connect to Slack over Socket Mode and listen forever.

    No-op (logged, not fatal) if `SLACK_APP_TOKEN` isn't configured --
    Slack stays fully optional. Meant to be run as a background
    `asyncio.create_task` from the app's lifespan and cancelled on
    shutdown; `process_messages()` below loops until the task is cancelled.
    """
    app_token = os.getenv('SLACK_APP_TOKEN')
    if not app_token:
        log.info('SLACK_APP_TOKEN not set; Slack @mention listener disabled')
        return
    web_client = AsyncWebClient(token=app_token)
    client = SocketModeClient(app_token=app_token, web_client=web_client)
    client.socket_mode_request_listeners.append(_process_request)
    await client.connect()
    log.info('Slack Socket Mode listener connected')
    await client.process_messages()
