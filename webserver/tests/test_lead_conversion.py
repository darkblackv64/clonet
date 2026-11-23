"""Tests for services.lead_conversion — Lead -> Deal conversion."""

from unittest.mock import AsyncMock
from unittest.mock import patch
from uuid import uuid4

import pytest

from database.models import Lead
from services.lead_conversion import LeadAlreadyConvertedError
from services.lead_conversion import LeadNotConvertibleError
from services.lead_conversion import _default_deal_name
from services.lead_conversion import convert_lead_to_deal


def _make_lead(*, status="ready", deal_id=None, company_name=None) -> Lead:
    return Lead(
        id=uuid4(),
        user_id=uuid4(),
        name="Maria Lopez",
        email="maria@acme.com",
        company_name=company_name,
        status=status,
        deal_id=deal_id,
    )


class TestDefaultDealName:
    def test_includes_company_when_present(self):
        lead = _make_lead(company_name="Acme Corp")
        assert _default_deal_name(lead) == "Maria Lopez @ Acme Corp"

    def test_falls_back_to_just_the_name(self):
        lead = _make_lead(company_name=None)
        assert _default_deal_name(lead) == "Maria Lopez"


class TestConvertLeadToDeal:
    async def test_raises_if_already_converted_by_status(self):
        lead = _make_lead(status="converted")
        with pytest.raises(LeadAlreadyConvertedError):
            await convert_lead_to_deal(AsyncMock(), lead=lead, user_id=uuid4())

    async def test_raises_if_already_has_a_linked_deal(self):
        lead = _make_lead(status="ready", deal_id=uuid4())
        with pytest.raises(LeadAlreadyConvertedError):
            await convert_lead_to_deal(AsyncMock(), lead=lead, user_id=uuid4())

    @pytest.mark.parametrize("status", ["invalid_email", "do_not_contact"])
    async def test_raises_for_terminal_non_convertible_statuses(self, status):
        lead = _make_lead(status=status)
        with pytest.raises(LeadNotConvertibleError):
            await convert_lead_to_deal(AsyncMock(), lead=lead, user_id=uuid4())

    async def test_happy_path_creates_deal_and_links_lead(self):
        lead = _make_lead(status="ready")
        user_id = uuid4()
        fake_deal = type("Deal", (), {"id": uuid4(), "name": _default_deal_name(lead)})()

        with (
            patch("services.lead_conversion.deals_repo.create", AsyncMock(return_value=fake_deal)) as create_deal,
            patch("services.lead_conversion.leads_repo.convert_to_deal", AsyncMock()) as link_lead,
        ):
            result = await convert_lead_to_deal(AsyncMock(), lead=lead, user_id=user_id)

        assert result is fake_deal
        create_deal.assert_awaited_once()
        _, create_kwargs = create_deal.call_args
        assert create_kwargs["user_id"] == user_id
        assert create_kwargs["name"] == "Maria Lopez"
        link_lead.assert_awaited_once()
        _, link_kwargs = link_lead.call_args
        assert link_kwargs["lead"] is lead
        assert link_kwargs["deal_id"] == fake_deal.id
