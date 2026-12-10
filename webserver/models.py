from datetime import datetime
from typing import Any
from typing import Literal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field


SessionType = Literal['deal', 'general']
MessageRole = Literal['user', 'assistant', 'system', 'tool']
CrmProvider = Literal['hubspot', 'salesforce']
DataSource = Literal['hubspot', 'salesforce', 'gmail', 'slack']
ALLOWED_DATA_SOURCES: tuple[DataSource, ...] = ('hubspot', 'salesforce', 'gmail', 'slack')
CrmAuditStatus = Literal['pending', 'confirmed', 'executed', 'failed', 'cancelled']
CrmWriteProvider = Literal['hubspot', 'salesforce', 'notion', 'calendar', 'gmail', 'clonett']

LeadStatus = Literal[
    'new', 'invalid_email', 'ready', 'drafted', 'pending_approval',
    'sent', 'replied', 'bounced', 'do_not_contact', 'closed', 'converted',
    'awaiting_decision',
]
LeadMessageDirection = Literal['outbound', 'inbound']
LeadMessageKind = Literal['initial', 'followup', 'reply']
LeadMessageStatus = Literal['draft', 'pending_approval', 'sent', 'cancelled', 'received']


class _OrmModel(BaseModel):
    """Base class for response models that load from SQLAlchemy rows."""
    model_config = ConfigDict(from_attributes=True)


# ---------- Deals ----------

class DealCreate(BaseModel):
    """Payload to create a new deal."""
    name: str = Field(..., min_length=1, max_length=200)
    company_name: Optional[str] = Field(default=None, max_length=200)
    external_crm: Optional[CrmProvider] = None
    external_id: Optional[str] = Field(default=None, max_length=200)
    data_sources: list[DataSource] = Field(default_factory=list)


class DealUpdate(BaseModel):
    """Partial update payload for a deal."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    company_name: Optional[str] = Field(default=None, max_length=200)
    external_crm: Optional[CrmProvider] = None
    external_id: Optional[str] = Field(default=None, max_length=200)
    data_sources: Optional[list[DataSource]] = None


class DealResponse(_OrmModel):
    id: UUID
    user_id: UUID
    name: str
    company_name: Optional[str] = None
    external_crm: Optional[str] = None
    external_id: Optional[str] = None
    data_sources: list[str] = Field(default_factory=list)
    memory: Optional[dict[str, Any]] = None
    memory_updated_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    last_contacted_at: Optional[datetime] = None
    # Team fields: the caller's role on this deal, who owns it now, and how
    # many people work it. `user_id` above stays the original creator.
    my_role: Optional[Literal['owner', 'collaborator']] = None
    owner_user_id: Optional[UUID] = None
    member_count: int = 1


class DealMemoryResponse(BaseModel):
    """Snapshot of a deal's memory for the UI sidebar."""
    deal_id: UUID
    memory: Optional[dict[str, Any]] = None
    memory_updated_at: Optional[datetime] = None
    data_sources: list[str] = Field(default_factory=list)
    # Sources that could not be refreshed with the caller's own accounts; their
    # previous data was kept (see services.deal_memory.merge_refresh).
    warnings: list[str] = Field(default_factory=list)

# ---------- Sessions ----------

class SessionCreate(BaseModel):
    """Payload to create a new chat session."""
    type: SessionType = 'general'
    deal_id: Optional[UUID] = None
    title: Optional[str] = Field(default=None, max_length=200)


class SessionUpdate(BaseModel):
    """Payload to rename an existing session. Only `title` is editable for now."""
    title: Optional[str] = Field(default=None, max_length=200)


class SessionResponse(_OrmModel):
    id: UUID
    user_id: UUID
    deal_id: Optional[UUID] = None
    type: str
    title: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class MessageResponse(_OrmModel):
    id: UUID
    session_id: UUID
    role: str
    content: str
    tool_calls: Optional[list[dict[str, Any]]] = None
    # Who wrote it in a shared deal chat; None for the assistant and for
    # messages written before teams existed.
    author_user_id: Optional[UUID] = None
    created_at: datetime


class SessionWithMessages(SessionResponse):
    messages: list[MessageResponse] = Field(default_factory=list)


# ---------- Chat ----------

class ChatRequest(BaseModel):
    session_id: Optional[UUID] = None
    message: str = Field(..., min_length=1, max_length=10_000)
    deal_id: Optional[UUID] = None
    session_type: SessionType = 'general'


# ---------- CRM write confirmations ----------

