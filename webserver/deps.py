from functools import lru_cache

from agents.orchestrator import create_orchestrator_agent
from auth.supabase import CurrentUser
from auth.supabase import get_current_user
from auth.supabase import get_optional_user
from config import get_llm
from database.connection import get_db


__all__ = [
    'CurrentUser',
    'get_current_user',
    'get_db',
    'get_optional_user',
    'get_orchestrator',
]


@lru_cache
def get_orchestrator():
    """Return the lazily-instantiated orchestrator agent singleton."""
    llm = get_llm()
    return create_orchestrator_agent(model=llm)
