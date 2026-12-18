import type {
  AcademicProfile,
  ApprovalMode,
  ArtifactItem,
  AssignmentBrief,
  AuthUser,
  AvailableModelsResponse,
  BriefParseResponse,
  CitationStyleType,
  CLIQuotaResponse,
  CLIStatusResponse,
  DisciplineType,
  DraftSectionStatus,
  HealthInfo,
  LLMProviderType,
  MemoryDisciplineType,
  MemoryStatusType,
  ModelSettingsInfo,
  ReviewDimension,
  ReviewIssue,
  ReviewIssueStatus,
  RubricItem,
  SaveModelSettingsPayload,
  ScenarioType,
  SectionDraftRecord,
  SessionListItem,
  SessionState,
  TextbookCandidate,
  TextbookImportResponse,
  TextbookSearchResponse,
  UploadedFileItem,
  WritingMemoryItem,
} from "./types";

const TOKEN_KEY = "cpw_jwt_token";

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setStoredToken(token: string): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let detail = `请求失败 (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<HealthInfo>("/api/health"),

  register: (payload: { username: string; password: string; student_id?: string; email?: string }) =>
    apiFetch<{ token: string; user: AuthUser }>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { username: string; password: string }) =>
    apiFetch<{ token: string; user: AuthUser }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  desktopLogin: () =>
    apiFetch<{ token: string; user: AuthUser }>("/api/auth/desktop", {
      method: "POST",
    }),

  guestLogin: () =>
    apiFetch<{ token: string; user: AuthUser }>("/api/auth/guest", {
      method: "POST",
    }),

  me: () => apiFetch<{ user: AuthUser }>("/api/auth/me"),

  getSettings: () => apiFetch<ModelSettingsInfo>("/api/settings"),

  getModels: (refresh = false) =>
    apiFetch<AvailableModelsResponse>(`/api/models${refresh ? "?refresh=true" : ""}`),

  getCliStatus: () => apiFetch<CLIStatusResponse>("/api/cli/status"),

  getCliQuota: (refresh = false) =>
    apiFetch<CLIQuotaResponse>(`/api/cli/quota${refresh ? "?refresh=true" : ""}`),

  saveSettings: (payload: SaveModelSettingsPayload) =>
    apiFetch<ModelSettingsInfo>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  testSettings: (payload: {
    llm_provider?: LLMProviderType;
    cli_model?: string;
    llm_api_key?: string;
    llm_base_url?: string;
    llm_model?: string;
  }) =>
    apiFetch<{ ok: boolean; message: string }>("/api/settings/test", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listSessions: () => apiFetch<{ sessions: SessionListItem[] }>("/api/sessions"),

  createSession: (payload?: {
    course_name?: string;
    discipline?: DisciplineType;
    discipline_confirmed?: boolean;
    scenario?: ScenarioType | null;
  }) =>
    apiFetch<{ session_id: string; state: SessionState; approval_mode: ApprovalMode }>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  getSession: (sessionId: string) =>
    apiFetch<{
      state: SessionState;
      messages: Array<{ id: string; role: "user" | "assistant"; content: string }>;
      files: UploadedFileItem[];
      artifacts: ArtifactItem[];
      approval_mode: ApprovalMode;
    }>(`/api/sessions/${sessionId}`),

  deleteSession: (sessionId: string) =>
    apiFetch<{ ok: boolean }>(`/api/sessions/${sessionId}`, { method: "DELETE" }),

  setApprovalMode: (sessionId: string, mode: ApprovalMode) =>
    apiFetch<{ ok: boolean; approval_mode: ApprovalMode }>(`/api/sessions/${sessionId}/mode`, {
      method: "PATCH",
      body: JSON.stringify({ mode }),
    }),

  setDiscipline: (
    sessionId: string,
    payload: { discipline: DisciplineType; course_name?: string; confirmed?: boolean }
  ) =>
    apiFetch<{ ok: boolean; state: SessionState }>(`/api/sessions/${sessionId}/discipline`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  setScenario: (sessionId: string, scenario: ScenarioType | null) =>
    apiFetch<{ ok: boolean; state: SessionState }>(`/api/sessions/${sessionId}/scenario`, {
      method: "PATCH",
      body: JSON.stringify({ scenario }),
    }),

  completeOnboarding: (sessionId: string, completed = true) =>
    apiFetch<{ ok: boolean; state: SessionState }>(`/api/sessions/${sessionId}/onboarding`, {
      method: "PATCH",
      body: JSON.stringify({ completed }),
    }),

  setCitationStyle: (sessionId: string, citation_style: CitationStyleType) =>
    apiFetch<{ ok: boolean; state: SessionState }>(`/api/sessions/${sessionId}/citation-style`, {
      method: "PATCH",
      body: JSON.stringify({ citation_style }),
    }),

  renameSession: (sessionId: string, title: string) =>
    apiFetch<{ ok: boolean; state: SessionState }>(`/api/sessions/${sessionId}/title`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  parseBrief: (
    sessionId: string,
    payload: {
      file_paths?: string[];
      raw_text?: string;
      apply_to_state?: boolean;
      overwrite_meta?: boolean;
    }
  ) =>
    apiFetch<BriefParseResponse>(`/api/sessions/${sessionId}/brief/parse`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateBrief: (
    sessionId: string,
    payload: {
      assignment_brief?: Partial<AssignmentBrief> | null;
      rubric_items?: RubricItem[];
      confirmed_by_user?: boolean;
    }
  ) =>
    apiFetch<{ ok: boolean; state: SessionState }>(`/api/sessions/${sessionId}/brief`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  listDrafts: (sessionId: string) =>
    apiFetch<{
      ok: boolean;
      drafts: SectionDraftRecord[];
      total_word_count: number;
      section_count: number;
      missing_outline_sections: Array<{ section_id: string; title: string; target_words?: number | null }>;
    }>(`/api/sessions/${sessionId}/drafts`),

  getDraftDetail: (sessionId: string, sectionId: string, version?: number) =>
    apiFetch<{
      ok: boolean;
      draft: SectionDraftRecord;
      versions: SectionDraftRecord[];
    }>(
      `/api/sessions/${sessionId}/drafts/${encodeURIComponent(sectionId)}${
        version ? `?version=${version}` : ""
      }`
    ),

  saveDraft: (
    sessionId: string,
    sectionId: string,
    payload: {
      title?: string;
      content_md?: string;
      status?: DraftSectionStatus;
      change_note?: string;
      restore_version?: number;
    }
  ) =>
    apiFetch<{
      ok: boolean;
      draft: SectionDraftRecord;
      versions: SectionDraftRecord[];
      state: SessionState;
    }>(`/api/sessions/${sessionId}/drafts/${encodeURIComponent(sectionId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  assembleDrafts: (sessionId: string) =>
    apiFetch<{
      ok: boolean;
      markdown: string;
      total_word_count: number;
      section_count: number;
      missing_outline_sections: Array<{ section_id: string; title: string }>;
      preflight_warnings: string[];
    }>(`/api/sessions/${sessionId}/drafts/assemble`, {
      method: "POST",
    }),

  runReview: (
    sessionId: string,
    payload?: {
      section_id?: string;
      source_markdown?: string;
      replace_open?: boolean;
    }
  ) =>
    apiFetch<{
      ok: boolean;
      engine: string;
      word_count: number;
      summary: string;
      warning?: string;
      open_counts: { critical: number; major: number; minor: number; total_open: number };
      issues: ReviewIssue[];
      state: SessionState;
    }>(`/api/sessions/${sessionId}/review/run`, {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  patchReviewIssue: (
    sessionId: string,
    issueId: string,
    payload: { status: ReviewIssueStatus; decision_note?: string }
  ) =>
    apiFetch<{
      ok: boolean;
      issue: ReviewIssue;
      recorded_memory?: WritingMemoryItem | null;
      state: SessionState;
    }>(`/api/sessions/${sessionId}/review-issues/${encodeURIComponent(issueId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getProfile: () =>
    apiFetch<{
      profile: AcademicProfile;
      memories: WritingMemoryItem[];
    }>("/api/profile"),

  saveProfile: (payload: {
    major?: string;
    grade_level?: string;
    preferred_discipline?: DisciplineType;
    default_citation_style?: CitationStyleType;
    writing_style_notes?: string;
    school_template_notes?: string;
    memory_auto_collect?: boolean;
  }) =>
    apiFetch<{
      ok: boolean;
      profile: AcademicProfile;
      memories: WritingMemoryItem[];
    }>("/api/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  createWritingMemory: (payload: {
    pattern_summary: string;
    discipline?: MemoryDisciplineType;
    dimension?: ReviewDimension;
  }) =>
    apiFetch<{
      ok: boolean;
      memory: WritingMemoryItem;
      memories: WritingMemoryItem[];
    }>("/api/profile/memories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  patchWritingMemory: (
    memoryId: string,
    payload: {
      pattern_summary?: string;
      discipline?: MemoryDisciplineType;
      dimension?: ReviewDimension;
      status?: MemoryStatusType;
    }
  ) =>
    apiFetch<{
      ok: boolean;
      memory: WritingMemoryItem;
      memories: WritingMemoryItem[];
    }>(`/api/profile/memories/${encodeURIComponent(memoryId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteWritingMemory: (memoryId: string) =>
    apiFetch<{
      ok: boolean;
      memories: WritingMemoryItem[];
    }>(`/api/profile/memories/${encodeURIComponent(memoryId)}`, {
      method: "DELETE",
    }),

  uploadFile: (sessionId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<{ ok: boolean; name: string; size: number }>(`/api/sessions/${sessionId}/files`, {
      method: "POST",
      body: form,
    });
  },

  searchTextbooks: (
    sessionId: string,
    payload: { title: string; publisher?: string; author?: string; limit?: number }
  ) =>
    apiFetch<TextbookSearchResponse>(`/api/sessions/${sessionId}/textbooks/search`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  importTextbook: (sessionId: string, book: Omit<TextbookCandidate, "id">) =>
    apiFetch<TextbookImportResponse>(`/api/sessions/${sessionId}/textbooks/import`, {
      method: "POST",
      body: JSON.stringify(book),
    }),

  resolveApproval: (
    requestId: string,
    payload: {
      decision?: "approve" | "approve_session" | "reject";
      feedback?: string;
      confirmed?: boolean;
      selected_option?: string;
      user_comment?: string;
    }
  ) =>
    apiFetch<{ ok: boolean }>(`/api/approvals/${requestId}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  artifactUrl: (relativeUrl: string) => {
    const token = getStoredToken();
    const sep = relativeUrl.includes("?") ? "&" : "?";
    return token ? `${relativeUrl}${sep}token=${encodeURIComponent(token)}` : relativeUrl;
  },
};

export interface StreamHandlers {
  onMeta?: (data: { session_id: string }) => void;
  onToken?: (text: string) => void;
  onToolApproveRequest?: (data: {
    request_id: string;
    tool: string;
    args: Record<string, unknown>;
    export_exists: boolean;
  }) => void;
  onConfirmStepRequest?: (data: {
    request_id: string;
    step_title: string;
    summary: string;
    options: string[];
    allow_custom_input: boolean;
  }) => void;
  onToolStart?: (data: { tool: string; args: Record<string, unknown> }) => void;
  onToolEnd?: (data: { tool: string; result: Record<string, unknown> }) => void;
  onStateUpdate?: (data: { state: SessionState; artifacts: ArtifactItem[] }) => void;
  onDone?: (data: {
    reply: string;
    state: SessionState;
    artifacts: ArtifactItem[];
  }) => void;
  onError?: (message: string) => void;
}

export async function streamChat(
  sessionId: string,
  payload: { message: string; reasoning_effort?: "off" | "low" | "medium" | "high" },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const token = getStoredToken();
  const resp = await fetch(`/api/sessions/${sessionId}/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!resp.ok || !resp.body) {
    let detail = `对话请求失败 (${resp.status})`;
    try {
      const err = await resp.json();
      if (err?.detail) detail = String(err.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatchBlock = (block: string) => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(dataLines.join("\n"));
    } catch {
      return;
    }

    switch (eventName) {
      case "meta":
        handlers.onMeta?.(parsed as unknown as { session_id: string });
        break;
      case "token":
        handlers.onToken?.(String(parsed.text || ""));
        break;
      case "tool_approve_request":
        handlers.onToolApproveRequest?.(
          parsed as unknown as {
            request_id: string;
            tool: string;
            args: Record<string, unknown>;
            export_exists: boolean;
          }
        );
        break;
      case "confirm_step_request":
        handlers.onConfirmStepRequest?.(
          parsed as unknown as {
            request_id: string;
            step_title: string;
            summary: string;
            options: string[];
            allow_custom_input: boolean;
          }
        );
        break;
      case "tool_start":
        handlers.onToolStart?.(parsed as unknown as { tool: string; args: Record<string, unknown> });
        break;
      case "tool_end":
        handlers.onToolEnd?.(parsed as unknown as { tool: string; result: Record<string, unknown> });
        break;
      case "state_update":
        handlers.onStateUpdate?.(parsed as unknown as { state: SessionState; artifacts: ArtifactItem[] });
        break;
      case "done":
        handlers.onDone?.(
          parsed as unknown as {
            reply: string;
            state: SessionState;
            artifacts: ArtifactItem[];
          }
        );
        break;
      case "error":
        handlers.onError?.(String(parsed.message || "未知错误"));
        break;
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.trim()) dispatchBlock(part);
    }
  }
  if (buffer.trim()) {
    dispatchBlock(buffer);
  }
}
