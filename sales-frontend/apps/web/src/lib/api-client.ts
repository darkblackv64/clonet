import { getSupabaseClient } from "@/lib/supabase/client";
import type {
  AdminProjectDetail,
  AdminProjectRow,
  AdminSummary,
  AuditRow,
  ContextItem,
  DealPage,
  OrgEventRow,
  ShareEmailProposal,
  CrmAuditStatus,
  CrmConfirmation,
  CrmProvider,
  DataSource,
  Deal,
  DealMember,
  Handoff,
  DealMemory,
  IntegrationProvider,
  IntegrationStatus,
  Lead,
  LeadBulkReplyCheckResult,
  LeadImportResult,
  LeadMessage,
  LeadMessageKind,
  LeadReplyCheckResult,
  LeadOutreachStats,
  LeadVerifyResult,
  LeadWithMessages,
  OrgFunction,
  OrgInfo,
  OrgInvite,
  OrgInviteCreated,
  OrgMemberInfo,
  OrgPermission,
  OAuthIntegrationProvider,
  ServiceAuthResponse,
  SessionResponse,
  SessionType,
  SessionWithMessages,
} from "@/lib/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function authHeaders(): Promise<Record<string, string>> {
  try {
    const supabase = getSupabaseClient();
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token;
    return token ? { Authorization: `Bearer ${token}` } : {};
  } catch {
    return {};
  }
}

/**
 * Send the browser to the login screen, preserving the current path so the
 * login flow can return here afterward.
 *
 * No-op outside the browser and when already on the login screen, to avoid
 * redirect loops (e.g. the Sidebar fetching while unauthenticated).
 */
export function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  const { pathname, search } = window.location;
  if (pathname.startsWith("/login")) return;
  const nextPath = encodeURIComponent(`${pathname}${search}`);
  window.location.assign(`/login?next=${nextPath}`);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (
    !headers.has("Content-Type") &&
    init.body &&
    !(init.body instanceof FormData)
  ) {
    // Leave FormData alone — the browser sets its own multipart boundary.
    headers.set("Content-Type", "application/json");
  }
  const auth = await authHeaders();
  for (const [key, value] of Object.entries(auth)) {
    headers.set(key, value);
  }

  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers,
  });

  if (response.status === 401) {
    redirectToLogin();
    throw new Error("Unauthorized");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const detail =
      data &&
      typeof data === "object" &&
      "detail" in data &&
      (data as { detail: unknown }).detail != null
        ? String((data as { detail: unknown }).detail)
        : `HTTP ${response.status}`;
    throw new Error(detail);
  }

  return data as T;
}

