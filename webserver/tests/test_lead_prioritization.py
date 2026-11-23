"""Tests for services.lead_prioritization — the scoring heuristic."""

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from uuid import uuid4

import pytest

from database.models import Lead
from services.lead_prioritization import _ICP_FIT_BONUS
from services.lead_prioritization import _RESEARCH_BONUS
from services.lead_prioritization import score_lead

_NOW = datetime(2026, 1, 15, tzinfo=timezone.utc)


def _make_lead(*, days_old: float, company_name=None, research=None) -> Lead:
    return Lead(
        id=uuid4(),
        user_id=uuid4(),
        name="Test Lead",
        email="test@example.com",
        company_name=company_name,
        research=research,
        created_at=_NOW - timedelta(days=days_old),
    )


class TestScoreLead:
    def test_older_lead_scores_higher_than_newer_lead(self):
        old_lead = _make_lead(days_old=30)
        new_lead = _make_lead(days_old=1)
        assert score_lead(old_lead, now=_NOW) > score_lead(new_lead, now=_NOW)

    def test_company_name_adds_icp_fit_bonus(self):
        with_company = _make_lead(days_old=5, company_name="Acme Corp")
        without_company = _make_lead(days_old=5, company_name=None)
        assert score_lead(with_company, now=_NOW) - score_lead(without_company, now=_NOW) == _ICP_FIT_BONUS

    def test_completed_research_adds_research_bonus(self):
        with_research = _make_lead(days_old=5, research={"summary": "Series B fintech"})
        without_research = _make_lead(days_old=5, research=None)
        assert score_lead(with_research, now=_NOW) - score_lead(without_research, now=_NOW) == _RESEARCH_BONUS

    def test_research_without_summary_key_gets_no_bonus(self):
        lead = _make_lead(days_old=5, research={"error": "enrichment failed"})
        bare_lead = _make_lead(days_old=5, research=None)
        assert score_lead(lead, now=_NOW) == score_lead(bare_lead, now=_NOW)

    def test_naive_datetime_created_at_is_treated_as_utc(self):
        # created_at loaded from the DB can come back tz-naive -- must not raise.
        lead = _make_lead(days_old=2)
        lead.created_at = lead.created_at.replace(tzinfo=None)
        assert score_lead(lead, now=_NOW) == pytest.approx(2.0, abs=0.01)

    def test_score_never_negative_for_brand_new_lead(self):
        lead = _make_lead(days_old=0)
        assert score_lead(lead, now=_NOW) >= 0.0
