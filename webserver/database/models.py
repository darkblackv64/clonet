from datetime import datetime
from typing import Any
from typing import Optional
from uuid import UUID
from uuid import uuid4

from sqlalchemy import CheckConstraint
from sqlalchemy import DateTime
from sqlalchemy import ForeignKey
from sqlalchemy import Text
from sqlalchemy import UniqueConstraint
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column


class Base(DeclarativeBase):
    """Declarative base for every ORM model in this project."""


class Deal(Base):
    """One row per deal the rep is working on."""

    __tablename__ = 'deals'

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    org_id: Mapped[Optional[UUID]] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    company_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    external_crm: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    memory: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    memory_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stale_notified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_notified_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default='[]'
    )
    data_sources: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default='[]'
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChatSession(Base):
    """Chat session (deal-scoped or general)."""

    __tablename__ = 'chat_sessions'
    __table_args__ = (
        CheckConstraint("type IN ('deal', 'general')", name='chat_sessions_type_check'),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    deal_id: Mapped[Optional[UUID]] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('deals.id', ondelete='CASCADE'),
        nullable=True,
        index=True,
    )
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChatMessage(Base):
    """Single chat message inside a `ChatSession`."""

    __tablename__ = 'chat_messages'
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant', 'system', 'tool')",
            name='chat_messages_role_check',
        ),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('chat_sessions.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Who wrote it in a shared deal chat; NULL = the assistant.
    author_user_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    tool_calls: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class IntegrationCredential(Base):
    """OAuth / API-key credentials per (user, provider)."""

    __tablename__ = 'integration_credentials'
    __table_args__ = (
        UniqueConstraint('user_id', 'provider', name='uq_integration_user_provider'),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    access_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refresh_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    user_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    scope: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extra: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CrmAuditLog(Base):
    """Audit row for every CRM write proposed or executed by the agent.

    Also doubles as the approval gate for outreach sends (provider='gmail',
    action='send_email', `lead_id` set) — see `Lead` / `LeadMessage` below.
    """

    __tablename__ = 'crm_audit_log'
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'executed', 'failed', 'cancelled')",
            name='crm_audit_status_check',
        ),
    )
    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    org_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True, index=True)
    deal_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    lead_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True, index=True)
    session_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------- Leads pipeline ----------


class Lead(Base):
    """One row per backlog contact in the proactive outreach pipeline."""

    __tablename__ = 'leads'
    __table_args__ = (
        UniqueConstraint('user_id', 'email', name='uq_leads_user_email'),
        CheckConstraint(
            "status IN ('new', 'invalid_email', 'ready', 'drafted', 'pending_approval', "
            "'sent', 'replied', 'bounced', 'do_not_contact', 'closed', 'converted', "
            "'awaiting_decision')",
            name='leads_status_check',
        ),
        CheckConstraint("source IN ('csv', 'manual')", name='leads_source_check'),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    company_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timezone: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default='csv')
    raw_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default='{}')
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default='new')
    review_decision: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    deal_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True, index=True)
    verification: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    research: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    research_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    priority_score: Mapped[Optional[float]] = mapped_column(nullable=True)
    last_contacted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    gmail_thread_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    last_reply_checked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LeadMessage(Base):
    """One message (draft, sent outbound, or inbound reply) in a lead's thread."""

    __tablename__ = 'lead_messages'
    __table_args__ = (
        CheckConstraint("direction IN ('outbound', 'inbound')", name='lead_messages_direction_check'),
        CheckConstraint(
            "kind IN ('initial', 'followup', 'reply')", name='lead_messages_kind_check'
        ),
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'sent', 'cancelled', 'received')",
            name='lead_messages_status_check',
        ),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    lead_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('leads.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default='draft')
    crm_audit_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    gmail_message_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------- Multiplayer teams (see docs/12-multiplayer-team-model-plan.md) ----------

ORG_PERMISSIONS = ('admin', 'member')
ORG_FUNCTIONS = ('sdr', 'bdr', 'ae', 'cs', 'founder', 'manager', 'other')
DEAL_ROLES = ('owner', 'collaborator')


class Organization(Base):
    """A team's workspace. Every user belongs to exactly one in v1."""

    __tablename__ = 'organizations'

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OrgMember(Base):
    """A user inside an org. `permission` grants access; `function` is a label only."""

    __tablename__ = 'org_members'
    __table_args__ = (
        UniqueConstraint('org_id', 'user_id', name='uq_org_members_org_user'),
        UniqueConstraint('user_id', name='uq_org_members_user'),
        CheckConstraint("permission IN ('admin', 'member')", name='org_members_permission_check'),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    org_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    permission: Mapped[str] = mapped_column(Text, nullable=False, server_default='member')
    function: Mapped[str] = mapped_column(Text, nullable=False, server_default='other')
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OrgInvite(Base):
    """An invite link. Only the SHA-256 hash of the token is stored."""

    __tablename__ = 'org_invites'

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    org_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('organizations.id', ondelete='CASCADE'),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    invited_email: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    permission: Mapped[str] = mapped_column(Text, nullable=False, server_default='member')
    function: Mapped[str] = mapped_column(Text, nullable=False, server_default='other')
    created_by: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DealMember(Base):
    """Who works a deal. Exactly one `owner`; any number of collaborators."""

    __tablename__ = 'deal_members'
    __table_args__ = (
        UniqueConstraint('deal_id', 'user_id', name='uq_deal_members_deal_user'),
        CheckConstraint("role IN ('owner', 'collaborator')", name='deal_members_role_check'),
    )

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    deal_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('deals.id', ondelete='CASCADE'),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False, index=True)
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default='collaborator')
    added_by: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DealHandoff(Base):
    """One recorded handoff of a deal from one person to another."""

    __tablename__ = 'deal_handoffs'

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    deal_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey('deals.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    from_user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    to_user_id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), nullable=False)
    packet: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default='{}')
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------- Shared project context + team log (migration 013) ----------

CONTEXT_SOURCES = ('gmail', 'slack', 'calendar', 'note')
CONTEXT_KINDS = ('email', 'commitment', 'question', 'decision', 'risk', 'note')


class DealContextItem(Base):
    """A short summary a person chose to share about a Project from their own
    email or Slack. Never the message itself."""

    __tablename__ = 'deal_context_items'

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    deal_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey('deals.id', ondelete='CASCADE'), nullable=False, index=True
    )
    author_user_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default='email')
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    counterpart: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OrgEvent(Base):
    """One entry in the team change log (joins, removals, role changes, ...)."""

    __tablename__ = 'org_events'

    id: Mapped[UUID] = mapped_column(PgUUID(as_uuid=True), primary_key=True, default=uuid4)
    org_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False
    )
    actor_user_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    subject_user_id: Mapped[Optional[UUID]] = mapped_column(PgUUID(as_uuid=True), nullable=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default='{}')
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
