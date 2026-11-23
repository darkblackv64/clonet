"""Deterministic quality checks on a generated outreach draft.

The docs call research quality "the product": a draft that is generic or visibly
unfinished is a broken product. These checks need no LLM, so they are cheap,
repeatable and testable.

Two severities:
  * blocking -- the email cannot be sent as is (unfilled placeholder, empty body).
                `lead_drafting.generate_draft` retries once when it sees one.
  * quality  -- reads as a template or is too long. Logged, never blocks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    severity: str  # 'blocking' | 'quality'
    code: str
    detail: str


# [Name], [Company], {{first_name}}, {first_name}, <NAME>, %FIRSTNAME%, ___ blanks
_PLACEHOLDER = re.compile(
    r'\[[^\]\n]{1,40}\]|\{\{[^}\n]{1,40}\}\}|\{[a-z_ ]{2,30}\}|<[A-Z][A-Za-z _]{1,30}>|%[A-Z_]{3,30}%|_{3,}'
)

_FILLER_PHRASES = (
    'i hope this email finds you well',
    'i hope this finds you well',
    'i wanted to reach out',
    'i am reaching out',
    "i'm reaching out",
    'touch base',
    'circle back',
    'just following up',
    'just checking in',
    'game-changer',
    'game changer',
    'synergy',
    'revolutionize',
    'cutting-edge',
    'best-in-class',
)

MAX_WORDS_INITIAL = 150
MAX_WORDS_FOLLOWUP = 90


def find_problems(subject: str, body: str, *, kind: str = 'initial') -> list[Problem]:
    problems: list[Problem] = []
    if not body.strip():
        problems.append(Problem('blocking', 'empty_body', 'the email body is empty'))
        return problems
    if not subject.strip():
        problems.append(Problem('blocking', 'empty_subject', 'the subject line is empty'))

    for text, label in ((subject, 'subject'), (body, 'body')):
        found = _PLACEHOLDER.findall(text)
        if found:
            problems.append(Problem(
                'blocking', 'placeholder',
                f'unfilled placeholder in the {label}: {found[0]!r}. '
                'Write it as finished text; if you do not know a value, leave that part out.',
            ))

    lowered = body.lower()
    for phrase in _FILLER_PHRASES:
        if phrase in lowered:
            problems.append(Problem('quality', 'filler', f'generic phrase: "{phrase}"'))

    limit = MAX_WORDS_FOLLOWUP if kind == 'followup' else MAX_WORDS_INITIAL
    words = len(body.split())
    if words > limit:
        problems.append(Problem('quality', 'too_long', f'{words} words (aim for under {limit})'))
    return problems


def blocking(problems: list[Problem]) -> list[Problem]:
    return [p for p in problems if p.severity == 'blocking']


def review_notes(subject: str, body: str, *, kind: str = 'initial') -> list[str]:
    """Plain-language notes for the person reviewing a draft (blocking ones first)."""
    problems = find_problems(subject, body, kind=kind)
    ordered = sorted(problems, key=lambda p: p.severity != 'blocking')
    return [
        f'Fix before sending: {p.detail}' if p.severity == 'blocking' else f'Consider: {p.detail}'
        for p in ordered
    ]
