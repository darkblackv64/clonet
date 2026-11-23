"""Tests for services.deal_closed_alert -- proactive "this project already
looks closed in the CRM" Slack DMs.

Same authorization reasoning as deal_staleness: a direct DM from Clonett to
the user who connected it is Clonett informing its own user, not acting on
their behalf towards anyone else, so it bypasses crm_proposals.
"""

from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from services.deal_closed_alert import ClosedRecord
from services.deal_closed_alert import _fetch_closed_records
from services.deal_closed_alert import check_and_notify_closed_deals


def _make_deal(
    *, user_id=None, company_name="Acme Corp", data_sources=None,
    closed_notified_ids=None, name="Acme Corp deal",
):
    deal = MagicMock(
        id=uuid4(), user_id=user_id or uuid4(),
        company_name=company_name,
        data_sources=data_sources if data_sources is not None else ["hubspot"],
        closed_notified_ids=closed_notified_ids or [],
    )
    # `name` is a reserved MagicMock constructor kwarg (sets the mock's own
    # repr name, not a `.name` attribute) -- must be assigned after
    # construction, same gotcha as elsewhere in this test suite.
    deal.name = name
    return deal


class _FakeSourceResult:
    def __init__(self, data):
        self.data = data


class TestFetchClosedRecords:
    async def test_no_company_name_returns_nothing(self):
        deal = _make_deal(company_name=None)
        records = await _fetch_closed_records("u1", deal)
        assert records == []

    async def test_sources_outside_hubspot_salesforce_are_ignored(self):
        deal = _make_deal(data_sources=["gmail", "slack"])
        with patch("services.deal_closed_alert.deal_memory._safe_fetch") as mock_fetch:
            records = await _fetch_closed_records("u1", deal)
        mock_fetch.assert_not_called()
        assert records == []

    async def test_closed_hubspot_deals_are_returned_when_nothing_is_open(self):
        deal = _make_deal(data_sources=["hubspot"])
        fake_result = _FakeSourceResult({"deals": [
            {"id": "123", "name": "Acme - Case Mgmt", "is_closed": True, "is_won": True, "stage_label": "Closed Won"},
            {"id": "456", "name": "Acme - Upsell", "is_closed": True, "is_won": False, "stage_label": "Closed Lost"},
        ]})
        with patch("services.deal_closed_alert.deal_memory._safe_fetch", AsyncMock(return_value=fake_result)):
            records = await _fetch_closed_records("u1", deal)
        assert [r.external_id for r in records] == ["123", "456"]
        assert records[0] == ClosedRecord(
            source="hubspot", external_id="123", name="Acme - Case Mgmt",
            stage_label="Closed Won", is_won=True,
        )

    async def test_a_closed_deal_next_to_an_open_one_is_not_announced(self):
        """Found with a real HubSpot portal: companies have history (old deals won or lost) next to a
        live deal. Announcing every closed record would spam people about projects still being worked."""
        deal = _make_deal(data_sources=["hubspot"])
        fake_result = _FakeSourceResult({"deals": [
            {"id": "123", "name": "Acme - Case Mgmt", "is_closed": True, "is_won": True, "stage_label": "Closed Won"},
            {"id": "456", "name": "Acme - Upsell", "is_closed": False, "is_won": False, "stage_label": "Qualified"},
        ]})
        with patch("services.deal_closed_alert.deal_memory._safe_fetch", AsyncMock(return_value=fake_result)):
            assert await _fetch_closed_records("u1", deal) == []

    async def test_an_open_deal_in_either_crm_keeps_the_project_quiet(self):
        deal = _make_deal(data_sources=["hubspot", "salesforce"])
        results = {"hubspot": _FakeSourceResult({"deals": [{"id": "1", "name": "H", "is_closed": True, "is_won": True}]}),
                   "salesforce": _FakeSourceResult({"opportunities": [{"id": "2", "name": "S", "is_closed": False}]})}
        with patch("services.deal_closed_alert.deal_memory._safe_fetch", AsyncMock(side_effect=lambda src, u, c: results[src])):
            assert await _fetch_closed_records("u1", deal) == []

    async def test_closed_salesforce_opportunity_is_returned(self):
        deal = _make_deal(data_sources=["salesforce"])
        fake_result = _FakeSourceResult({"opportunities": [
            {"id": "006xyz", "name": "Acme Opp", "is_closed": True, "is_won": False, "stage_name": "Closed Lost"},
        ]})
        with patch("services.deal_closed_alert.deal_memory._safe_fetch", AsyncMock(return_value=fake_result)):
            records = await _fetch_closed_records("u1", deal)
        assert records == [ClosedRecord(
            source="salesforce", external_id="006xyz", name="Acme Opp",
            stage_label="Closed Lost", is_won=False,
        )]

    async def test_source_error_is_skipped_not_raised(self):
        deal = _make_deal(data_sources=["hubspot"])
        fake_result = _FakeSourceResult({"error": "HubSpot not connected"})
        with patch("services.deal_closed_alert.deal_memory._safe_fetch", AsyncMock(return_value=fake_result)):
            records = await _fetch_closed_records("u1", deal)
        assert records == []


