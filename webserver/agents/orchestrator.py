import os

from deepagents import create_deep_agent
from langchain_openai import ChatOpenAI

from agents.deal_memory_tool import refresh_deal_memory
from agents.deep_research import deep_research
from agents.integration_connect_tool import request_integration_connect
from agents.context_tools import CONTEXT_TOOLS
from agents.leads_tool import LEADS_TOOLS
from agents.team_tool import TEAM_TOOLS
from agents.prompts import CRM_AGENT_PROMPT
from agents.prompts import EMAIL_CALENDAR_AGENT_PROMPT
from agents.prompts import ORCHESTRATOR_PROMPT
from agents.prompts import WORKSPACE_AGENT_PROMPT
from agents.proposal_tools import CRM_PROPOSAL_TOOLS
from agents.proposal_tools import EMAIL_CALENDAR_PROPOSAL_TOOLS
from agents.proposal_tools import PROPOSAL_TOOL_NAMES
from agents.proposal_tools import PROPOSAL_TOOLS
from agents.proposal_tools import WORKSPACE_PROPOSAL_TOOLS
from integrations.calendar import CALENDAR_TOOLS
from integrations.drive import DRIVE_TOOLS
from integrations.gmail import GMAIL_TOOLS
from integrations.hubspot import HUBSPOT_TOOLS
from integrations.notion import NOTION_TOOLS
from integrations.salesforce import SALESFORCE_TOOLS
from integrations.slack import SLACK_TOOLS
from integrations.stripe import STRIPE_TOOLS


def _read_only(tools: list) -> list:
    """Drop any write tools from an integration's list.

    A tool is considered a "write" when it shares a name with one of the
    proposal tools we expose instead. This lets us keep each integration's
    `__init__.py` untouched while guaranteeing the agent cannot bypass
    the confirmation flow.
    """
    return [t for t in tools if t.name not in PROPOSAL_TOOL_NAMES]


def create_orchestrator_agent(model=None):
    if model is None:
        model = ChatOpenAI(
            model=os.getenv('OPENROUTER_MODEL', 'anthropic/claude-haiku-4.5'),
            api_key=os.getenv('OPENROUTER_API_KEY'),
            base_url='https://openrouter.ai/api/v1',
            temperature=0.0,
            max_tokens=int(os.getenv('LLM_MAX_TOKENS', '4096')),
        )

    # HubSpot+Salesforce, Gmail+Calendar, and Slack+Notion+Drive (read tools
    # and their write-proposal tools) are delegated to dedicated subagents
    # rather than given to the top-level agent directly -- Phase 2 of the
    # deep-agent migration (see .claude/plans). Stripe (key-based auth, no
    # write/confirmation story, only 3 tools) stays flat at the top level,
    # as does Leads (cross-cutting, needs to stay directly callable -- see
    # list_pending_approvals' role in the confirmation protocol).
    delegated_proposal_tools = CRM_PROPOSAL_TOOLS + EMAIL_CALENDAR_PROPOSAL_TOOLS + WORKSPACE_PROPOSAL_TOOLS
    remaining_proposal_tools = [t for t in PROPOSAL_TOOLS if t not in delegated_proposal_tools]

    crm_subagent = {
        'name': 'crm-agent',
        'description': (
            'Delegate any HubSpot or Salesforce need here: searching or '
            'reading contacts/deals/leads/opportunities/accounts, or '
            'proposing a write (create/update) to either CRM. Give it a '
            'self-contained task description -- it cannot see the rest of '
            'the conversation.'
        ),
        'system_prompt': CRM_AGENT_PROMPT,
        'tools': _read_only(HUBSPOT_TOOLS) + _read_only(SALESFORCE_TOOLS) + CRM_PROPOSAL_TOOLS,
    }
    email_calendar_subagent = {
        'name': 'email-calendar-agent',
        'description': (
            'Delegate any Gmail or Google Calendar need here: searching, '
            'reading, or sending email, and viewing or scheduling calendar '
            'events (including timezone-aware scheduling). Give it a '
            'self-contained task description -- it cannot see the rest of '
            'the conversation.'
        ),
        'system_prompt': EMAIL_CALENDAR_AGENT_PROMPT,
        'tools': _read_only(GMAIL_TOOLS) + _read_only(CALENDAR_TOOLS) + EMAIL_CALENDAR_PROPOSAL_TOOLS,
    }
    workspace_subagent = {
        'name': 'workspace-agent',
        'description': (
            'Delegate any Slack, Notion, or Google Drive need here: '
            'searching messages/pages/files, reading page or database '
            'content, or proposing a write (post a Slack message, create/'
            'update a Notion page or database item). Give it a '
            'self-contained task description -- it cannot see the rest of '
            'the conversation.'
        ),
        'system_prompt': WORKSPACE_AGENT_PROMPT,
        'tools': _read_only(SLACK_TOOLS) + _read_only(NOTION_TOOLS) + DRIVE_TOOLS + WORKSPACE_PROPOSAL_TOOLS,
    }

    # Latency fix (found via live multi-turn conversation testing -- every
    # subagent delegation costs several sequential model calls, several
    # times slower than a direct tool call): simple single-step reads are
    # duplicated here so the top-level agent can answer them in one hop
    # instead of always paying the delegation tax. Subagents keep these
    # same read tools too (needed for their own multi-step reasoning), plus
    # their exclusive write-proposal tools -- delegation is now reserved
    # for writes and genuinely multi-step tasks, per ORCHESTRATOR_PROMPT's
    # <latency_note>.
    fast_lane_read_tools = (
        _read_only(HUBSPOT_TOOLS)
        + _read_only(SALESFORCE_TOOLS)
        + _read_only(GMAIL_TOOLS)
        + _read_only(CALENDAR_TOOLS)
        + _read_only(NOTION_TOOLS)
        + _read_only(SLACK_TOOLS)
        + DRIVE_TOOLS
    )

    all_tools = (
        fast_lane_read_tools
        + _read_only(STRIPE_TOOLS)
        + remaining_proposal_tools
        + LEADS_TOOLS
        + TEAM_TOOLS
        + CONTEXT_TOOLS
        + [deep_research, refresh_deal_memory, request_integration_connect]
    )
    # Deep-agent migration (see .claude/plans -- "Convert the main
    # orchestrator into a deep agent"). Phase 1 swapped the engine with zero
    # custom subagents. Phase 2 carved out crm-agent, email-calendar-agent,
    # workspace-agent for their domains' WRITE tools (and for genuinely
    # multi-step tasks) -- but live conversation testing showed always
    # delegating reads too made every single lookup several times slower
    # than a direct tool call. Reads now live in both places: directly on
    # the top-level agent (fast_lane_read_tools, above) for the common
    # single-step case, and on each subagent too, for when a write or a
    # multi-step task needs them as part of its own reasoning loop.
    #
    # Note: `create_deep_agent` has no knob to disable its built-in
    # `general-purpose` subagent (it's hardcoded on inside
    # SubAgentMiddleware) -- it's always reachable via the `task` tool
    # alongside the three above, with the same `all_tools` list below (the
    # not-yet-delegated tools). This is safe (same already-read-only-
    # filtered, proposal-gated tools the top agent has -- no new write
    # capability), just means there's always one more subagent in the
    # `task` tool's menu than the `subagents=` list alone suggests.
    return create_deep_agent(
        model=model,
        tools=all_tools,
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=[crm_subagent, email_calendar_subagent, workspace_subagent],
    )


def get_orchestrator():
    return create_orchestrator_agent()
