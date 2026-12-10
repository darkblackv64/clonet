export type SessionType = "deal" | "general";
export type MessageRole = "user" | "assistant" | "system" | "tool";
export type CrmProvider = "hubspot" | "salesforce";
export type DataSource = "hubspot" | "salesforce" | "gmail" | "slack";
export type CrmAuditStatus =
  | "pending"
  | "confirmed"
  | "executed"
  | "failed"
  | "cancelled";
export type CrmWriteProvider =
  | "hubspot"
  | "salesforce"
  | "notion"
  | "calendar"
  | "gmail";

export type IntegrationProvider =
  | "hubspot"
  | "salesforce"
  | "calendar"
  | "gmail"
  | "drive"
  | "slack"
  | "notion"
  | "stripe";

export type OAuthIntegrationProvider = Exclude<IntegrationProvider, "stripe">;

export interface Deal {
  id: string;
  user_id: string;
  name: string;
  company_name: string | null;
  external_crm: string | null;
  external_id: string | null;
  data_sources: string[];
  memory: Record<string, unknown> | null;
  memory_updated_at: string | null;
  created_at: string;
  updated_at: string;
  last_contacted_at: string | null;
  /** Your role on this project, who owns it now, and how many people work it. */
  my_role?: "owner" | "collaborator" | null;
  owner_user_id?: string | null;
  member_count?: number;
}

export interface DealMember {
  user_id: string;
  email: string | null;
  function: OrgFunction | null;
  role: "owner" | "collaborator";
  is_me: boolean;
}

export interface Handoff {
  id: string;
  deal_id: string;
  from_user_id: string;
  to_user_id: string;
  note: string | null;
  packet: Record<string, unknown>;
  created_at: string;
}

export interface DealMemory {
  deal_id: string;
  memory: Record<string, unknown> | null;
  memory_updated_at: string | null;
  data_sources: string[];
  /** Sources that could not be refreshed with your own accounts (previous data kept). */
  warnings?: string[];
}

export interface SessionResponse {
  id: string;
  user_id: string;
  deal_id: string | null;
  type: SessionType | string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  session_id: string;
  role: MessageRole | string;
  content: string;
  tool_calls?: Record<string, unknown>[] | null;
  /** Who wrote it in a shared project chat; null for the assistant. */
  author_user_id?: string | null;
  created_at: string;
}

export interface SessionWithMessages extends SessionResponse {
  messages: Message[];
}

export interface CrmConfirmation {
  id: string;
  user_id: string;
  session_id: string | null;
  deal_id: string | null;
  lead_id: string | null;
  provider: CrmWriteProvider | string;
  action: string;
  status: CrmAuditStatus;
  summary: string;
  payload: Record<string, unknown>;
  result: Record<string, unknown> | null;
  /** Review notes on a pending outreach draft; rechecked after every edit. */
  warnings?: string[];
  created_at: string;
  updated_at: string;
}

// ---------- Leads pipeline ----------

export type LeadStatus =
  | "new"
  | "invalid_email"
  | "ready"
  | "drafted"
  | "pending_approval"
  | "sent"
  | "replied"
  | "bounced"
  | "do_not_contact"
  | "closed"
  | "converted"
  | "awaiting_decision";

export type LeadMessageDirection = "outbound" | "inbound";
export type LeadMessageKind = "initial" | "followup" | "reply";
export type LeadMessageStatus =
  | "draft"
  | "pending_approval"
  | "sent"
  | "cancelled"
  | "received";