function toQuery(params: Record<string, string | number | undefined | null>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export const apiClient = {
  admin: {
    events(params?: { limit?: number; offset?: number }): Promise<{
      total: number;
      items: OrgEventRow[];
    }> {
      return request(
        `/api/v1/org/admin/events${toQuery({
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
    reassign(
      dealId: string,
      body: { to_user_id: string; note?: string | null }
    ): Promise<Handoff> {
      return request(`/api/v1/org/admin/projects/${dealId}/reassign`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    summary(): Promise<AdminSummary> {
      return request("/api/v1/org/admin/summary");
    },
    projects(params?: {
      owner_user_id?: string;
      quiet_only?: boolean;
      sort?: "quiet" | "recent";
      limit?: number;
      offset?: number;
    }): Promise<{ total: number; items: AdminProjectRow[] }> {
      return request(
        `/api/v1/org/admin/projects${toQuery({
          owner_user_id: params?.owner_user_id,
          quiet_only: params?.quiet_only ? "true" : undefined,
          sort: params?.sort,
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
    project(dealId: string): Promise<AdminProjectDetail> {
      return request(`/api/v1/org/admin/projects/${dealId}`);
    },
    audit(params?: {
      actor_user_id?: string;
      status?: CrmAuditStatus;
      limit?: number;
      offset?: number;
    }): Promise<{ total: number; items: AuditRow[] }> {
      return request(
        `/api/v1/org/admin/audit${toQuery({
          actor_user_id: params?.actor_user_id,
          status: params?.status,
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
  },
  org: {
    rename(name: string): Promise<OrgInfo> {
      return request("/api/v1/org", {
        method: "PATCH",
        body: JSON.stringify({ name }),
      });
    },
    removeMember(
      userId: string,
      reassignTo?: string
    ): Promise<{
      removed_user_id: string;
      reassigned_projects: number;
      reassigned_to: string;
      left_projects: number;
    }> {
      return request(
        `/api/v1/org/members/${userId}${toQuery({ reassign_to: reassignTo })}`,
        { method: "DELETE" }
      );
    },
    get(): Promise<OrgInfo> {
      return request("/api/v1/org");
    },
    listInvites(): Promise<OrgInvite[]> {
      return request("/api/v1/org/invites");
    },
    createInvite(body: {
      permission: OrgPermission;
      function: OrgFunction;
      invited_email?: string | null;
    }): Promise<OrgInviteCreated> {
      return request("/api/v1/org/invites", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    revokeInvite(inviteId: string): Promise<void> {
      return request(`/api/v1/org/invites/${inviteId}`, { method: "DELETE" });
    },
    acceptInvite(token: string): Promise<OrgInfo> {
      return request("/api/v1/org/invites/accept", {
        method: "POST",
        body: JSON.stringify({ token }),
      });
    },
    updateMember(
      userId: string,
      body: { permission?: OrgPermission; function?: OrgFunction }
    ): Promise<OrgMemberInfo> {
      return request(`/api/v1/org/members/${userId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
    },
  },
  crmConfirmations: {
    list(params?: {
      status?: CrmAuditStatus;
      session_id?: string;
      limit?: number;
      offset?: number;
    }): Promise<CrmConfirmation[]> {
      return request(
        `/api/v1/crm/confirmations${toQuery({
          status_filter: params?.status,
          session_id: params?.session_id,
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
    get(id: string): Promise<CrmConfirmation> {
      return request(`/api/v1/crm/confirmations/${id}`);
    },
    edit(id: string, payloadUpdates: Record<string, unknown>): Promise<CrmConfirmation> {
      return request(`/api/v1/crm/confirmations/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ payload_updates: payloadUpdates }),
      });
    },
    confirm(id: string): Promise<CrmConfirmation> {
      return request(`/api/v1/crm/confirmations/${id}/confirm`, {
        method: "POST",
      });
    },
    cancel(id: string): Promise<CrmConfirmation> {
      return request(`/api/v1/crm/confirmations/${id}/cancel`, {
        method: "POST",
      });
    },
  },

  deals: {
    page(params: {
      q?: string;
      view?: "all" | "mine" | "following" | "quiet";
      sort?: "recent" | "quiet";
      limit?: number;
      offset?: number;
    }): Promise<DealPage> {
      return request(
        `/api/v1/deals/page${toQuery({
          q: params.q,
          view: params.view,
          sort: params.sort,
          limit: params.limit,
          offset: params.offset,
        })}`
      );
    },
    context(dealId: string): Promise<ContextItem[]> {
      return request(`/api/v1/deals/${dealId}/context`);
    },
    removeContext(dealId: string, itemId: string): Promise<void> {
      return request(`/api/v1/deals/${dealId}/context/${itemId}`, {
        method: "DELETE",
      });
    },
    shareEmailContext(dealId: string, days = 30): Promise<ShareEmailProposal> {
      return request(`/api/v1/deals/${dealId}/context/share-email`, {
        method: "POST",
        body: JSON.stringify({ days }),
      });
    },
    members(dealId: string): Promise<DealMember[]> {
      return request(`/api/v1/deals/${dealId}/members`);
    },
    addMember(dealId: string, userId: string): Promise<DealMember[]> {
      return request(`/api/v1/deals/${dealId}/members`, {
        method: "POST",
        body: JSON.stringify({ user_id: userId }),
      });
    },
    removeMember(dealId: string, userId: string): Promise<void> {
      return request(`/api/v1/deals/${dealId}/members/${userId}`, {
        method: "DELETE",
      });
    },
    handoff(
      dealId: string,
      body: { to_user_id: string; note?: string | null }
    ): Promise<Handoff> {
      return request(`/api/v1/deals/${dealId}/handoff`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    handoffs(dealId: string): Promise<Handoff[]> {
      return request(`/api/v1/deals/${dealId}/handoffs`);
    },
    list(params?: { limit?: number; offset?: number }): Promise<Deal[]> {
      return request(
        `/api/v1/deals${toQuery({
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
    get(dealId: string): Promise<Deal> {
      return request(`/api/v1/deals/${dealId}`);
    },
    create(body: {
      name: string;
      company_name?: string | null;
      external_crm?: CrmProvider | null;
      external_id?: string | null;
      data_sources?: DataSource[];
    }): Promise<Deal> {
      return request("/api/v1/deals", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    update(
      dealId: string,
      body: {
        name?: string;
        company_name?: string | null;
        external_crm?: CrmProvider | null;
        external_id?: string | null;
        data_sources?: DataSource[];
      }
    ): Promise<Deal> {
      return request(`/api/v1/deals/${dealId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
    },
    delete(dealId: string): Promise<void> {
      return request(`/api/v1/deals/${dealId}`, { method: "DELETE" });
    },
    availableSources(): Promise<DataSource[]> {
      return request("/api/v1/deals/available-sources");
    },
    refreshMemory(dealId: string): Promise<DealMemory> {
      return request(`/api/v1/deals/${dealId}/memory/refresh`, {
        method: "POST",
      });
    },
  },

  sessions: {
    list(params?: {
      type?: SessionType | string;
      deal_id?: string;
      limit?: number;
      offset?: number;
    }): Promise<SessionResponse[]> {
      return request(
        `/api/v1/chat/sessions${toQuery({
          type: params?.type,
          deal_id: params?.deal_id,
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
    get(sessionId: string): Promise<SessionWithMessages> {
      return request(`/api/v1/chat/sessions/${sessionId}`);
    },
    create(body: {
      type: SessionType;
      deal_id?: string | null;
      title?: string | null;
    }): Promise<SessionResponse> {
      return request("/api/v1/chat/sessions", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    update(
      sessionId: string,
      body: { title?: string | null }
    ): Promise<SessionResponse> {
      return request(`/api/v1/chat/sessions/${sessionId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
    },
    delete(sessionId: string): Promise<void> {
      return request(`/api/v1/chat/sessions/${sessionId}`, {
        method: "DELETE",
      });
    },
  },

  leads: {
    import(file: File): Promise<LeadImportResult> {
      const form = new FormData();
      form.append("file", file);
      return request("/api/v1/leads/import", { method: "POST", body: form });
    },
    list(params?: { status?: string; limit?: number; offset?: number }): Promise<Lead[]> {
      return request(
        `/api/v1/leads${toQuery({
          status_filter: params?.status,
          limit: params?.limit,
          offset: params?.offset,
        })}`
      );
    },
    get(leadId: string): Promise<LeadWithMessages> {
      return request(`/api/v1/leads/${leadId}`);
    },
    stats(): Promise<LeadOutreachStats> {
      return request("/api/v1/leads/stats");
    },
    verify(): Promise<LeadVerifyResult> {
      return request("/api/v1/leads/verify", { method: "POST" });
    },
    prioritize(): Promise<Lead[]> {
      return request("/api/v1/leads/prioritize", { method: "POST" });
    },
    enrich(leadId: string): Promise<Lead> {
      return request(`/api/v1/leads/${leadId}/enrich`, { method: "POST" });
    },
    draft(leadId: string, kind: LeadMessageKind = "initial"): Promise<LeadMessage> {
      return request(`/api/v1/leads/${leadId}/draft`, {
        method: "POST",
        body: JSON.stringify({ kind }),
      });
    },
    doNotContact(leadId: string): Promise<Lead> {
      return request(`/api/v1/leads/${leadId}/do-not-contact`, { method: "POST" });
    },
    decide(leadId: string, action: "stop" | "continue"): Promise<Lead> {
      return request(`/api/v1/leads/${leadId}/decision`, {
        method: "POST",
        body: JSON.stringify({ action }),
      });
    },
    checkReplies(leadId: string): Promise<LeadReplyCheckResult> {
      return request(`/api/v1/leads/${leadId}/check-replies`, { method: "POST" });
    },
    checkAllReplies(): Promise<LeadBulkReplyCheckResult> {
      return request("/api/v1/leads/check-replies", { method: "POST" });
    },
    convertToDeal(leadId: string): Promise<Deal> {
      return request(`/api/v1/leads/${leadId}/convert-to-deal`, { method: "POST" });
    },
    delete(leadId: string): Promise<void> {
      return request(`/api/v1/leads/${leadId}`, { method: "DELETE" });
    },
  },

  integrations: {
    status(provider: IntegrationProvider): Promise<IntegrationStatus> {
      return request(`/api/v1/integrations/${provider}/status`);
    },
    authUrl(provider: OAuthIntegrationProvider): Promise<ServiceAuthResponse> {
      return request(`/api/v1/integrations/${provider}/auth`);
    },
    disconnect(provider: IntegrationProvider): Promise<unknown> {
      return request(`/api/v1/integrations/${provider}/disconnect`, {
        method: "POST",
      });
    },
    connectStripe(apiKey: string): Promise<{ email: string | null }> {
      return request("/api/v1/integrations/stripe/connect", {
        method: "POST",
        body: JSON.stringify({ api_key: apiKey }),
      });
    },
  },
};

export default apiClient;
