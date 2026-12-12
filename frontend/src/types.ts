export type ScenarioType =
  | "term_paper"
  | "lab_report"
  | "course_design"
  | "polish_and_defense";

export type StageType =
  | "intake"
  | "grounding"
  | "outline_review"
  | "drafting"
  | "auditing"
  | "delivered";

export type ApprovalMode = "strict" | "confirm" | "auto";

export interface AuthUser {
  user_id: string;
  username: string;
  student_id: string;
  email: string;
  role: string;
  daily_quota: number;
  created_at: string;
}

export interface QuotaStatus {
  daily_limit: number;
  daily_used: number;
  daily_remaining: number;
  per_minute_limit: number;
  minute_used: number;
}

export interface HealthInfo {
  status: string;
  allow_demo_mode: boolean;
  has_llm_key: boolean;
  llm_model: string;
  sandbox_backend: string;
  desktop_mode?: boolean;
  allow_user_api_keys?: boolean;
}

export interface ModelSettingsInfo {
  allow_edit: boolean;
  llm_base_url: string;
  llm_model: string;
  llm_temperature: number;
  has_user_api_key: boolean;
  has_server_api_key: boolean;
  has_effective_api_key: boolean;
  llm_api_key_masked: string;
  web_search_provider: "" | "tavily" | "bocha";
  has_web_search_key: boolean;
  web_search_api_key_masked: string;
  academic_contact_email: string;
}

export interface SaveModelSettingsPayload {
  llm_api_key?: string;
  clear_llm_api_key?: boolean;
  llm_base_url?: string;
  llm_model?: string;
  llm_temperature?: number;
  web_search_provider?: "" | "tavily" | "bocha";
  web_search_api_key?: string;
  clear_web_search_api_key?: boolean;
  academic_contact_email?: string;
}

export interface ProjectMeta {
  course_name: string;
  major: string;
  title: string;
  target_word_count?: number | null;
  citation_style: "gbt7714" | "apa" | "ieee";
  output_format: "markdown" | "latex" | "docx";
  language: "zh-CN" | "en-US";
}

export interface OutlineSection {
  section_id: string;
  title: string;
  target_words?: number | null;
  status: "pending" | "in_progress" | "completed" | "revised";
  summary: string;
}

export interface SymbolEntry {
  symbol: string;
  meaning: string;
  unit: string;
}

export interface VerifiedReference {
  ref_index: number;
  title: string;
  authors: string[];
  year?: number | null;
  doi: string;
  formatted_citation: string;
  source: "academic_search" | "user_upload" | "web_standard";
}

export interface PlaceholderItem {
  placeholder_id: string;
  section_id: string;
  description: string;
  resolved: boolean;
}

export interface SessionState {
  session_id: string;
  scenario: ScenarioType | null;
  loaded_skills: ScenarioType[];
  stage: StageType;
  project_meta: ProjectMeta;
  outline_sections: OutlineSection[];
  symbol_table: SymbolEntry[];
  verified_references: VerifiedReference[];
  placeholders: PlaceholderItem[];
}

export interface SessionListItem {
  session_id: string;
  scenario: ScenarioType | null;
  stage: StageType;
  course_name: string;
  title: string;
  updated_at: string;
}

export interface UploadedFileItem {
  name: string;
  size: number;
}

export interface ArtifactItem {
  kind: "sandbox" | "exports";
  name: string;
  size: number;
  is_image: boolean;
  url: string;
}

export interface ToolTraceItem {
  id: string;
  tool: string;
  args: Record<string, unknown>;
  status: "running" | "ok" | "rejected" | "error";
  result?: Record<string, unknown>;
}

export interface PendingToolApproval {
  request_id: string;
  tool: string;
  args: Record<string, unknown>;
  export_exists: boolean;
  resolved?: {
    decision: "approve" | "approve_session" | "reject";
    feedback?: string;
  };
}

export interface PendingConfirmStep {
  request_id: string;
  step_title: string;
  summary: string;
  options: string[];
  allow_custom_input: boolean;
  resolved?: {
    selected_option: string;
    user_comment?: string;
  };
}

export interface ChatTurnItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
  tools?: ToolTraceItem[];
  approvals?: PendingToolApproval[];
  confirmSteps?: PendingConfirmStep[];
}

export const SCENARIO_LABELS: Record<ScenarioType, string> = {
  term_paper: "结课论文",
  lab_report: "实验报告",
  course_design: "课程设计",
  polish_and_defense: "润色与答辩",
};

export const STAGE_LABELS: Record<StageType, string> = {
  intake: "需求澄清",
  grounding: "资料核验",
  outline_review: "大纲确认",
  drafting: "分章撰写",
  auditing: "质量自检",
  delivered: "已交付",
};

export const TOOL_LABELS: Record<string, string> = {
  load_skill: "加载场景规范",
  update_session_state: "同步状态账本",
  file_parser: "解析课程文档",
  academic_search: "检索学术文献",
  web_search: "检索技术标准",
  python_sandbox: "Python 计算与绘图",
  document_exporter: "导出格式化文档",
};