export interface Lead {
  id: string;
  user_id: string;
  name: string;
  company_name: string | null;
  email: string;
  phone: string | null;
  source: string;
  status: LeadStatus;
  review_decision: "stopped" | "continued" | null;
  deal_id: string | null;
  verification: Record<string, unknown> | null;
  research: { summary?: string; error?: string; generated_at?: string } | null;
  research_updated_at: string | null;
  priority_score: number | null;
  last_contacted_at: string | null;
  gmail_thread_id: string | null;
  last_reply_checked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface LeadMessage {
  id: string;
  lead_id: string;
  direction: LeadMessageDirection;
  kind: LeadMessageKind;
  subject: string | null;
  body: string;
  status: LeadMessageStatus;
  crm_audit_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface LeadWithMessages extends Lead {
  messages: LeadMessage[];
}

export interface LeadImportSkip {
  row_number: number;
  reason: string;
  raw_row: Record<string, unknown>;
}

export interface LeadImportResult {
  imported: Lead[];
  duplicates: number;
  skipped: LeadImportSkip[];
  total_rows: number;
}

/** Outreach results, counted per lead; every count is a subset of `contacted`. */
export interface LeadOutreachStats {
  contacted: number;
  replied: number;
  positive: number;
  negative: number;
  opted_out: number;
  bounced: number;
  followups_sent: number;
}

export interface LeadVerifyResult {
  checked: number;
  valid: number;
  invalid: number;
  leads: Lead[];
}

export interface LeadReplyCheckResult {
  new_messages: LeadMessage[];
  lead: Lead;
}

export interface LeadBulkReplyCheckResult {
  leads_checked: number;
  leads_with_new_replies: number;
}

export interface IntegrationStatus {
  connected: boolean;
  email: string | null;
}

export interface ServiceAuthResponse {
  authorization_url: string;
  state: string;
}

// ---------- Teams ----------

export type OrgPermission = "admin" | "member";
export type OrgFunction =
  | "sdr"
  | "bdr"
  | "ae"
  | "cs"
  | "founder"
  | "manager"
  | "other";

export const ORG_FUNCTIONS: readonly { value: OrgFunction; label: string }[] = [
  { value: "sdr", label: "SDR" },
  { value: "bdr", label: "BDR" },
  { value: "ae", label: "Account executive" },
  { value: "cs", label: "Customer success" },
  { value: "founder", label: "Founder / head of revenue" },
  { value: "manager", label: "Head of sales / manager" },
  { value: "other", label: "Other" },
];

export interface OrgMemberInfo {
  user_id: string;
  email: string | null;
  permission: OrgPermission;
  function: OrgFunction;
  is_me: boolean;
}

export interface OrgInfo {
  id: string;
  name: string;
  my_permission: OrgPermission;
  my_function: OrgFunction;
  members: OrgMemberInfo[];
}

export interface OrgInvite {
  id: string;
  invited_email: string | null;
  permission: OrgPermission;
  function: OrgFunction;
  expires_at: string;
  created_at: string;
}

export interface OrgInviteCreated extends OrgInvite {
  token: string;
  join_path: string;
}

// ---------- Admin overview ----------

export interface AdminProjectRow {
  id: string;
  name: string;
  company_name: string | null;
  external_crm: string | null;
  owner_user_id: string | null;
  owner_email: string | null;
  owner_function: OrgFunction | null;
  member_count: number;
  last_activity_at: string;
  is_quiet: boolean;
  last_handoff_at: string | null;
  created_at: string;
}

export interface AdminOwnerBreakdown {
  user_id: string | null;
  email: string | null;
  function: OrgFunction | null;
  projects: number;
  quiet: number;
}

export interface AdminSummary {
  projects: number;
  quiet: number;
  handed_off_last_30_days: number;
  quiet_after_days: number;
  by_owner: AdminOwnerBreakdown[];
}

export interface AdminProjectDetail {
  id: string;
  name: string;
  company_name: string | null;
  external_crm: string | null;
  data_sources: string[];
  memory: Record<string, unknown> | null;
  memory_updated_at: string | null;
  created_at: string;
  last_activity_at: string;
  is_quiet: boolean;
  members: DealMember[];
  handoffs: Handoff[];
}

export interface AuditRow {
  id: string;
  actor_user_id: string;
  actor_email: string | null;
  provider: string;
  action: string;
  status: CrmAuditStatus;
  deal_id: string | null;
  deal_name: string | null;
  created_at: string;
}

// ---------- Shared project context, team log, paging ----------

export interface ContextItem {
  id: string;
  author_user_id: string | null;
  author_name: string | null;
  source: string;
  kind: string;
  occurred_at: string;
  counterpart: string | null;
  summary: string;
  created_at: string;
  is_mine: boolean;
}

export interface ShareEmailProposal {
  empty: boolean;
  message: string | null;
  confirmation: CrmConfirmation | null;
}

export interface OrgEventRow {
  id: string;
  kind: string;
  created_at: string;
  actor_user_id: string | null;
  actor_email: string | null;
  subject_user_id: string | null;
  subject_email: string | null;
  detail: Record<string, unknown>;
}

export interface DealPageCounts {
  all: number;
  mine: number;
  following: number;
  quiet: number;
}

export interface DealPage {
  total: number;
  counts: DealPageCounts;
  items: Deal[];
}
