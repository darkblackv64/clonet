"""Draft quality checks (services.draft_lint) and the retry in generate_draft."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch
from uuid import uuid4

import pytest

from services import draft_lint
from services import lead_drafting
from services.draft_lint import find_problems

GOOD = 'Saw you are hiring two SDRs. How do you work your backlog today?\n\nThanks,'


def codes(subject, body, **kw):
    return {p.code for p in find_problems(subject, body, **kw)}


class TestFindProblems:
    def test_clean_draft_has_no_problems(self):
        assert find_problems('Backlog question', GOOD) == []

    @pytest.mark.parametrize('text', [
        'Hi [Name], quick one', 'Hi {{first_name}},', 'Hi {first_name},', 'Hi <NAME>,',
        'Hi %FIRSTNAME%,', 'Hi ____,', 'Hi [Company Name]',
    ])
    def test_placeholders_in_body_are_blocking(self, text):
        problems = find_problems('Hello', text + '\n\nThanks,')
        assert any(p.code == 'placeholder' and p.severity == 'blocking' for p in problems)

    def test_placeholder_in_subject_is_blocking(self):
        assert 'placeholder' in codes('Question for [Company]', GOOD)

    @pytest.mark.parametrize('body', ['', '   \n '])
    def test_empty_body_is_blocking(self, body):
        assert codes('Hello', body) == {'empty_body'}

    def test_empty_subject_is_blocking(self):
        assert 'empty_subject' in codes('  ', GOOD)

    def test_filler_openers_are_flagged_but_not_blocking(self):
        problems = find_problems('Hi', 'I hope this email finds you well. ' + GOOD)
        assert [p.code for p in problems] == ['filler']
        assert draft_lint.blocking(problems) == []

    def test_length_limit_depends_on_kind(self):
        body = ' '.join(['word'] * 120)
        assert 'too_long' not in codes('Hi', body, kind='initial')
        assert 'too_long' in codes('Hi', body, kind='followup')

    def test_normal_square_brackets_in_prose_numbers_are_still_flagged_conservatively(self):
        # Documented trade-off: any [short text] is treated as a placeholder.
        assert 'placeholder' in codes('Hi', 'See note [1] below\n\nThanks,')


def _lead():
    return SimpleNamespace(
        id=uuid4(), name='Ana', email='ana@acme.com', company_name='Acme',
        timezone=None, research={'summary': 'Hiring SDRs.'}, raw_data={}, user_id=uuid4(),
    )


class TestGenerateDraftRetry:
    async def _run(self, replies, kind='initial'):
        llm = MagicMock()
        llm.ainvoke = AsyncMock(side_effect=[SimpleNamespace(content=r) for r in replies])
        record = AsyncMock(return_value=SimpleNamespace(id=uuid4()))
        create = AsyncMock(side_effect=lambda *a, **k: SimpleNamespace(**k))
        with patch('services.lead_drafting.get_llm', return_value=llm), \
             patch('services.lead_drafting.crm_proposals.record_proposal', record), \
             patch('services.lead_drafting.lead_messages_repo.create', create), \
             patch('services.lead_drafting.lead_messages_repo.list_for_lead', AsyncMock(return_value=[])), \
             patch('services.lead_drafting.leads_repo.update_status', AsyncMock()):
            message = await lead_drafting.generate_draft(
                AsyncMock(), lead=_lead(), user_id=uuid4(), kind=kind
            )
        return message, llm, record

    async def test_clean_first_draft_is_not_retried(self):
        message, llm, _ = await self._run([f'SUBJECT: Backlog\nBODY:\n{GOOD}'])
        assert llm.ainvoke.await_count == 1
        assert message.subject == 'Backlog'

    async def test_placeholder_triggers_one_retry_and_the_fixed_draft_is_kept(self):
        bad = 'SUBJECT: Hi\nBODY:\nHi [Name],\n\nThanks,'
        good = f'SUBJECT: Backlog\nBODY:\n{GOOD}'
        message, llm, record = await self._run([bad, good])
        assert llm.ainvoke.await_count == 2
        assert '[Name]' not in message.body
        assert '[Name]' not in record.call_args.kwargs['payload']['body']
        feedback = llm.ainvoke.call_args.args[0][-1].content
        assert 'placeholder' in feedback

    async def test_still_bad_after_one_retry_is_kept_not_looped(self):
        bad = 'SUBJECT: Hi\nBODY:\nHi [Name],\n\nThanks,'
        message, llm, _ = await self._run([bad, bad])
        assert llm.ainvoke.await_count == 2  # exactly one retry
        assert message.status == 'pending_approval'  # human still sees and decides

    async def test_quality_only_problems_do_not_trigger_a_retry(self):
        filler = f'SUBJECT: Hi\nBODY:\nI hope this email finds you well. {GOOD}'
        _, llm, _ = await self._run([filler])
        assert llm.ainvoke.await_count == 1
