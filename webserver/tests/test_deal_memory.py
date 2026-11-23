"""Tests for the Deal Memory feature -- found via live testing to have
zero prior test coverage and a severe, foundational bug: every function
hardcoded a literal `'default'` user slot instead of the real
authenticated user, so `available_sources()` always returned an empty
list and every fetch (manual refresh, the in-chat refresh_deal_memory
tool, and the automatic first-message build) silently did nothing for
any real user. Confirmed live: both real deals in this environment had
empty data_sources and memory_updated_at=None since creation.

Also covers two follow-up improvements made after finding the root
cause: hiding genuinely-empty-but-not-erroring sources from the output
(noise reduction, never by skipping a query -- only by filtering after
the fact, so nothing is ever permanently blinded), and auto-populating
a new deal's data_sources from whatever the user has connected instead
of requiring an upfront manual pick.
"""

from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

from auth.supabase import CurrentUser
from database.models import Lead
from models import DealCreate
from routers.deals import create_deal
from services import deal_memory
from services.lead_conversion import convert_lead_to_deal


class TestAvailableSourcesUsesTheRealUserId:
    def test_passes_the_given_user_id_to_every_auth_manager(self):
        with (
            patch("services.deal_memory.hubspot_auth_manager.is_authenticated", return_value=True) as hs,
            patch("services.deal_memory.salesforce_auth_manager.is_authenticated", return_value=True) as sf,
            patch("services.deal_memory.google_auth_manager.is_authenticated", return_value=True) as gm,
            patch("services.deal_memory.slack_auth_manager.is_authenticated", return_value=True) as sl,
        ):
            result = deal_memory.available_sources("real-user-123")
        hs.assert_called_once_with("real-user-123")
        sf.assert_called_once_with("real-user-123")
        gm.assert_called_once_with("gmail", "real-user-123")
        sl.assert_called_once_with("real-user-123")
        assert set(result) == {"hubspot", "salesforce", "gmail", "slack"}

    def test_returns_empty_when_nothing_connected_for_this_user(self):
        with (
            patch("services.deal_memory.hubspot_auth_manager.is_authenticated", return_value=False),
            patch("services.deal_memory.salesforce_auth_manager.is_authenticated", return_value=False),
            patch("services.deal_memory.google_auth_manager.is_authenticated", return_value=False),
            patch("services.deal_memory.slack_auth_manager.is_authenticated", return_value=False),
        ):
            assert deal_memory.available_sources("some-user") == []


class TestIsEmptyResult:
    def test_all_empty_lists_is_empty(self):
        assert deal_memory._is_empty_result({"companies": [], "deals": [], "contacts": []}) is True

    def test_zero_total_with_empty_list_is_empty(self):
        assert deal_memory._is_empty_result({"mentions": [], "total": 0}) is True

    def test_any_non_empty_list_is_not_empty(self):
        assert deal_memory._is_empty_result({"accounts": [{"id": "1"}], "opportunities": []}) is False

    def test_error_is_never_treated_as_empty(self):
        """An error is actionable (expired token, rate limit) and must
        always surface, not be hidden as if it were just 'no signal'."""
        assert deal_memory._is_empty_result({"error": "timeout"}) is False

    def test_raw_fallback_is_never_treated_as_empty(self):
        assert deal_memory._is_empty_result({"raw": "unparseable"}) is False

    def test_empty_dict_is_empty(self):
        assert deal_memory._is_empty_result({}) is True


