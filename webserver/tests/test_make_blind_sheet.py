"""The blind-test sheet builder must hide which draft is Clonett's and stay reproducible."""

import csv
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    'make_blind_sheet', Path(__file__).resolve().parent.parent / 'scripts' / 'make_blind_sheet.py'
)
mbs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mbs)


def _drafts(prefix, n=40):
    return {str(i): (f'{prefix} subject {i}', f'{prefix} body {i}') for i in range(n)}


def test_every_lead_appears_once_and_key_matches_the_sheet():
    sheet, key = mbs.build(_drafts('C'), _drafts('B'), seed=1)
    assert sorted(r['lead_id'] for r in sheet) == sorted(str(i) for i in range(40))
    for s, k in zip(sheet, key):
        assert s['lead_id'] == k['lead_id']
        sources = {k['draft_1'], k['draft_2']}
        assert sources == {'clonet', 'baseline'}
        winner_1 = 'C subject' in s['draft_1']
        assert (k['draft_1'] == 'clonet') == winner_1


def test_clonet_is_not_always_in_the_same_slot():
    _, key = mbs.build(_drafts('C'), _drafts('B'), seed=1)
    first = sum(1 for k in key if k['draft_1'] == 'clonet')
    assert 8 <= first <= 32  # 40 fair coin flips


def test_same_seed_is_reproducible_and_different_seed_differs():
    a, _ = mbs.build(_drafts('C'), _drafts('B'), seed=7)
    b, _ = mbs.build(_drafts('C'), _drafts('B'), seed=7)
    c, _ = mbs.build(_drafts('C'), _drafts('B'), seed=8)
    assert a == b and a != c


def test_sheet_never_says_which_system_wrote_a_draft():
    sheet, _ = mbs.build(_drafts('C'), _drafts('B'), seed=1)
    for row in sheet:
        assert 'clonet' not in (row['draft_1'] + row['draft_2']).lower()


def test_mismatched_lead_ids_are_rejected():
    with pytest.raises(SystemExit):
        mbs.build(_drafts('C', 3), _drafts('B', 4), seed=1)


def test_end_to_end_files(tmp_path, monkeypatch):
    for name, prefix in (('c.csv', 'C'), ('b.csv', 'B')):
        with (tmp_path / name).open('w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['lead_id', 'subject', 'body'])
            for i in range(3):
                w.writerow([i, f'{prefix} s{i}', f'{prefix} b{i}'])
    monkeypatch.setattr('sys.argv', ['x', '--clonet', str(tmp_path / 'c.csv'),
                                     '--baseline', str(tmp_path / 'b.csv'), '--out', str(tmp_path / 'out')])
    mbs.main()
    rows = list(csv.DictReader((tmp_path / 'out' / 'rater_sheet.csv').open()))
    assert len(rows) == 3 and 'better (1 or 2)' in rows[0]
    assert (tmp_path / 'out' / 'answer_key.csv').exists()
