"""The blind-test scorer and baseline helpers (scripts/blind_test.py, docs/14).

The thresholds were fixed before the test is run so a result can't be bent;
these tests pin them, and pin the baseline prompt to the one in docs/14.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import blind_test as bt  # noqa: E402


def test_baseline_prompt_is_the_one_in_docs_14():
    doc = (Path(__file__).resolve().parents[2] / 'docs' / '14-draft-quality-blind-test.md').read_text()
    prompt_in_doc = doc.split('## Baseline prompt (identical for every lead)')[1].split('> ', 1)[1].split('\n')[0]
    fact = {'name': 'Ana', 'company': 'Acme', 'email': 'ana@example.com', 'notes': 'Opened a plant.'}
    expected = (prompt_in_doc.replace('{name}', 'Ana').replace('{company}', 'Acme')
                .replace('{email}', 'ana@example.com').replace('{notes}', 'Opened a plant.'))
    assert bt.baseline_prompt(fact, with_research=True).startswith(expected)


def test_no_research_pass_drops_the_notes():
    fact = {'name': 'Ana', 'company': 'Acme', 'email': 'ana@example.com', 'notes': 'Opened a plant.'}
    prompt = bt.baseline_prompt(fact, with_research=False)
    assert 'Opened a plant' not in prompt
    assert 'Research notes: (none)' in prompt


def test_parse_draft_handles_plain_and_bold_subjects():
    assert bt.parse_draft('Subject: Hello\n\nHi Ana,\nBody') == ('Hello', 'Hi Ana,\nBody')
    assert bt.parse_draft('**Subject:** Hello there\n\n\nBody') == ('Hello there', 'Body')
    assert bt.parse_draft('No subject line here') == ('', 'No subject line here')


def _sheet_row(lead, better, s1, s2, f1='n', f2='n'):
    return {'lead_id': lead, bt.BETTER: better,
            bt.SENDABLE.format(n=1): s1, bt.SENDABLE.format(n=2): s2,
            bt.FABRICATED.format(n=1): f1, bt.FABRICATED.format(n=2): f2}


def test_score_maps_draft_slots_through_the_answer_key():
    key = [{'lead_id': 'a', 'draft_1': 'clonet', 'draft_2': 'baseline'},
           {'lead_id': 'b', 'draft_1': 'baseline', 'draft_2': 'clonet'}]
    sheets = [
        [_sheet_row('a', '1', 'y', 'n'), _sheet_row('b', '2', 'y', 'n', f1='y')],   # prefers Clonet twice
        [_sheet_row('a', '2', 'n', 'y', f1='y'), _sheet_row('b', '2', 'y', 'y')],   # once each
        [_sheet_row('zzz', '1', 'y', 'y')],                                          # not in key: ignored
    ]
    result = bt.score(key, sheets, segments={'a': 'rich', 'b': 'thin'})
    assert result['_skipped_rows'] == 1
    s = result['all']
    assert s['ratings'] == 4 and s['preferred'] == 0.75
    # sendable: Clonet y,n,n,y = 2/4; baseline n,y,y,y = 3/4
    assert s['sendable_clonet'] == 0.5 and s['sendable_baseline'] == 0.75
    # lead a's Clonet draft (slot 1) flagged once; lead b's baseline (slot 1) flagged once
    assert s['flagged_clonet'] == 1 and s['flagged_baseline'] == 1
    assert result['rich']['ratings'] == 2 and result['thin']['preferred'] == 1.0


def test_verdict_thresholds_match_docs_14():
    base = {'preferred': 0.6, 'flagged_clonet': 0, 'sendable_clonet': 0.65, 'sendable_baseline': 0.5}
    assert bt.verdicts(base) == {'H1': 'proven', 'H2': 'proven', 'H3': 'proven'}
    assert bt.verdicts({**base, 'preferred': 0.55})['H1'] == 'inconclusive'
    assert bt.verdicts({**base, 'preferred': 0.50})['H1'] == 'disproven'
    assert bt.verdicts({**base, 'flagged_clonet': 2})['H2'] == 'investigate'
    assert bt.verdicts({**base, 'flagged_clonet': 3})['H2'] == 'fails'
    assert bt.verdicts({**base, 'sendable_clonet': 0.64})['H3'] == 'disproven'
    assert 'premise' in bt.decision({'H1': 'disproven', 'H2': 'proven', 'H3': 'proven'})
    assert 'Proceed' in bt.decision({'H1': 'proven', 'H2': 'proven', 'H3': 'proven'})