class TestFetchGmailDistinguishesNoResultsFromRealErrors:
    """gmail_search_emails returns a plain (non-JSON) string for BOTH its
    "nothing found" case and real errors. Conflating both into the
    unconditionally-kept `raw` bucket would mean Gmail's most common
    outcome (no matching emails) could never be hidden as empty -- found
    live: a real company search showed a visible but meaningless
    '{"raw": "No emails found matching query: X"}' entry."""

    async def test_no_emails_found_becomes_a_normal_empty_result(self):
        fake_tool = MagicMock()
        fake_tool.invoke.return_value = "No emails found matching query: Acme"
        with patch("integrations.gmail.tools.gmail_search_emails", fake_tool):
            data = await deal_memory._fetch_gmail("u1", "Acme")
        assert data == {"total_results": 0, "emails": []}
        assert deal_memory._is_empty_result(data) is True

    async def test_a_real_error_string_stays_visible(self):
        fake_tool = MagicMock()
        fake_tool.invoke.return_value = (
            "Error: Gmail not connected. Please connect your Gmail account first."
        )
        with patch("integrations.gmail.tools.gmail_search_emails", fake_tool):
            data = await deal_memory._fetch_gmail("u1", "Acme")
        assert "error" in data
        assert deal_memory._is_empty_result(data) is False


class TestBuildMemoryHidesEmptySourcesButNeverSkipsQueryingThem:
    async def test_empty_sources_are_dropped_from_the_result(self):
        async def fake_safe_fetch(source, user_id, company_name):
            data = {"hubspot": {"companies": [], "deals": [], "contacts": []}}.get(
                source, {"accounts": [{"id": "1"}], "opportunities": []}
            )
            return deal_memory.SourceResult(source=source, data=data)

        with patch("services.deal_memory._safe_fetch", side_effect=fake_safe_fetch):
            memory = await deal_memory.build_memory(
                user_id="u1", data_sources=["hubspot", "salesforce"], company_name="Acme",
            )
        assert "hubspot" not in memory
        assert "salesforce" in memory

    async def test_every_requested_source_is_still_queried_even_if_it_will_be_hidden(self):
        """The whole point: never skip a query based on expected emptiness
        -- only filter the output after the fact, so a source that starts
        mattering later is never permanently blind."""
        calls = []

        async def fake_safe_fetch(source, user_id, company_name):
            calls.append(source)
            return deal_memory.SourceResult(source=source, data={})

        with patch("services.deal_memory._safe_fetch", side_effect=fake_safe_fetch):
            memory = await deal_memory.build_memory(
                user_id="u1", data_sources=["hubspot", "salesforce", "slack"], company_name="Acme",
            )
        assert set(calls) == {"hubspot", "salesforce", "slack"}
        assert memory == {}

    async def test_errors_survive_the_filter(self):
        async def fake_safe_fetch(source, user_id, company_name):
            return deal_memory.SourceResult(source=source, data={"error": "rate limited"})

        with patch("services.deal_memory._safe_fetch", side_effect=fake_safe_fetch):
            memory = await deal_memory.build_memory(
                user_id="u1", data_sources=["hubspot"], company_name="Acme",
            )
        assert memory == {"hubspot": {"error": "rate limited"}}


class TestConvertLeadToDealAutoPopulatesSources:
    def _fake_lead(self, **overrides):
        defaults = dict(
            id=uuid4(), user_id=uuid4(), name="Jane Doe", company_name="Acme Corp",
            email="jane@acme.com", status="replied", deal_id=None,
        )
        defaults.update(overrides)
        lead = MagicMock(spec=Lead, **defaults)
        return lead

    async def test_inherits_available_sources_and_builds_initial_memory(self):
        lead = self._fake_lead()
        fake_deal = MagicMock(id=uuid4(), company_name="Acme Corp")
        db = AsyncMock()

        with (
            patch("services.lead_conversion.deal_memory_service.available_sources", return_value=["slack"]),
            patch("services.lead_conversion.deal_memory_service.build_memory", AsyncMock(return_value={"slack": {"mentions": [1]}})) as mock_build,
            patch("services.lead_conversion.deals_repo.create", AsyncMock(return_value=fake_deal)) as mock_create,
            patch("services.lead_conversion.deals_repo.set_memory", AsyncMock(return_value=fake_deal)) as mock_set_memory,
            patch("services.lead_conversion.leads_repo.convert_to_deal", AsyncMock()),
        ):
            await convert_lead_to_deal(db, lead=lead, user_id=uuid4())

        _, create_kwargs = mock_create.call_args
        assert create_kwargs["data_sources"] == ["slack"]
        mock_build.assert_awaited_once()
        mock_set_memory.assert_awaited_once()

    async def test_skips_memory_build_when_nothing_is_connected(self):
        lead = self._fake_lead()
        fake_deal = MagicMock(id=uuid4(), company_name="Acme Corp")
        db = AsyncMock()

        with (
            patch("services.lead_conversion.deal_memory_service.available_sources", return_value=[]),
            patch("services.lead_conversion.deal_memory_service.build_memory", AsyncMock()) as mock_build,
            patch("services.lead_conversion.deals_repo.create", AsyncMock(return_value=fake_deal)),
            patch("services.lead_conversion.deals_repo.set_memory", AsyncMock()) as mock_set_memory,
            patch("services.lead_conversion.leads_repo.convert_to_deal", AsyncMock()),
        ):
            await convert_lead_to_deal(db, lead=lead, user_id=uuid4())

        mock_build.assert_not_awaited()
        mock_set_memory.assert_not_awaited()


