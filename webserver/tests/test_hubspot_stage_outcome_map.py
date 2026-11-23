"""Tests for HubSpotService.get_stage_outcome_map.

HubSpot's `dealstage` property is a bare, portal-customizable id/label with
no built-in "this means closed" flag on the deal object itself -- that only
lives on the pipeline's stage metadata (`metadata.isClosed`, and
probability 1.0 vs 0.0 for won vs lost). Built to answer "is a deal we
wanted to close already closed in HubSpot" reliably instead of guessing
from the raw stage string. Verified live against a real connected HubSpot
portal's default pipeline before this was written.
"""

from unittest.mock import AsyncMock
from unittest.mock import patch

from integrations.hubspot.service import HubSpotService


def _pipeline(stages: list[dict]) -> dict:
    return {'id': 'default', 'label': 'Sales Pipeline', 'stages': stages}


class TestGetStageOutcomeMap:
    async def test_closed_won_stage_resolves_to_closed_and_won(self):
        service = HubSpotService(user_id='u1')
        pipelines = [_pipeline([
            {'id': 'closedwon', 'label': 'Closed Won', 'metadata': {'isClosed': 'true', 'probability': '1.0'}},
        ])]
        with patch.object(service, 'get_deal_pipelines', AsyncMock(return_value=pipelines)):
            outcome_map = await service.get_stage_outcome_map()
        assert outcome_map['closedwon'] == {
            'is_closed': True, 'is_won': True, 'stage_label': 'Closed Won',
        }

    async def test_closed_lost_stage_resolves_to_closed_but_not_won(self):
        service = HubSpotService(user_id='u1')
        pipelines = [_pipeline([
            {'id': 'closedlost', 'label': 'Closed Lost', 'metadata': {'isClosed': 'true', 'probability': '0.0'}},
        ])]
        with patch.object(service, 'get_deal_pipelines', AsyncMock(return_value=pipelines)):
            outcome_map = await service.get_stage_outcome_map()
        assert outcome_map['closedlost'] == {
            'is_closed': True, 'is_won': False, 'stage_label': 'Closed Lost',
        }

    async def test_open_stage_resolves_to_not_closed(self):
        service = HubSpotService(user_id='u1')
        pipelines = [_pipeline([
            {'id': 'appointmentscheduled', 'label': 'Appointment Scheduled',
             'metadata': {'isClosed': 'false', 'probability': '0.2'}},
        ])]
        with patch.object(service, 'get_deal_pipelines', AsyncMock(return_value=pipelines)):
            outcome_map = await service.get_stage_outcome_map()
        assert outcome_map['appointmentscheduled'] == {
            'is_closed': False, 'is_won': False, 'stage_label': 'Appointment Scheduled',
        }

    async def test_multiple_pipelines_are_merged_into_one_map(self):
        service = HubSpotService(user_id='u1')
        pipelines = [
            _pipeline([{'id': 'closedwon', 'label': 'Closed Won', 'metadata': {'isClosed': 'true', 'probability': '1.0'}}]),
            {'id': 'renewals', 'label': 'Renewals', 'stages': [
                {'id': 'renewed', 'label': 'Renewed', 'metadata': {'isClosed': 'true', 'probability': '1.0'}},
            ]},
        ]
        with patch.object(service, 'get_deal_pipelines', AsyncMock(return_value=pipelines)):
            outcome_map = await service.get_stage_outcome_map()
        assert set(outcome_map) == {'closedwon', 'renewed'}

    async def test_stage_missing_metadata_defaults_to_not_closed(self):
        service = HubSpotService(user_id='u1')
        pipelines = [_pipeline([{'id': 'custom_stage', 'label': 'Custom Stage'}])]
        with patch.object(service, 'get_deal_pipelines', AsyncMock(return_value=pipelines)):
            outcome_map = await service.get_stage_outcome_map()
        assert outcome_map['custom_stage'] == {
            'is_closed': False, 'is_won': False, 'stage_label': 'Custom Stage',
        }
