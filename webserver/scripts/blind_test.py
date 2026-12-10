#!/usr/bin/env python3
"""Draft-quality blind test (docs/14), end to end except the human parts.

    # 1. In the app: Enrich, then Draft, for ~20 real leads (10 with a web presence, 10 thin).
    # 2. Export Clonet's drafts and the facts each draft was written from:
    uv run python scripts/blind_test.py export --user-email you@company.com --out blind
    #    Then open blind/lead_facts.csv and fill the `segment` column: rich or thin.
    # 3. Baseline drafts from the same facts, with docs/14's prompt (needs OPENROUTER_API_KEY):
    uv run python scripts/blind_test.py baseline --facts blind/lead_facts.csv --out blind/baseline_drafts.csv
    uv run python scripts/blind_test.py baseline --facts blind/lead_facts.csv --out blind/baseline_noresearch.csv --no-research
    # 4. Blind sheet for raters (existing script):
    uv run python scripts/make_blind_sheet.py --clonet blind/clonet_drafts.csv --baseline blind/baseline_drafts.csv --out blind/run1
    # 5. Send blind/run1/rater_sheet.csv to 5 reps. Collect their filled copies, then:
    uv run python scripts/blind_test.py score --key blind/run1/answer_key.csv --facts blind/lead_facts.csv blind/rater_*.csv

Output files hold real lead data: keep the `blind/` folder out of git (it is
gitignored) and delete it when the test is done.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# The exact baseline prompt from docs/14, plus an output format so the reply can be parsed.
BASELINE_PROMPT = (
    'Write a first-touch B2B cold email to the person below on behalf of a sales rep. '
    'Short, specific, one low-friction call to action. Do not invent facts about the person, '
    "company, or our product. Do not invent the sender's name. "
    'Lead: {name}, {company}, {email}. Research notes: {notes}\n\n'
    'Reply with exactly:\nSubject: <subject line>\n\n<email body>'
)
NO_NOTES = '(none)'
FACT_COLUMNS = ['lead_id', 'name', 'company', 'email', 'notes', 'segment']
DRAFT_COLUMNS = ['lead_id', 'subject', 'body']

# Column names written by make_blind_sheet.py.
BETTER = 'better (1 or 2)'
SENDABLE = 'draft_{n} sendable unedited (y/n)'
FABRICATED = 'draft_{n} states a fact not in the lead notes (y/n)'


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict]:
    with path.open(newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- export

async def _export(user_email: str, out: Path, limit: int) -> None:
    import asyncpg
    from dotenv import load_dotenv

    load_dotenv()
    from integrations.credentials_store import _raw_database_url

    conn = await asyncpg.connect(_raw_database_url())
    try:
        user_id = await conn.fetchval('SELECT id FROM auth.users WHERE lower(email) = lower($1)', user_email)
        if user_id is None:
            raise SystemExit(f'no user with email {user_email}')
        # Latest first-touch draft per lead, whatever its status, except cancelled.
        rows = await conn.fetch(
            '''
            SELECT DISTINCT ON (l.id)
                   l.id, l.name, l.company_name, l.email, l.research->>'summary' AS notes,
                   m.subject, m.body
            FROM leads l
            JOIN lead_messages m ON m.lead_id = l.id
            WHERE l.user_id = $1 AND m.direction = 'outbound' AND m.kind = 'initial'
              AND m.status <> 'cancelled'
            ORDER BY l.id, m.created_at DESC
            ''',
            user_id,
        )
    finally:
        await conn.close()
    rows = sorted(rows, key=lambda r: r['name'])[:limit]
    if not rows:
        raise SystemExit('no drafted leads found: run Enrich and Draft in the app first')
    drafts = [{'lead_id': str(r['id']), 'subject': r['subject'] or '', 'body': r['body']} for r in rows]
    facts = [
        {'lead_id': str(r['id']), 'name': r['name'], 'company': r['company_name'] or '',
         'email': r['email'], 'notes': (r['notes'] or '').strip(), 'segment': ''}
        for r in rows
    ]
    _write_csv(out / 'clonet_drafts.csv', DRAFT_COLUMNS, drafts)
    _write_csv(out / 'lead_facts.csv', FACT_COLUMNS, facts)
    thin = sum(1 for f in facts if not f['notes'])
    print(f'{len(drafts)} leads -> {out}/clonet_drafts.csv, {out}/lead_facts.csv ({thin} without research notes)')
    print('Next: fill the `segment` column in lead_facts.csv with rich or thin.')


# ---------------------------------------------------------------- baseline

def parse_draft(text: str) -> tuple[str, str]:
    """Split a model reply into (subject, body). Tolerates bold or extra blank lines."""
    text = text.strip()
    match = re.match(r'^\**\s*subject\s*:\s*\**\s*(.+?)\s*\n(.*)$', text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return '', text
    return match.group(1).strip().strip('*').strip(), match.group(2).strip()


def baseline_prompt(fact: dict, *, with_research: bool) -> str:
    notes = fact.get('notes', '').strip() if with_research else ''
    return BASELINE_PROMPT.format(
        name=fact['name'], company=fact.get('company') or '(unknown)', email=fact['email'],
        notes=notes or NO_NOTES,
    )


def _baseline(facts_path: Path, out: Path, model: str, with_research: bool) -> None:
    import httpx
    from dotenv import load_dotenv

    load_dotenv()
    key = os.getenv('OPENROUTER_API_KEY')
    if not key:
        raise SystemExit('OPENROUTER_API_KEY is not set')
    facts = _read_csv(facts_path)
    drafts = []
    with httpx.Client(timeout=120) as client:
        for i, fact in enumerate(facts, 1):
            # One attempt per lead, no regenerating: that is the protocol.
            response = client.post(
                'https://openrouter.ai/api/v1/chat/completions',
                headers={'Authorization': f'Bearer {key}'},
                json={'model': model, 'messages': [
                    {'role': 'user', 'content': baseline_prompt(fact, with_research=with_research)}
                ]},
            )
            response.raise_for_status()
            subject, body = parse_draft(response.json()['choices'][0]['message']['content'])
            drafts.append({'lead_id': fact['lead_id'], 'subject': subject, 'body': body})
            print(f'{i}/{len(facts)}', end='\r', flush=True)
    _write_csv(out, DRAFT_COLUMNS, drafts)
    label = 'with research' if with_research else 'without research'
    print(f'{len(drafts)} baseline drafts ({model}, {label}) -> {out}')


# ---------------------------------------------------------------- score

def _yes(value: str | None) -> bool | None:
    v = (value or '').strip().lower()
    if v in ('y', 'yes', '1', 'true'):
        return True
    if v in ('n', 'no', '0', 'false'):
        return False
    return None


def score(key_rows: list[dict], sheets: list[list[dict]], segments: dict[str, str] | None = None) -> dict:
    """Tally ratings against the answer key. Returns numbers per segment ('all' plus each segment)."""
    clonet_slot = {r['lead_id']: ('1' if r['draft_1'] == 'clonet' else '2') for r in key_rows}
    segments = segments or {}
    tally: dict[str, dict] = defaultdict(lambda: {
        'ratings': 0, 'clonet_preferred': 0,
        'sendable': {'clonet': [0, 0], 'baseline': [0, 0]},  # [yes, answered]
        'flagged': {'clonet': set(), 'baseline': set()},
    })
    skipped = 0
    for sheet in sheets:
        for row in sheet:
            lead = row.get('lead_id', '').strip()
            if lead not in clonet_slot:
                skipped += 1
                continue
            c = clonet_slot[lead]
            slots = {'clonet': c, 'baseline': '2' if c == '1' else '1'}
            for seg in ('all', segments.get(lead) or None):
                if seg is None:
                    continue
                t = tally[seg]
                better = (row.get(BETTER) or '').strip()
                if better in ('1', '2'):
                    t['ratings'] += 1
                    t['clonet_preferred'] += better == c
                for side, n in slots.items():
                    ok = _yes(row.get(SENDABLE.format(n=n)))
                    if ok is not None:
                        t['sendable'][side][0] += ok
                        t['sendable'][side][1] += 1
                    if _yes(row.get(FABRICATED.format(n=n))):
                        t['flagged'][side].add(lead)
    result = {}
    for seg, t in tally.items():
        rate = lambda yes_total: (yes_total[0] / yes_total[1]) if yes_total[1] else None  # noqa: E731
        result[seg] = {
            'ratings': t['ratings'],
            'preferred': (t['clonet_preferred'] / t['ratings']) if t['ratings'] else None,
            'sendable_clonet': rate(t['sendable']['clonet']),
            'sendable_baseline': rate(t['sendable']['baseline']),
            'flagged_clonet': len(t['flagged']['clonet']),
            'flagged_baseline': len(t['flagged']['baseline']),
        }
    result['_skipped_rows'] = skipped
    return result


def verdicts(s: dict) -> dict[str, str]:
    """Apply docs/14's thresholds, decided before the test was run."""
    p = s['preferred']
    h1 = 'no data' if p is None else 'proven' if p >= 0.60 else 'disproven' if p <= 0.50 else 'inconclusive'
    f = s['flagged_clonet']
    h2 = 'proven' if f == 0 else 'fails' if f >= 3 else 'investigate'
    if s['sendable_clonet'] is None or s['sendable_baseline'] is None:
        h3 = 'no data'
    else:
        h3 = 'proven' if (s['sendable_clonet'] - s['sendable_baseline']) >= 0.15 else 'disproven'
    return {'H1': h1, 'H2': h2, 'H3': h3}


