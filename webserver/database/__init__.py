"""Database package: async engine, session dependency, and ORM models."""

from database.connection import dispose_engine
from database.connection import get_db
from database.connection import get_engine
from database.connection import get_session_factory
from database.models import Base
from database.models import ChatMessage
from database.models import ChatSession
from database.models import CrmAuditLog
from database.models import Deal
from database.models import IntegrationCredential
from database.models import Lead
from database.models import LeadMessage


__all__ = [
    'Base',
    'ChatMessage',
    'ChatSession',
    'CrmAuditLog',
    'Deal',
    'IntegrationCredential',
    'Lead',
    'LeadMessage',
    'dispose_engine',
    'get_db',
    'get_engine',
    'get_session_factory',
]
