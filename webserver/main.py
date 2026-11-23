import asyncio
import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import CORS_CONFIG, PORT
from database.connection import get_session_factory
from integrations import credentials_store
from integrations.google import google_auth_manager
from integrations.hubspot import hubspot_auth_manager
from integrations.notion import notion_auth_manager
from integrations.salesforce import salesforce_auth_manager
from integrations.slack import slack_auth_manager
from integrations.slack import socket_mode as slack_socket_mode
from integrations.stripe import stripe_auth_manager
from routers import (
    admin,
    chat,
    crm_confirmations,
    deal_context,
    deal_team,
    deals,
    health,
    leads,
    org,
    sessions,
    voice,
)
from routers.integrations import (
    calendar,
    drive,
    gmail,
    hubspot,
    notion,
    salesforce,
    slack,
    stripe,
)
from services import deal_closed_alert, deal_staleness, lead_followups, lead_reply_sync
from services.job_lock import job_lock

logger = logging.getLogger(__name__)

REPLY_SYNC_INTERVAL_MINUTES = 15
LEAD_FOLLOWUP_CHECK_INTERVAL_MINUTES = 60
DEAL_STALENESS_CHECK_INTERVAL_MINUTES = 60
DEAL_CLOSED_CHECK_INTERVAL_MINUTES = 60


async def _run_reply_sync_job() -> None:
    """Background counterpart to the manual "Check for replies" button —

    same `sync_all_sent_leads` call, on a timer, so the backlog's "sent"
    leads get checked even when nobody's looking at the app. Never raises:
    a failed run just gets logged and tried again at the next interval.
    """
    async with job_lock('reply_sync') as acquired:
        if not acquired:
            return
        session_factory = get_session_factory()
        async with session_factory() as db:
            try:
                updated = await lead_reply_sync.sync_all_sent_leads(db)
                if updated:
                    logger.info('Background reply sync: %s lead(s) had new replies', updated)
            except Exception:
                logger.exception('Background reply sync failed')


async def _run_lead_followup_job() -> None:
    """Draft follow-ups (pending human approval) for sent leads that went
    quiet -- see services.lead_followups. Never raises, same resilience shape
    as the reply-sync job above.
    """
    async with job_lock('lead_followup') as acquired:
        if not acquired:
            return
        session_factory = get_session_factory()
        async with session_factory() as db:
            try:
                drafted = await lead_followups.propose_due_followups(db)
                if drafted:
                    logger.info('Lead follow-up job: drafted %s follow-up(s) for approval', drafted)
            except Exception:
                logger.exception('Lead follow-up job failed')


async def _run_deal_staleness_job() -> None:
    """Proactively DM users (via Slack) about projects that have gone
    quiet -- see services.deal_staleness for why this is the one
    proactive channel that doesn't go through the CRM write approval
    gate (it's Clonett informing its own user, not acting on their behalf
    towards anyone else). Never raises, same resilience shape as the
    reply-sync job above.
    """
    async with job_lock('deal_staleness') as acquired:
        if not acquired:
            return
        session_factory = get_session_factory()
        async with session_factory() as db:
            try:
                notified = await deal_staleness.check_and_notify_stale_deals(db)
                if notified:
                    logger.info('Deal staleness check: notified about %s deal(s)', notified)
            except Exception:
                logger.exception('Deal staleness check failed')


