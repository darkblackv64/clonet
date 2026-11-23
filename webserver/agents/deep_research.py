import os
import sys
from datetime import datetime

_deep_research_root = os.path.join(os.path.dirname(__file__), '..', 'deep_research')
if _deep_research_root not in sys.path:
    sys.path.insert(0, _deep_research_root)

from deepagents import create_deep_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from research_agent.prompts import RESEARCHER_INSTRUCTIONS
from research_agent.prompts import RESEARCH_WORKFLOW_INSTRUCTIONS
from research_agent.prompts import SUBAGENT_DELEGATION_INSTRUCTIONS
from research_agent.tools import tavily_search
from research_agent.tools import think_tool

_deep_research_agent = None


def _get_deep_research_agent():
    """Get or create the deep research agent instance"""
    global _deep_research_agent
    if _deep_research_agent is not None:
        return _deep_research_agent
    model = ChatOpenAI(
        model=os.getenv('OPENROUTER_MODEL', 'anthropic/claude-haiku-4.5'),
        api_key=os.getenv('OPENROUTER_API_KEY'),
        base_url='https://openrouter.ai/api/v1',
        temperature=0.0,
        max_tokens=int(os.getenv('LLM_MAX_TOKENS', '4096')),
    )
    current_date = datetime.now().strftime('%Y-%m-%d')
    max_concurrent_research_units = 3
    max_researcher_iterations = 3
    instructions = (
        RESEARCH_WORKFLOW_INSTRUCTIONS
        + '\n\n'
        + '=' * 80
        + '\n\n'
        + SUBAGENT_DELEGATION_INSTRUCTIONS.format(
            max_concurrent_research_units=max_concurrent_research_units,
            max_researcher_iterations=max_researcher_iterations,
        )
    )
    research_sub_agent = {
        'name': 'research-agent',
        'description': 'Delegate research to the sub-agent researcher.',
        'system_prompt': RESEARCHER_INSTRUCTIONS.format(date=current_date),
        'tools': [tavily_search, think_tool],
    }
    _deep_research_agent = create_deep_agent(
        model=model,
        tools=[tavily_search, think_tool],
        system_prompt=instructions,
        subagents=[research_sub_agent],
    )
    return _deep_research_agent


@tool
def deep_research(query: str) -> str:
    """Perform deep research on a complex topic.
    Use this tool when you need to:
    - Research complex topics that require multiple sources
    - Analyze and synthesize information from the web
    - Create comprehensive reports or analyses
    - Answer questions that require in-depth investigation
    This tool uses multiple sub-agents to gather and analyze information.
    It may take longer than simple tools but provides thorough results.
    Args:
        query: The research question or topic to investigate
    Returns:
        Comprehensive research results as a string
    Examples:
        - "Research the latest trends in AI sales automation"
        - "Analyze the competitive landscape for CRM software in 2024"
        - "What are the best practices for B2B sales outreach?"
    """
    try:
        agent = _get_deep_research_agent()
    except Exception as e:
        return f'Error initializing deep research: {str(e)}. Make sure TAVILY_API_KEY is set.'
    try:
        result = agent.invoke({'messages': [{'role': 'user', 'content': query}]})
    except Exception as e:
        return f'Error during deep research: {str(e)}'
    messages_out = result.get('messages', [])
    if not messages_out:
        return 'No research results found.'
    last_message = messages_out[-1]
    if hasattr(last_message, 'content'):
        return last_message.content
    return str(last_message)


def create_deep_research_tool():
    """Create the deep research tool. Returns the deep_research tool function."""
    return deep_research


# ---------------------------------------------------------------------------
# Module relationship (for maintainers)
# ---------------------------------------------------------------------------
# This file is the BRIDGE: orchestrator imports agents.deep_research and uses
# the tool; this module imports from the deep_research/ package (prompts,
# tools). The deep_research/ directory holds the real implementation; both
# this file and deep_research/agent.py use it. Do not remove either side.
# ---------------------------------------------------------------------------


