"""Private-source redaction in deal memory (docs/12, decision 1). No database needed."""

from unittest.mock import AsyncMock
from unittest.mock import patch

from services import deal_memory
from services.deal_memory import SourceResult


class TestRedaction:
    async def test_build_memory_stores_counts_for_mail_and_slack_but_keeps_crm_content(self):
        results = {
            'hubspot': SourceResult('hubspot', {'deals': [{'name': 'Acme', 'amount': 1}]}),
            'gmail': SourceResult('gmail', {'total_results': 3, 'emails': [{'snippet': 'secret'}]}),
            'slack': SourceResult('slack', {'total': 2, 'mentions': [{'text': 'dm text'}]}),
        }
        with patch('services.deal_memory._safe_fetch', AsyncMock(side_effect=lambda s, u, c: results[s])):
            memory = await deal_memory.build_memory(
                user_id='u', data_sources=['hubspot', 'gmail', 'slack'], company_name='Acme'
            )
        assert memory['hubspot']['deals'][0]['amount'] == 1
        assert memory['gmail'] == {'private': True, 'matches': 3, 'note': deal_memory._PRIVATE_NOTE}
        assert memory['slack']['matches'] == 2
        assert 'secret' not in str(memory) and 'dm text' not in str(memory)

    async def test_errors_stay_visible_and_empty_sources_stay_hidden(self):
        results = {
            'gmail': SourceResult('gmail', {'error': 'token expired'}),
            'slack': SourceResult('slack', {'total': 0, 'mentions': []}),
        }
        with patch('services.deal_memory._safe_fetch', AsyncMock(side_effect=lambda s, u, c: results[s])):
            memory = await deal_memory.build_memory(
                user_id='u', data_sources=['gmail', 'slack'], company_name='Acme'
            )
        assert memory == {'gmail': {'error': 'token expired'}}

    def test_scrub_is_idempotent_and_tolerates_empty_memory(self):
        once = deal_memory.scrub_private_sources(
            {'gmail': {'total_results': 1, 'emails': [{'snippet': 'x'}]}, 'notes': 'plain'}
        )
        assert deal_memory.scrub_private_sources(once) == once
        assert once['notes'] == 'plain'
        assert deal_memory.scrub_private_sources(None) is None
        assert deal_memory.scrub_private_sources({}) == {}


class TestMergeRefresh:
    """Found in a multi-user simulation: a teammate without HubSpot connected hit
    'refresh', and the shared Project's CRM data was replaced by an error."""

    GOOD = {'hubspot': {'deals': [{'name': 'Acme'}]}, 'slack': {'private': True, 'matches': 2}}

    def test_a_source_that_errors_keeps_its_previous_good_data(self):
        merged, kept = deal_memory.merge_refresh(self.GOOD, {'hubspot': {'error': 'HubSpot not connected'}})
        assert merged['hubspot'] == self.GOOD['hubspot'] and kept == ['hubspot']

    def test_a_source_that_refreshes_fine_is_replaced(self):
        fresh = {'hubspot': {'deals': [{'name': 'Acme', 'amount': 9}]}}
        merged, kept = deal_memory.merge_refresh(self.GOOD, fresh)
        assert merged['hubspot'] == fresh['hubspot'] and kept == []

    def test_an_error_with_nothing_good_before_it_stays_visible(self):
        err = {'hubspot': {'error': 'HubSpot not connected'}}
        merged, kept = deal_memory.merge_refresh({'hubspot': {'error': 'old error'}}, err)
        assert merged == err and kept == []
        merged, kept = deal_memory.merge_refresh(None, err)
        assert merged == err and kept == []

    def test_a_source_that_came_back_empty_is_dropped_as_before(self):
        merged, kept = deal_memory.merge_refresh(self.GOOD, {})
        assert merged == {} and kept == []