class CrmConfirmationEnvelope(_OrmModel):
    """Confirmation card payload shown next to an assistant message.

    Emitted when the agent queued one or more CRM writes during the turn.
    The UI renders a confirm/cancel card; clicking confirm hits
    `POST /api/v1/crm/confirmations/{id}/confirm`.
    """

    id: UUID
    user_id: UUID
    session_id: Optional[UUID] = None
    deal_id: Optional[UUID] = None
    lead_id: Optional[UUID] = None
    provider: CrmWriteProvider
    action: str
    status: CrmAuditStatus
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    result: Optional[dict[str, Any]] = None
    # Review notes on a pending outreach draft (unfilled placeholders, filler
    # phrases, length). Recomputed on every response, so an edit is re-checked.
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CrmConfirmationEditRequest(BaseModel):
    """Request body for PATCH /api/v1/crm/confirmations/{id}.

    Only a per-(provider, action) allowlist of fields can be edited --
    see services.crm_proposals.EDITABLE_PAYLOAD_FIELDS. A field outside
    that allowlist (e.g. an email's `to` address) is rejected with 400
    rather than silently ignored.
    """

    payload_updates: dict[str, Any]


class ChatResponse(BaseModel):
    session_id: UUID
    message: str
    created_at: datetime
    confirmation_required: list[CrmConfirmationEnvelope] = Field(default_factory=list)
    integration_connect_requested: list[str] = Field(default_factory=list)


# ---------- Leads pipeline ----------

class LeadResponse(_OrmModel):
    id: UUID
    user_id: UUID
    name: str
    company_name: Optional[str] = None
    email: str
    phone: Optional[str] = None
    timezone: Optional[str] = None
    source: str
    status: LeadStatus
    review_decision: Optional[Literal['stopped', 'continued']] = None
    deal_id: Optional[UUID] = None
    verification: Optional[dict[str, Any]] = None
    research: Optional[dict[str, Any]] = None
    research_updated_at: Optional[datetime] = None
    priority_score: Optional[float] = None
    last_contacted_at: Optional[datetime] = None
    gmail_thread_id: Optional[str] = None
    last_reply_checked_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class LeadMessageResponse(_OrmModel):
    id: UUID
    lead_id: UUID
    direction: LeadMessageDirection
    kind: LeadMessageKind
    subject: Optional[str] = None
    body: str
    status: LeadMessageStatus
    crm_audit_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime


class LeadWithMessages(LeadResponse):
    messages: list[LeadMessageResponse] = Field(default_factory=list)


class LeadImportSkip(BaseModel):
    """One row from the uploaded CSV that didn't become a lead, and why."""
    row_number: int
    reason: str
    raw_row: dict[str, Any] = Field(default_factory=dict)


class LeadImportResult(BaseModel):
    """Summary of a CSV backlog import — MECE over every input row."""
    imported: list[LeadResponse] = Field(default_factory=list)
    duplicates: int = 0
    skipped: list[LeadImportSkip] = Field(default_factory=list)
    total_rows: int = 0


class LeadOutreachStats(BaseModel):
    """Outreach results, counted per lead. Every count is a subset of `contacted`."""
    contacted: int
    replied: int
    positive: int
    negative: int
    opted_out: int
    bounced: int
    followups_sent: int


class LeadVerifyResult(BaseModel):
    """Outcome of running verification over one batch of leads."""
    checked: int
    valid: int
    invalid: int
    leads: list[LeadResponse] = Field(default_factory=list)


class LeadReplyCheckResult(BaseModel):
    """Outcome of checking a lead's thread for new replies."""
    new_messages: list[LeadMessageResponse] = Field(default_factory=list)
    lead: LeadResponse


class LeadBulkReplyCheckResult(BaseModel):
    """Outcome of checking every `sent` lead's thread for new replies."""
    leads_checked: int
    leads_with_new_replies: int


class LeadDecisionRequest(BaseModel):
    """The rep's call on a lead paused after a reply that read as a "no"."""
    action: Literal['stop', 'continue']


class LeadDraftRequest(BaseModel):
    kind: LeadMessageKind = 'initial'


# ---------- Health / integrations ----------

class HealthResponse(BaseModel):
    status: str
    timestamp: str
    database: str
    agent: str


class ServiceAuthResponse(BaseModel):
    authorization_url: str
    state: str


class ServiceStatusResponse(BaseModel):
    connected: bool
    email: Optional[str] = None


# ---------- Teams (docs/12-multiplayer-team-model-plan.md) ----------

OrgPermission = Literal['admin', 'member']
OrgFunction = Literal['sdr', 'bdr', 'ae', 'cs', 'founder', 'manager', 'other']


class OrgMemberResponse(BaseModel):
    user_id: UUID
    email: Optional[str] = None
    permission: OrgPermission
    function: OrgFunction
    is_me: bool = False


class OrgResponse(BaseModel):
    id: UUID
    name: str
    my_permission: OrgPermission
    my_function: OrgFunction
    members: list[OrgMemberResponse]