async def _run_deal_closed_alert_job() -> None:
    """Proactively DM users (via Slack) about Projects whose CRM record
    already shows Closed Won/Lost -- see services.deal_closed_alert for
    why this re-fetches live instead of trusting cached Deal Memory, and
    for why this is the one proactive channel that bypasses the CRM write
    approval gate (same reasoning as the staleness job above).
    """
    async with job_lock('deal_closed_alert') as acquired:
        if not acquired:
            return
        session_factory = get_session_factory()
        async with session_factory() as db:
            try:
                notified = await deal_closed_alert.check_and_notify_closed_deals(db)
                if notified:
                    logger.info('Deal closed-outcome check: notified about %s record(s)', notified)
            except Exception:
                logger.exception('Deal closed-outcome check failed')


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Warm every auth manager's in-memory cache from `integration_credentials`.

    After this runs, sync tool paths can resolve a user's credentials
    without touching the DB, which matters because they execute inside
    LangChain worker threads where blocking on the shared engine would
    deadlock. Any manager that fails to hydrate is logged and skipped —
    the rest still come up.
    """
    managers = [
        ('google', google_auth_manager),
        ('hubspot', hubspot_auth_manager),
        ('notion', notion_auth_manager),
        ('salesforce', salesforce_auth_manager),
        ('slack', slack_auth_manager),
        ('stripe', stripe_auth_manager),
    ]
    for name, manager in managers:
        try:
            await manager.hydrate_from_db()
        except Exception as exc:
            logger.warning('Failed to hydrate %s credentials: %s', name, exc)

    # Default `IntervalTrigger` behavior already waits one full interval
    # before the first run (no `next_run_time` override needed) — the app
    # doesn't hammer Gmail the instant it boots.
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _run_reply_sync_job,
        'interval',
        minutes=REPLY_SYNC_INTERVAL_MINUTES,
        id='reply_sync',
    )
    scheduler.add_job(
        _run_lead_followup_job,
        'interval',
        minutes=LEAD_FOLLOWUP_CHECK_INTERVAL_MINUTES,
        id='lead_followups',
    )
    scheduler.add_job(
        _run_deal_staleness_job,
        'interval',
        minutes=DEAL_STALENESS_CHECK_INTERVAL_MINUTES,
        id='deal_staleness_check',
    )
    scheduler.add_job(
        _run_deal_closed_alert_job,
        'interval',
        minutes=DEAL_CLOSED_CHECK_INTERVAL_MINUTES,
        id='deal_closed_alert_check',
    )
    scheduler.start()

    # `start()` itself no-ops (logged) if SLACK_APP_TOKEN isn't configured,
    # so Slack's @mention listener stays fully optional.
    slack_listener_task = asyncio.create_task(slack_socket_mode.start())
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)
        slack_listener_task.cancel()
        # Give any in-flight credential writes (e.g. an OAuth token refresh
        # mid-request) a chance to land before the loop closes -- see
        # `credentials_store.wait_for_pending`.
        await credentials_store.wait_for_pending()


app = FastAPI(
    title='Clonett OS',
    description='API for the orchestrator agent',
    version='1.1.2',
    lifespan=lifespan,
)

app.add_middleware(CORSMiddleware, **CORS_CONFIG)

app.include_router(health.router, prefix='/api/v1', tags=['health'])
app.include_router(sessions.router, prefix='/api/v1/chat', tags=['sessions'])
app.include_router(chat.router, prefix='/api/v1/chat', tags=['chat'])
app.include_router(deals.router, prefix='/api/v1', tags=['deals'])
app.include_router(deal_team.router, prefix='/api/v1', tags=['deals'])
app.include_router(deal_context.router, prefix='/api/v1', tags=['deals'])
app.include_router(leads.router, prefix='/api/v1', tags=['leads'])
app.include_router(org.router, prefix='/api/v1', tags=['org'])
app.include_router(admin.router, prefix='/api/v1', tags=['admin'])
app.include_router(crm_confirmations.router, prefix='/api/v1', tags=['crm_confirmations'])
app.include_router(voice.router, prefix='/api/v1/voice', tags=['voice'])
app.include_router(gmail.router, prefix='/api/v1', tags=['integrations'])
app.include_router(calendar.router, prefix='/api/v1', tags=['integrations'])
app.include_router(drive.router, prefix='/api/v1', tags=['integrations'])
app.include_router(hubspot.router, prefix='/api/v1', tags=['integrations'])
app.include_router(notion.router, prefix='/api/v1', tags=['integrations'])
app.include_router(salesforce.router, prefix='/api/v1', tags=['integrations'])
app.include_router(slack.router, prefix='/api/v1', tags=['integrations'])
app.include_router(stripe.router, prefix='/api/v1', tags=['integrations'])


if __name__ == '__main__':
    import uvicorn

    uvicorn.run(
        'main:app',
        host='0.0.0.0',
        port=PORT,
        reload=False,
        timeout_keep_alive=300,
    )