class TestCheckAndNotifyClosedDeals:
    async def test_alert_goes_to_current_owner_and_uses_their_credentials(self):
        creator, owner = uuid4(), uuid4()
        deal = _make_deal()
        deal.user_id = creator
        record = ClosedRecord(source="hubspot", external_id="9", name="Acme deal", stage_label="Closed Won", is_won=True)
        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={deal.id: owner})),
            patch("services.deal_closed_alert._fetch_closed_records", AsyncMock(return_value=[record])) as fetch_mock,
            patch("services.deal_closed_alert._notify_user", AsyncMock(return_value=True)) as notify_mock,
            patch("services.deal_closed_alert.deals_repo.mark_closed_notified", AsyncMock()),
        ):
            await check_and_notify_closed_deals(db)
        assert fetch_mock.call_args.args[0] == str(owner)
        assert notify_mock.call_args.kwargs["user_id"] == owner

    async def test_no_deals_notifies_nobody(self):
        db = AsyncMock()
        with patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[])):
            count = await check_and_notify_closed_deals(db)
        assert count == 0

    async def test_deal_with_no_crm_sources_is_skipped_entirely(self):
        deal = _make_deal(data_sources=["gmail"])
        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch("services.deal_closed_alert._fetch_closed_records") as fetch_mock,
        ):
            count = await check_and_notify_closed_deals(db)
        assert count == 0
        fetch_mock.assert_not_called()

    async def test_newly_closed_record_triggers_one_notification(self):
        deal = _make_deal()
        record = ClosedRecord(source="hubspot", external_id="123", name="Acme deal", stage_label="Closed Won", is_won=True)
        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch("services.deal_closed_alert._fetch_closed_records", AsyncMock(return_value=[record])),
            patch("services.deal_closed_alert._notify_user", AsyncMock(return_value=True)) as notify_mock,
            patch("services.deal_closed_alert.deals_repo.mark_closed_notified", AsyncMock()) as mark_mock,
        ):
            count = await check_and_notify_closed_deals(db)
        assert count == 1
        notify_mock.assert_awaited_once()
        mark_mock.assert_awaited_once_with(db, deal=deal, record_ids=["123"])

    async def test_already_notified_record_is_not_re_announced(self):
        deal = _make_deal(closed_notified_ids=["123"])
        record = ClosedRecord(source="hubspot", external_id="123", name="Acme deal", stage_label="Closed Won", is_won=True)
        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch("services.deal_closed_alert._fetch_closed_records", AsyncMock(return_value=[record])),
            patch("services.deal_closed_alert._notify_user", AsyncMock()) as notify_mock,
        ):
            count = await check_and_notify_closed_deals(db)
        assert count == 0
        notify_mock.assert_not_called()

    async def test_a_new_closed_record_on_the_same_deal_is_still_announced(self):
        """A deal already notified about one closed record must still get
        flagged when a SECOND, different record under it closes later."""
        deal = _make_deal(closed_notified_ids=["123"])
        old_record = ClosedRecord(source="hubspot", external_id="123", name="Acme deal", stage_label="Closed Won", is_won=True)
        new_record = ClosedRecord(source="hubspot", external_id="789", name="Acme upsell", stage_label="Closed Won", is_won=True)
        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch("services.deal_closed_alert._fetch_closed_records", AsyncMock(return_value=[old_record, new_record])),
            patch("services.deal_closed_alert._notify_user", AsyncMock(return_value=True)) as notify_mock,
            patch("services.deal_closed_alert.deals_repo.mark_closed_notified", AsyncMock()) as mark_mock,
        ):
            count = await check_and_notify_closed_deals(db)
        assert count == 1
        notify_mock.assert_awaited_once()
        mark_mock.assert_awaited_once_with(db, deal=deal, record_ids=["789"])

    async def test_slack_not_connected_does_not_mark_as_notified(self):
        deal = _make_deal()
        record = ClosedRecord(source="hubspot", external_id="123", name="Acme deal", stage_label="Closed Won", is_won=True)
        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch("services.deal_closed_alert._fetch_closed_records", AsyncMock(return_value=[record])),
            patch("services.deal_closed_alert._notify_user", AsyncMock(return_value=False)),
            patch("services.deal_closed_alert.deals_repo.mark_closed_notified", AsyncMock()) as mark_mock,
        ):
            count = await check_and_notify_closed_deals(db)
        assert count == 0
        mark_mock.assert_not_called()

    async def test_fetch_failure_for_one_deal_does_not_block_another(self):
        deal_a = _make_deal(name="Deal A")
        deal_b = _make_deal(name="Deal B")
        record = ClosedRecord(source="hubspot", external_id="999", name="Deal B record", stage_label="Closed Won", is_won=True)

        async def fake_fetch(user_id, deal):
            if deal.name == "Deal A":
                raise RuntimeError("HubSpot timed out")
            return [record]

        db = AsyncMock()
        with (
            patch("services.deal_closed_alert.deals_repo.list_all", AsyncMock(return_value=[deal_a, deal_b])),
            patch("services.deal_closed_alert.deal_team_repo.owner_map", AsyncMock(return_value={})),
            patch("services.deal_closed_alert._fetch_closed_records", side_effect=fake_fetch),
            patch("services.deal_closed_alert._notify_user", AsyncMock(return_value=True)),
            patch("services.deal_closed_alert.deals_repo.mark_closed_notified", AsyncMock()),
        ):
            count = await check_and_notify_closed_deals(db)
        assert count == 1