class InviteCreate(BaseModel):
    permission: OrgPermission = 'member'
    function: OrgFunction = 'other'
    invited_email: Optional[str] = Field(default=None, max_length=320)


class InviteSummary(_OrmModel):
    id: UUID
    invited_email: Optional[str] = None
    permission: OrgPermission
    function: OrgFunction
    expires_at: datetime
    created_at: datetime


class InviteCreated(InviteSummary):
    # The raw token is returned once, here, and never stored in readable form.
    token: str
    join_path: str


class InviteAccept(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class MemberUpdate(BaseModel):
    permission: Optional[OrgPermission] = None
    function: Optional[OrgFunction] = None


# ---------- Shared Projects (docs/12, phase 3) ----------

class DealMemberResponse(BaseModel):
    user_id: UUID
    email: Optional[str] = None
    function: Optional[OrgFunction] = None
    role: Literal['owner', 'collaborator']
    is_me: bool = False


class DealMemberAdd(BaseModel):
    user_id: UUID


class HandoffCreate(BaseModel):
    to_user_id: UUID
    note: Optional[str] = Field(default=None, max_length=2000)


class HandoffResponse(_OrmModel):
    id: UUID
    deal_id: UUID
    from_user_id: UUID
    to_user_id: UUID
    note: Optional[str] = None
    packet: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


# ---------- Admin overview (docs/12, phase 4) ----------

class AdminProjectRow(BaseModel):
    id: UUID
    name: str
    company_name: Optional[str] = None
    external_crm: Optional[str] = None
    owner_user_id: Optional[UUID] = None
    owner_email: Optional[str] = None
    owner_function: Optional[OrgFunction] = None
    member_count: int
    last_activity_at: datetime
    is_quiet: bool
    last_handoff_at: Optional[datetime] = None
    created_at: datetime


class AdminProjectList(BaseModel):
    total: int
    items: list[AdminProjectRow]


class AdminOwnerBreakdown(BaseModel):
    user_id: Optional[UUID] = None
    email: Optional[str] = None
    function: Optional[OrgFunction] = None
    projects: int
    quiet: int


class AdminSummary(BaseModel):
    projects: int
    quiet: int
    handed_off_last_30_days: int
    quiet_after_days: int
    by_owner: list[AdminOwnerBreakdown]


class AdminProjectDetail(BaseModel):
    id: UUID
    name: str
    company_name: Optional[str] = None
    external_crm: Optional[str] = None
    data_sources: list[str] = Field(default_factory=list)
    memory: Optional[dict[str, Any]] = None
    memory_updated_at: Optional[datetime] = None
    created_at: datetime
    last_activity_at: datetime
    is_quiet: bool
    members: list[DealMemberResponse]
    handoffs: list[HandoffResponse]


class AuditRow(BaseModel):
    id: UUID
    actor_user_id: UUID
    actor_email: Optional[str] = None
    provider: str
    action: str
    status: CrmAuditStatus
    deal_id: Optional[UUID] = None
    deal_name: Optional[str] = None
    created_at: datetime


class AuditList(BaseModel):
    total: int
    items: list[AuditRow]


class MemberRemoved(BaseModel):
    removed_user_id: UUID
    reassigned_projects: int
    reassigned_to: UUID
    left_projects: int


class OrgRename(BaseModel):
    name: str = Field(min_length=1, max_length=80)


# ---------- Shared project context ----------

class ContextItemResponse(BaseModel):
    id: UUID
    author_user_id: Optional[UUID] = None
    author_name: Optional[str] = None
    source: str
    kind: str
    occurred_at: datetime
    counterpart: Optional[str] = None
    summary: str
    created_at: datetime
    is_mine: bool = False


class ShareEmailRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=180)


class ShareEmailProposal(BaseModel):
    """Either a confirmation card to approve, or a plain reason there is nothing to share."""
    empty: bool = False
    message: Optional[str] = None
    confirmation: Optional[CrmConfirmationEnvelope] = None


# ---------- Team change log ----------

class OrgEventRow(BaseModel):
    id: UUID
    kind: str
    created_at: datetime
    actor_user_id: Optional[UUID] = None
    actor_email: Optional[str] = None
    subject_user_id: Optional[UUID] = None
    subject_email: Optional[str] = None
    detail: dict[str, Any] = Field(default_factory=dict)


class OrgEventList(BaseModel):
    total: int
    items: list[OrgEventRow]


class DealPageCounts(BaseModel):
    all: int
    mine: int
    following: int
    quiet: int


class DealPage(BaseModel):
    """One page of a person's Projects, filtered and sorted by the server."""
    total: int
    counts: DealPageCounts
    items: list[DealResponse]
