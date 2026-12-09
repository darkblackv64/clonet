import type { CrmConfirmation } from "@/lib/types";

export type ToolCallStatus = "pending" | "completed" | "error" | string;
export type SubAgentStatus = "pending" | "active" | "completed" | string;

export interface ToolCall {
  id: string;
  name: string;
  args?: Record<string, unknown>;
  result?: string;
  status?: ToolCallStatus;
}

export interface SubAgent {
  id: string;
  subAgentName: string;
  status: SubAgentStatus;
  input?: unknown;
  output?: unknown;
}

export interface DeepAgentMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolCalls?: ToolCall[];
  subAgents?: SubAgent[];
  confirmations?: CrmConfirmation[];
  /** Who wrote it in a shared project chat (user messages only). */
  author_user_id?: string | null;
  created_at: string;
}
