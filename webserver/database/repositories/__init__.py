"""Async repositories for DB-backed domain operations.

Each repository is a thin module of free-functions that take an AsyncSession
plus domain arguments. We intentionally avoid class-based repositories to
keep call sites short and dependency wiring trivial.
"""

from database.repositories import chat_messages
from database.repositories import chat_sessions
from database.repositories import crm_audit
from database.repositories import deals


__all__ = [
    'chat_messages',
    'chat_sessions',
    'crm_audit',
    'deals',
]
