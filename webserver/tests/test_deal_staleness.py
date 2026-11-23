"""Tests for services.deal_staleness -- proactive "this project has gone
quiet" Slack DMs.

Deliberately the one proactive channel that bypasses crm_proposals: a
direct DM from Clonett to the user who connected it is Clonett informing
its own user, not acting on their behalf towards anyone else, so there's
nothing to approve.
"""

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from services.deal_staleness import STALE_THRESHOLD_DAYS
from services.deal_staleness import check_and_notify_stale_deals


def _make_deal(*, user_id=None, stale_notified_at=None, name="Acme Corp deal"):
    deal = MagicMock(
        id=uuid4(), user_id=user_id or uuid4(),
        name=name, stale_notified_at=stale_notified_at,
    )
    return deal


def _now():
    return datetime.now(timezone.utc)


class TestCheckAndNotifyStaleDeals:
    async def test_no_deals_notifies_nobody(self):
        db = AsyncMock()
        with patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[])):
            count = await check_and_notify_stale_deals(db)
        assert count == 0

    async def test_fresh_deal_is_not_notified(self):
        deal = _make_deal()
        db = AsyncMock()
        with (
            patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_staleness.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch(
                "services.deal_staleness.deals_repo.get_last_contacted_map",
                AsyncMock(return_value={deal.id: _now() - timedelta(days=1)}),
            ),
            patch("services.deal_staleness._notify_user", AsyncMock()) as notify_mock,
        ):
            count = await check_and_notify_stale_deals(db)
        assert count == 0
        notify_mock.assert_not_called()

    async def test_stale_deal_with_slack_connected_sends_one_notification(self):
        deal = _make_deal()
        db = AsyncMock()
        with (
            patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_staleness.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch(
                "services.deal_staleness.deals_repo.get_last_contacted_map",
                AsyncMock(return_value={deal.id: _now() - timedelta(days=STALE_THRESHOLD_DAYS + 1)}),
            ),
            patch("services.deal_staleness._notify_user", AsyncMock(return_value=True)) as notify_mock,
            patch("services.deal_staleness.deals_repo.mark_stale_notified", AsyncMock()) as mark_mock,
        ):
            count = await check_and_notify_stale_deals(db)
        assert count == 1
        notify_mock.assert_awaited_once()
        mark_mock.assert_awaited_once()

    async def test_already_notified_for_this_quiet_period_is_skipped(self):
        contacted_at = _now() - timedelta(days=STALE_THRESHOLD_DAYS + 1)
        deal = _make_deal(stale_notified_at=contacted_at + timedelta(hours=1))
        db = AsyncMock()
        with (
            patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_staleness.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch(
                "services.deal_staleness.deals_repo.get_last_contacted_map",
                AsyncMock(return_value={deal.id: contacted_at}),
            ),
            patch("services.deal_staleness._notify_user", AsyncMock()) as notify_mock,
        ):
            count = await check_and_notify_stale_deals(db)
        assert count == 0
        notify_mock.assert_not_called()

    async def test_fresh_contact_after_a_prior_notification_rearms_the_check(self):
        """A deal notified once, then talked about again, then gone quiet
        again -- must be re-flagged, not silently skipped forever."""
        old_contact = _now() - timedelta(days=30)
        new_contact = _now() - timedelta(days=STALE_THRESHOLD_DAYS + 1)
        deal = _make_deal(stale_notified_at=old_contact + timedelta(hours=1))
        db = AsyncMock()
        with (
            patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_staleness.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch(
                "services.deal_staleness.deals_repo.get_last_contacted_map",
                AsyncMock(return_value={deal.id: new_contact}),
            ),
            patch("services.deal_staleness._notify_user", AsyncMock(return_value=True)) as notify_mock,
            patch("services.deal_staleness.deals_repo.mark_stale_notified", AsyncMock()),
        ):
            count = await check_and_notify_stale_deals(db)
        assert count == 1
        notify_mock.assert_awaited_once()

    async def test_slack_not_connected_does_not_mark_as_notified(self):
        """_notify_user returning False means nothing was actually
        delivered -- must not be recorded as notified, or a later Slack
        connection would never get the (now quite overdue) heads-up."""
        deal = _make_deal()
        db = AsyncMock()
        with (
            patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_staleness.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch(
                "services.deal_staleness.deals_repo.get_last_contacted_map",
                AsyncMock(return_value={deal.id: _now() - timedelta(days=STALE_THRESHOLD_DAYS + 1)}),
            ),
            patch("services.deal_staleness._notify_user", AsyncMock(return_value=False)),
            patch("services.deal_staleness.deals_repo.mark_stale_notified", AsyncMock()) as mark_mock,
        ):
            count = await check_and_notify_stale_deals(db)
        assert count == 0
        mark_mock.assert_not_called()

    async def test_one_users_notify_failure_does_not_block_another_users(self):
        user_a, user_b = uuid4(), uuid4()
        contacted = _now() - timedelta(days=STALE_THRESHOLD_DAYS + 1)
        deal_a = _make_deal(user_id=user_a)
        deal_b = _make_deal(user_id=user_b)

        async def fake_notify(*, user_id, stale_deals, now):
            if user_id == user_a:
                raise RuntimeError("Slack API blew up")
            return True

        db = AsyncMock()
        with (
            patch("services.deal_staleness.deals_repo.list_all", AsyncMock(return_value=[deal_a, deal_b])),
            patch("services.deal_staleness.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch(
                "services.deal_staleness.deals_repo.get_last_contacted_map",
                AsyncMock(side_effect=lambda db, deals: {d.id: contacted for d in deals}),
            ),
            patch("services.deal_staleness._notify_user", side_effect=fake_notify),
            patch("services.deal_staleness.deals_repo.mark_stale_notified", AsyncMock()),
        ):
            count = await check_and_notify_stale_deals(db)
        assert count == 1  # only user_b's deal


