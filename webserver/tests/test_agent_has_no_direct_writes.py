"""Pins the core safety rule: the assistant cannot write to an external tool
without a human approving it first.

The orchestrator gets each integration's tools through `_read_only`, which
drops a tool only when its name matches a proposal tool. That means a new
write tool added to an integration (say `drive_upload_file` or
`stripe_create_refund`) would reach the model with no approval card, and
nothing failed. This test builds the real tool lists the agent and its
subagents receive and fails if any of them looks like a write but is not a
proposal tool.
"""

import os
import re
from unittest.mock import patch

os.environ.setdefault('OPENROUTER_API_KEY', 'test-key')

from agents import orchestrator  # noqa: E402
from agents.proposal_tools import PROPOSAL_TOOL_NAMES  # noqa: E402
from agents.proposal_tools import PROPOSAL_TOOLS  # noqa: E402

# Verbs that mean "change something outside Clonett". Matched on the
# underscore-separated words of the tool name.
_WRITE_VERBS = re.compile(
    r'(^|_)(create|update|delete|send|post|append|archive|remove|modify|upload|'
    r'move|share|trash|add|set|insert|patch|write|cancel|refund|charge|invite)(_|$)'
)

# In-app tools whose name sounds like a write but which only PROPOSE: they
# create an audit row and an approval card, and nothing happens until a
# person approves. Add to this set only with the same guarantee.
_PROPOSE_ONLY_APP_TOOLS = {
    'share_my_email_context',  # agents/context_tools.py -> context_share.propose_email_share
}


def _captured_agent_kwargs() -> dict:
    with patch.object(orchestrator, 'create_deep_agent') as fake:
        orchestrator.create_orchestrator_agent(model=object())
    return fake.call_args.kwargs


def _all_tool_names() -> dict[str, list[str]]:
    kwargs = _captured_agent_kwargs()
    out = {'orchestrator': [t.name for t in kwargs['tools']]}
    for sub in kwargs['subagents']:
        out[sub['name']] = [t.name for t in sub['tools']]
    return out


def test_every_write_looking_tool_is_a_proposal():
    offenders = {
        agent: [
            n for n in names
            if _WRITE_VERBS.search(n)
            and n not in PROPOSAL_TOOL_NAMES
            and n not in _PROPOSE_ONLY_APP_TOOLS
        ]
        for agent, names in _all_tool_names().items()
    }
    offenders = {a: n for a, n in offenders.items() if n}
    assert not offenders, (
        'These tools look like writes but bypass the approval flow. Route them '
        'through agents/proposal_tools.py + services/crm_executors.py instead: '
        f'{offenders}'
    )


def test_every_proposal_tool_has_an_executor():
    """A proposal with no executor gets approved and then fails at confirm time."""
    from services import crm_executors

    registered = {f'{provider}_{action}' for (provider, action) in crm_executors._WRITE_TOOLS}
    missing = sorted(PROPOSAL_TOOL_NAMES - registered)
    assert not missing, f'Proposal tools without an executor: {missing}'


def test_proposal_names_match_proposal_tools():
    assert PROPOSAL_TOOL_NAMES == {t.name for t in PROPOSAL_TOOLS}