def _fake_deal(**overrides):
    # MagicMock(name=...) is special-cased (sets the mock's repr, not a
    # `.name` attribute) -- set it explicitly afterward instead.
    from datetime import datetime, timezone
    name = overrides.pop("name", "Acme deal")
    defaults = dict(
        id=uuid4(), user_id=uuid4(), company_name=None,
        external_crm=None, external_id=None, data_sources=[], memory=None,
        memory_updated_at=None, created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        my_role=None, owner_user_id=None, member_count=1,
    )
    defaults.update(overrides)
    deal = MagicMock(**defaults)
    deal.name = name
    return deal


class TestCreateDealAutoPopulatesSources:
    """The "New Project" form no longer asks for data sources at all --
    requiring an upfront pick was friction with no real benefit, since
    every connected source is queried regardless and an irrelevant one's
    empty result is now just hidden (see TestBuildMemoryHidesEmptySources
    above)."""

    async def test_no_sources_given_defaults_to_everything_connected(self):
        user = CurrentUser(user_id=uuid4())
        payload = DealCreate(name="Acme deal")
        fake_deal = _fake_deal(company_name=None)
        db = AsyncMock()

        with (
            patch("routers.deals.deal_memory_service.available_sources", return_value=["hubspot", "slack"]),
            patch("routers.deals.deals_repo.create", AsyncMock(return_value=fake_deal)) as mock_create,
            patch("routers.deals.deal_memory_service.build_memory", AsyncMock()) as mock_build,
            patch("routers.deals.deals_repo.get_last_contacted_map", AsyncMock(return_value={})),
            patch("routers.deals.deals_repo.get_team_info", AsyncMock(return_value={})),
        ):
            await create_deal(payload, user=user, db=db)

        _, create_kwargs = mock_create.call_args
        assert create_kwargs["data_sources"] == ["hubspot", "slack"]
        # No company_name on this deal -- nothing to scope a memory build to.
        mock_build.assert_not_awaited()

    async def test_builds_initial_memory_when_company_name_is_known(self):
        user = CurrentUser(user_id=uuid4())
        payload = DealCreate(name="Acme deal", company_name="Acme Corp")
        fake_deal = _fake_deal(company_name="Acme Corp")
        db = AsyncMock()

        with (
            patch("routers.deals.deal_memory_service.available_sources", return_value=["hubspot"]),
            patch("routers.deals.deals_repo.create", AsyncMock(return_value=fake_deal)),
            patch("routers.deals.deal_memory_service.build_memory", AsyncMock(return_value={"hubspot": {"deals": [1]}})) as mock_build,
            patch("routers.deals.deals_repo.set_memory", AsyncMock(return_value=fake_deal)),
            patch("routers.deals.deals_repo.get_last_contacted_map", AsyncMock(return_value={})),
            patch("routers.deals.deals_repo.get_team_info", AsyncMock(return_value={})),
        ):
            await create_deal(payload, user=user, db=db)

        mock_build.assert_awaited_once()

    async def test_explicit_sources_are_still_honored_and_validated(self):
        user = CurrentUser(user_id=uuid4())
        payload = DealCreate(name="Acme deal", data_sources=["hubspot"])
        fake_deal = _fake_deal(company_name=None)
        db = AsyncMock()

        with (
            patch("routers.deals.deal_memory_service.available_sources", return_value=["hubspot", "slack"]),
            patch("routers.deals.deals_repo.create", AsyncMock(return_value=fake_deal)) as mock_create,
            patch("routers.deals.deals_repo.get_last_contacted_map", AsyncMock(return_value={})),
            patch("routers.deals.deals_repo.get_team_info", AsyncMock(return_value={})),
        ):
            await create_deal(payload, user=user, db=db)

        _, create_kwargs = mock_create.call_args
        assert create_kwargs["data_sources"] == ["hubspot"]