class TestNotifyUser:
    async def test_no_slack_connected_returns_false(self):
        from services.deal_staleness import _notify_user

        with patch("services.deal_staleness.slack_auth_manager.is_authenticated", return_value=False):
            result = await _notify_user(user_id=uuid4(), stale_deals=[], now=_now())
        assert result is False

    async def test_sends_one_message_listing_every_stale_deal(self):
        from services.deal_staleness import _notify_user

        deal1 = _make_deal(name="Acme Corp")
        deal2 = _make_deal(name="Globex Inc")
        contacted = _now() - timedelta(days=10)
        fake_creds = MagicMock(authed_user={"id": "U0ABE6P4ZK4"})
        fake_service = MagicMock()
        fake_service.send_message = AsyncMock()

        with (
            patch("services.deal_staleness.slack_auth_manager.is_authenticated", return_value=True),
            patch("services.deal_staleness.slack_auth_manager.get_credentials", return_value=fake_creds),
            patch("services.deal_staleness.get_slack_service", return_value=fake_service),
        ):
            result = await _notify_user(
                user_id=uuid4(), stale_deals=[(deal1, contacted), (deal2, contacted)], now=_now(),
            )

        assert result is True
        fake_service.send_message.assert_awaited_once()
        _, kwargs = fake_service.send_message.call_args
        assert kwargs["channel"] == "U0ABE6P4ZK4"
        assert "Acme Corp" in kwargs["text"]
        assert "Globex Inc" in kwargs["text"]

    async def test_missing_authed_user_id_returns_false(self):
        from services.deal_staleness import _notify_user

        fake_creds = MagicMock(authed_user={})
        with (
            patch("services.deal_staleness.slack_auth_manager.is_authenticated", return_value=True),
            patch("services.deal_staleness.slack_auth_manager.get_credentials", return_value=fake_creds),
        ):
            result = await _notify_user(user_id=uuid4(), stale_deals=[], now=_now())
        assert result is False