class TestNotifyUser:
    async def test_no_slack_connected_returns_false(self):
        from services.deal_closed_alert import _notify_user

        with patch("services.deal_closed_alert.slack_auth_manager.is_authenticated", return_value=False):
            result = await _notify_user(user_id=uuid4(), closed_deals=[])
        assert result is False

    async def test_sends_one_message_listing_every_closed_record(self):
        from services.deal_closed_alert import _notify_user

        deal = _make_deal(name="Acme Corp deal")
        record_won = ClosedRecord(source="hubspot", external_id="1", name="Acme - Case Mgmt", stage_label="Closed Won", is_won=True)
        record_lost = ClosedRecord(source="salesforce", external_id="2", name="Acme Opp", stage_label="Closed Lost", is_won=False)
        fake_creds = MagicMock(authed_user={"id": "U0ABE6P4ZK4"})
        fake_service = MagicMock()
        fake_service.send_message = AsyncMock()

        with (
            patch("services.deal_closed_alert.slack_auth_manager.is_authenticated", return_value=True),
            patch("services.deal_closed_alert.slack_auth_manager.get_credentials", return_value=fake_creds),
            patch("services.deal_closed_alert.get_slack_service", return_value=fake_service),
        ):
            result = await _notify_user(user_id=uuid4(), closed_deals=[(deal, [record_won, record_lost])])

        assert result is True
        fake_service.send_message.assert_awaited_once()
        _, kwargs = fake_service.send_message.call_args
        assert kwargs["channel"] == "U0ABE6P4ZK4"
        assert "Acme Corp deal" in kwargs["text"]
        assert "Acme - Case Mgmt" in kwargs["text"]
        assert "Won" in kwargs["text"]
        assert "Acme Opp" in kwargs["text"]
        assert "Lost" in kwargs["text"]

    async def test_missing_authed_user_id_returns_false(self):
        from services.deal_closed_alert import _notify_user

        fake_creds = MagicMock(authed_user={})
        with (
            patch("services.deal_closed_alert.slack_auth_manager.is_authenticated", return_value=True),
            patch("services.deal_closed_alert.slack_auth_manager.get_credentials", return_value=fake_creds),
        ):
            result = await _notify_user(user_id=uuid4(), closed_deals=[])
        assert result is False