def decision(v: dict[str, str]) -> str:
    if v['H1'] == 'disproven':
        return "The product's premise is in doubt. Talk it through before more build work."
    if v['H1'] == 'proven' and v['H2'] == 'fails':
        return 'Fix fabrication first (tighter prompt, a source for every claim), then rerun.'
    if v['H1'] == 'inconclusive':
        return 'Improve research and the prompt; rerun on 20 different leads.'
    if v['H1'] == 'proven' and v['H2'] == 'proven' and v['H3'] == 'proven':
        return 'Proceed to the pilot as planned.'
    return 'Mixed result: read the flagged drafts and rater comments before deciding.'


def _pct(x: float | None) -> str:
    return '-' if x is None else f'{x * 100:.0f}%'


def _score_cmd(key: Path, facts: Path | None, sheet_paths: list[Path]) -> None:
    segments = {r['lead_id']: (r.get('segment') or '').strip().lower() for r in _read_csv(facts)} if facts else None
    result = score(_read_csv(key), [_read_csv(p) for p in sheet_paths], segments)
    skipped = result.pop('_skipped_rows')
    for seg in ['all'] + sorted(k for k in result if k != 'all'):
        s, v = result[seg], verdicts(result[seg])
        print(f'\n== {seg} ({s["ratings"]} ratings)')
        print(f'H1 Clonet preferred:      {_pct(s["preferred"]):>5}   (proven >= 60%, disproven <= 50%)  -> {v["H1"]}')
        print(f'H2 Clonet drafts flagged: {s["flagged_clonet"]:>5}   (baseline: {s["flagged_baseline"]}; 0 = proven, 3+ = fails) -> {v["H2"]}')
        print(f'H3 sendable unedited:     {_pct(s["sendable_clonet"]):>5} vs {_pct(s["sendable_baseline"])} baseline (needs +15 points) -> {v["H3"]}')
        if seg == 'all':
            print(f'Decision: {decision(v)}')
    if skipped:
        print(f'\n{skipped} rows had a lead_id not in the answer key and were ignored.')
    print('\nRatings from the same raters and leads are not independent: treat these as indicative (docs/14).')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='cmd', required=True)
    ex = sub.add_parser('export', help="Clonet's drafts + each lead's facts, from the database")
    ex.add_argument('--user-email', required=True)
    ex.add_argument('--out', type=Path, default=Path('blind'))
    ex.add_argument('--limit', type=int, default=20)
    bl = sub.add_parser('baseline', help="baseline drafts with docs/14's prompt, via OpenRouter")
    bl.add_argument('--facts', type=Path, required=True)
    bl.add_argument('--out', type=Path, required=True)
    bl.add_argument('--model', default=os.getenv('BASELINE_MODEL', 'openai/gpt-4o-mini'),
                    help='an OpenRouter model id standing in for "ChatGPT" (default: %(default)s)')
    bl.add_argument('--no-research', action='store_true', help='ablation pass: name and company only')
    sc = sub.add_parser('score', help='tally rater sheets against the answer key')
    sc.add_argument('--key', type=Path, required=True)
    sc.add_argument('--facts', type=Path, help='lead_facts.csv, for the rich/thin breakdown')
    sc.add_argument('sheets', type=Path, nargs='+')
    args = parser.parse_args()

    if args.cmd == 'export':
        asyncio.run(_export(args.user_email, args.out, args.limit))
    elif args.cmd == 'baseline':
        _baseline(args.facts, args.out, args.model, with_research=not args.no_research)
    else:
        _score_cmd(args.key, args.facts, args.sheets)


if __name__ == '__main__':
    main()