class TestFetchHubspotAnnotatesClosedOutcome:
    """Found while investigating "is a deal we wanted to close already
    closed in the CRM": HubSpot's `dealstage` is a bare, portal-customizable
    id/label with no universal "this means closed" marker on the deal
    object itself -- only the pipeline's stage metadata
    (`metadata.isClosed` / probability) knows that. Confirmed live against
    the real connected HubSpot portal: a deal with `stage='closedwon'` and
    a sibling pipeline stage list proves the resolution is correct before
    any UI/alerting is built on top of it.
    """

    @staticmethod
    def _fake_deal(stage: str):
        d = MagicMock()
        d.stage = stage
        d.model_dump.return_value = {"id": "1", "name": "Acme deal", "stage": stage}
        return d

    async def test_closed_won_stage_is_flagged_as_closed_and_won(self):
        fake_service = MagicMock()
        fake_service.search_companies = AsyncMock(return_value=([], 0))
        fake_service.search_deals = AsyncMock(return_value=([self._fake_deal("closedwon")], 1))
        fake_service.search_contacts = AsyncMock(return_value=([], 0))
        fake_service.get_stage_outcome_map = AsyncMock(return_value={
            "closedwon": {"is_closed": True, "is_won": True, "stage_label": "Closed Won"},
            "appointmentscheduled": {"is_closed": False, "is_won": False, "stage_label": "Appointment Scheduled"},
        })

        with patch("services.deal_memory.get_hubspot_service", return_value=fake_service):
            result = await deal_memory._fetch_hubspot("user-1", "Acme")

        [deal] = result["deals"]
        assert deal["is_closed"] is True
        assert deal["is_won"] is True
        assert deal["stage_label"] == "Closed Won"

    async def test_open_stage_is_flagged_as_not_closed(self):
        fake_service = MagicMock()
        fake_service.search_companies = AsyncMock(return_value=([], 0))
        fake_service.search_deals = AsyncMock(return_value=([self._fake_deal("appointmentscheduled")], 1))
        fake_service.search_contacts = AsyncMock(return_value=([], 0))
        fake_service.get_stage_outcome_map = AsyncMock(return_value={
            "closedwon": {"is_closed": True, "is_won": True, "stage_label": "Closed Won"},
            "appointmentscheduled": {"is_closed": False, "is_won": False, "stage_label": "Appointment Scheduled"},
        })

        with patch("services.deal_memory.get_hubspot_service", return_value=fake_service):
            result = await deal_memory._fetch_hubspot("user-1", "Acme")

        [deal] = result["deals"]
        assert deal["is_closed"] is False
        assert deal["is_won"] is False

    async def test_pipeline_lookup_failure_does_not_crash_the_fetch(self):
        """A stage-outcome lookup failure must degrade to unknown flags,
        never take down the whole deal fetch with it."""
        fake_service = MagicMock()
        fake_service.search_companies = AsyncMock(return_value=([], 0))
        fake_service.search_deals = AsyncMock(return_value=([self._fake_deal("closedwon")], 1))
        fake_service.search_contacts = AsyncMock(return_value=([], 0))
        fake_service.get_stage_outcome_map = AsyncMock(side_effect=RuntimeError("rate limited"))

        with patch("services.deal_memory.get_hubspot_service", return_value=fake_service):
            result = await deal_memory._fetch_hubspot("user-1", "Acme")

        [deal] = result["deals"]
        assert deal["is_closed"] is None
        assert deal["is_won"] is None
