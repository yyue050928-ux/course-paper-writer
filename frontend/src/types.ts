export type ScenarioType =
  | "term_paper"
  | "lab_report"
  | "course_design"
  | "polish_and_defense";

export type DisciplineType =
  | ""
  | "engineering"
  | "science"
  | "econ_mgmt"
  | "humanities"
  | "medical_interdisciplinary";

export type SpecialistSkillType =
  | "data_viz_advisor"
  | "citation_verifier"
  | "anti_defensive_polish"
  | "rubric_peer_review"
  | "literature_card"
  | "diagram_architect"
  | "math_modeling";

export type SkillName = ScenarioType | SpecialistSkillType;

export type StageType =
  | "intake"
  | "grounding"
  | "outline_review"
  | "drafting"
  | "auditing"
  | "delivered";

export type VerificationStatus =
  | "unverified"
  | "verified"
  | "check_suggested"
  | "needs_fix"
  | "unverifiable"
  | "legacy_unverified_needs_check";

export type AuditGateId =
  | "logic"
  | "evidence_refs"
  | "narrative_deai"
  | "format_consistency";

export type AuditGateStatus = "pending" | "passed" | "warning" | "failed" | "waived" | "not_applicable";
export type DeliveryLevel = "draft_preview" | "for_review" | "final_delivery";
export type GateState = "passed" | "failed" | "not_applicable" | "waived" | "pending";
export type TaskScopeMode = "full_workflow" | "review_only" | "polish_sections" | "format_only" | "preview_only";
export type RequirementSourceType = "assignment_brief" | "rubric" | "teacher_notice" | "sample_paper" | "user_outline";
export type RequirementLevel = "mandatory" | "recommended" | "reference";

export type ApprovalMode = "strict" | "confirm" | "auto";

export type CitationStyleType = "gbt7714" | "apa" | "ieee";

export interface AuthUser {
  user_id: string;
  username: string;
  student_id: string;
  email: string;
  role: string;
  created_at: string;
}

export type LLMProviderType = "api" | "codex_cli" | "antigravity_cli" | "doubao_cli";

export interface CLIModelOption {
  id: string;
  label: string;
  description?: string;
  is_default?: boolean;
}

export interface AvailableModelsResponse {
  provider: LLMProviderType;
  provider_label: string;
  current_model: string;
  source: "cli" | "api" | "preset" | "none";
  allow_custom: boolean;
  cached: boolean;
  models: CLIModelOption[];
  note: string;
}

export interface CLIProviderStatus {
  provider: Exclude<LLMProviderType, "api">;
  display_name: string;
  binary_name: string;
  installed: boolean;
  binary_path: string;
  version: string;
  logged_in: boolean;
  ready: boolean;
  status_detail: string;
  install_hint: string;
  login_hint: string;
  models: CLIModelOption[];
}

export interface CLIStatusResponse {
  desktop_mode: boolean;
  providers: Record<Exclude<LLMProviderType, "api">, CLIProviderStatus>;
}

export interface CLIQuotaBucket {
  id: string;
  label: string;
  window: string;
  remaining_percent: number;
  used_percent: number;
  reset_at: string;
  reset_hint: string;
  description: string;
}

export interface CLIQuotaGroup {
  name: string;
  description: string;
  buckets: CLIQuotaBucket[];
}

export interface CLIQuotaInfo {
  provider: Exclude<LLMProviderType, "api">;
  display_name: string;
  available: boolean;
  plan_label: string;
  summary: string;
  note: string;
  credits_label: string;
  source: string;
  fetched_at: string;
  groups: CLIQuotaGroup[];
}

export interface CLIQuotaResponse {
  desktop_mode: boolean;
  cached: boolean;
  providers: Record<Exclude<LLMProviderType, "api">, CLIQuotaInfo>;
}

export interface HealthInfo {
  status: string;
  has_llm_key: boolean;
  llm_model: string;
  sandbox_backend: string;
  desktop_mode?: boolean;
  allow_user_api_keys?: boolean;
  cli_backends_enabled?: boolean;
}

export interface ModelSettingsInfo {
  allow_edit: boolean;
  cli_backends_enabled?: boolean;
  llm_provider?: LLMProviderType;
  cli_model?: string;
  llm_base_url: string;
  llm_model: string;
  llm_temperature: number;
  has_user_api_key: boolean;
  has_server_api_key: boolean;
  has_effective_api_key: boolean;
  has_effective_backend?: boolean;
  llm_api_key_masked: string;
  web_search_provider: "" | "tavily" | "bocha";
  has_web_search_key: boolean;
  web_search_api_key_masked: string;
  academic_contact_email: string;
}

export interface SaveModelSettingsPayload {
  llm_provider?: LLMProviderType;
  cli_model?: string;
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
  discipline?: DisciplineType;
  discipline_confirmed?: boolean;
  discipline_confirmed_by?: "" | "user" | "legacy" | "auto_fallback";
  onboarding_completed?: boolean;
  major: string;
  title: string;
  target_word_count?: number | null;
  citation_style: CitationStyleType;
  output_format: "markdown" | "latex" | "docx";
  language: "zh-CN" | "en-US";
}

export interface TerminologyEntry {
  canonical: string;
  first_use_definition?: string;
  variants_avoided?: string;
}

export type RubricCoverageStatus = "uncovered" | "planned" | "partial" | "covered";

export type DeliverableKind = "paper" | "code" | "slides" | "dataset" | "appendix" | "other";

export interface DeliverableItem {
  name: string;
  kind: DeliverableKind;
  required: boolean;
  completed: boolean;
}

export interface FormatConstraints {
  min_words?: number | null;
  max_words?: number | null;
  min_references?: number | null;
  required_sections: string[];
  font_and_layout_notes: string;
  template_file: string;
}

export interface AssignmentBrief {
  source_files: string[];
  raw_excerpt: string;
  task_summary: string;
  deadline: string;
  deliverables: DeliverableItem[];
  format_constraints: FormatConstraints;
  prohibitions: string[];
  confirmed_by_user: boolean;
}

export interface RubricItem {
  rubric_id?: string;
  criterion: string;
  weight?: string;
  evidence_requirement?: string;
  mapped_sections?: string[];
  coverage_status?: RubricCoverageStatus;
  covered: boolean;
  evidence_pointer?: string;
  source_type?: RequirementSourceType;
  source_location?: string;
  requirement_level?: RequirementLevel;
  evidence_stale?: boolean;
}

export interface OutlineSection {
  section_id: string;
  title: string;
  target_words?: number | null;
  status: "pending" | "in_progress" | "completed" | "revised";
  summary: string;
  rubric_ids?: string[];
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
  verification_status?: VerificationStatus;
  verification_note?: string;
  existence_status?: "unchecked" | "verified" | "not_found" | "unverifiable";
  metadata_status?: "unchecked" | "matched" | "partial_mismatch" | "needs_fix";
  fulltext_status?: "none" | "abstract_only" | "fulltext_accessible";
  verified_at?: string;
}

export interface PlaceholderItem {
  placeholder_id: string;
  section_id: string;
  description: string;
  resolved: boolean;
}

export interface AuditGate {
  gate_id: AuditGateId;
  label: string;
  status: AuditGateStatus;
  notes?: string;
}

export type DraftSectionStatus = "drafting" | "drafted" | "revised" | "approved";

export interface DraftSectionMeta {
  section_id: string;
  title: string;
  version: number;
  word_count: number;
  status: DraftSectionStatus;
  rubric_ids?: string[];
  summary?: string;
  updated_at?: string;
}

export interface SectionDraftRecord {
  section_id: string;
  version: number;
  title: string;
  content_md: string;
  word_count: number;
  status: DraftSectionStatus;
  change_note: string;
  created_at: string;
}

export type ReviewDimension =
  | "logic"
  | "evidence_refs"
  | "narrative_deai"
  | "format_consistency"
  | "rubric_gap";

export type ReviewSeverity = "critical" | "major" | "minor";
export type ReviewIssueStatus =
  | "open"
  | "proposed_fix"
  | "pending_verification"
  | "verified"
  | "reopened"
  | "accepted"
  | "user_edited"
  | "dismissed"
  | "user_dismissed"
  | "legacy_accepted_unverified";

export interface ReviewIssue {
  issue_id: string;
  dimension: ReviewDimension;
  severity: ReviewSeverity;
  section_id: string;
  quote: string;
  problem: string;
  suggestion: string;
  status: ReviewIssueStatus;
  decision_note: string;
  source: "isolated_reviewer" | "active_agent" | "user";
  created_at: string;
  resolved_at: string;
}

export const REVIEW_DIMENSION_LABELS: Record<ReviewDimension, string> = {
  rubric_gap: "评分点覆盖",
  logic: "论证逻辑",
  evidence_refs: "数据与文献",
  format_consistency: "字数与格式",
  narrative_deai: "表达与去套话",
};

export const REVIEW_SEVERITY_LABELS: Record<ReviewSeverity, string> = {
  critical: "关键问题",
  major: "重要建议",
  minor: "细节优化",
};

export type MemoryDisciplineType =
  | "general"
  | "engineering"
  | "science"
  | "econ_mgmt"
  | "humanities"
  | "medical_interdisciplinary";

export type MemoryStatusType = "active" | "observing" | "muted";

export interface AcademicProfile {
  user_id: string;
  major: string;
  grade_level: string;
  preferred_discipline: DisciplineType;
  default_citation_style: CitationStyleType;
  writing_style_notes: string;
  school_template_notes: string;
  memory_auto_collect: boolean;
  has_custom_profile: boolean;
  updated_at: string;
}

export interface WritingMemorySourceSession {
  session_id: string;
  course_name: string;
  title: string;
  issue_id: string;
  severity?: ReviewSeverity;
  recorded_at: string;
}

export interface WritingMemoryItem {
  memory_id: string;
  user_id: string;
  discipline: MemoryDisciplineType;
  dimension: ReviewDimension;
  dimension_label: string;
  pattern_summary: string;
  evidence_count: number;
  source_sessions: WritingMemorySourceSession[];
  status: MemoryStatusType;
  origin: "review_derived" | "manual";
  created_at: string;
  updated_at: string;
}

export const MEMORY_DISCIPLINE_LABELS: Record<MemoryDisciplineType, string> = {
  general: "通用（所有课程）",
  engineering: "工科",
  science: "理科",
  econ_mgmt: "经管社科",
  humanities: "文史哲法",
  medical_interdisciplinary: "医农交叉 / 通识",
};

export interface LockedBlock {
  block_id: string;
  section_id: string;
  text: string;
  reason?: string;
  locked_at?: string;
}

export interface DatasetProfileRecord {
  file_name: string;
  sha256: string;
  actual_sheet_name?: string;
  range_sig?: string;
  total_rows: number;
  processed_rows: number;
  is_truncated: boolean;
  calculation_scope: "full" | "sampled" | "filtered";
  profiled_at?: string;
}

export interface TaskScope {
  mode: TaskScopeMode;
  allowed_sections?: string[];
  forbidden_tools?: string[];
  auto_accept_low_risk_edits?: boolean;
}

export interface SessionState {
  session_id: string;
  schema_version?: number;
  state_revision?: number;
  scenario: ScenarioType | null;
  loaded_skills: SkillName[];
  stage: StageType;
  task_scope?: TaskScope | null;
  profiled_dataset_records?: DatasetProfileRecord[];
  locked_blocks?: LockedBlock[];
  active_snapshot_id?: string;
  latest_review_run_id?: string;
  latest_delivery_id?: string;
  pptx_snapshot_id?: string;
  project_meta: ProjectMeta;
  assignment_brief?: AssignmentBrief | null;
  rubric_items?: RubricItem[];
  outline_sections: OutlineSection[];
  draft_sections?: DraftSectionMeta[];
  symbol_table: SymbolEntry[];
  terminology_ledger?: TerminologyEntry[];
  verified_references: VerifiedReference[];
  placeholders: PlaceholderItem[];
  audit_gates?: AuditGate[];
  review_issues?: ReviewIssue[];
}

export interface ConflictPayload {
  conflict: boolean;
  error: string;
  session_id: string;
  expected_state_revision?: number | null;
  current_state_revision?: number | null;
  section_id: string;
  base_section_version?: number | null;
  current_section_version?: number | null;
  base_content: string;
  current_content: string;
  incoming_content: string;
}

export interface GateEvaluation {
  gate_id: string;
  title: string;
  status: GateState;
  reason: string;
  waivable: boolean;
  waiver_token?: string;
  details?: Record<string, unknown>;
}

export interface GuardrailsResponse {
  ok: boolean;
  delivery_level: DeliveryLevel;
  snapshot_id: string;
  can_proceed: boolean;
  blocking_gates: GateEvaluation[];
  waivers: Array<Record<string, unknown>>;
  gates: Record<string, GateEvaluation>;
}

export interface EvidenceItem {
  evidence_id: string;
  source_type: string;
  source_file: string;
  source_version: number;
  sha256: string;
  location: string;
  total_rows: number;
  processed_rows: number;
  is_truncated: boolean;
  actual_sheet_name: string;
  calculation_scope: "full" | "sampled" | "filtered";
  verification_status: string;
  is_stale: boolean;
  created_at: string;
}

export interface ClaimEvidenceLink {
  link_id: string;
  claim_id: string;
  evidence_id: string;
  support_status: "supported" | "partial" | "contradicted" | "insufficient";
  supporting_excerpt: string;
  source_location: string;
  verified_at: string;
}

export interface ClaimWithLinks {
  claim_id: string;
  section_id: string;
  claim_text: string;
  linked_rubrics: string[];
  links: ClaimEvidenceLink[];
}

export interface ReviewRunRecord {
  review_run_id: string;
  snapshot_id: string;
  review_scope: string;
  reviewer_backend: "api" | "local_cli" | "rule_only";
  execution_status: "succeeded" | "degraded" | "failed";
  checked_sections: string[];
  issue_count: number;
  critical_count: number;
  summary: string;
  stale: boolean;
  created_at: string;
}

export interface DeliveryRunRecord {
  delivery_id: string;
  snapshot_id: string;
  state_revision: number;
  delivery_level: DeliveryLevel;
  files_manifest: Array<{ file: string; path?: string; sha256?: string }>;
  validation_result: { status?: string; visual_note?: string; errors?: string[] };
  waivers: Array<{ gate_id?: string; reason?: string; waiver_token?: string }>;
  status: string;
  created_at: string;
}

export interface DiffBlock {
  index: number;
  op: "equal" | "replace" | "insert" | "delete";
  old_text: string;
  new_text: string;
  highlights: Array<"number" | "formula" | "citation">;
  low_risk_typo_only: boolean;
}

export interface CandidateRevision {
  revision_id: string;
  session_id: string;
  section_id: string;
  base_version: number;
  base_content_md: string;
  proposed_content_md: string;
  diff_blocks: DiffBlock[];
  linked_issue_ids: string[];
  change_note: string;
  status: string;
  created_at: string;
}

export interface TaskNodeItem {
  task_id: string;
  title: string;
  goal: string;
  depends_on: string[];
  status: "pending" | "in_progress" | "blocked" | "awaiting_confirm" | "completed" | "skipped" | "stale";
  notes: string;
}

export interface StaleNodeItem {
  node_id: string;
  kind: string;
  label: string;
  stale_reason: string;
}

export interface AgentRunRecord {
  run_id: string;
  session_id: string;
  goal: string;
  status: "pending" | "running" | "awaiting_approval" | "paused" | "cancelled" | "failed" | "outcome_uncertain" | "completed";
  current_task_id: string;
  pause_reason: string;
  updated_at: string;
}

export interface TraceSummaryResponse {
  session_id: string;
  totals: {
    prompt_tokens: number;
    completion_tokens: number;
    cached_tokens: number;
    latency_ms: number;
    span_count: number;
  };
  by_role: Record<string, { prompt_tokens: number; completion_tokens: number; cached_tokens: number; latency_ms: number; calls: number }>;
  spans: Array<{
    span_id: string;
    span_kind: string;
    role: string;
    name: string;
    prompt_tokens: number;
    completion_tokens: number;
    latency_ms: number;
    status: string;
    created_at: string;
  }>;
}

export interface MCPServerConfig {
  server_id?: string;
  name: string;
  transport: "stdio" | "http";
  command?: string;
  args?: string[];
  url?: string;
  headers?: Record<string, string>;
  enabled?: boolean;
  read_only_hint?: boolean;
}

export interface BriefParseResponse {
  ok: boolean;
  error?: string;
  engine?: string;
  course_name?: string;
  inferred_discipline?: DisciplineType;
  inferred_scenario?: ScenarioType | null;
  inferred_citation_style?: CitationStyleType | null;
  assignment_brief?: AssignmentBrief;
  rubric_items?: RubricItem[];
  warnings?: string[];
  state: SessionState;
}

export interface SessionListItem {
  session_id: string;
  scenario: ScenarioType | null;
  stage: StageType;
  course_name: string;
  discipline?: DisciplineType;
  title: string;
  updated_at: string;
}

export interface UploadedFileItem {
  name: string;
  size: number;
}

export type TextbookEbookStatus = "oa_pdf" | "online_reader" | "metadata_outline";

export interface TextbookCandidate {
  id: string;
  title: string;
  authors: string[];
  publisher: string;
  year?: number | null;
  isbn: string;
  doi: string;
  ebook_status: TextbookEbookStatus;
  pdf_url: string;
  reader_url: string;
  description: string;
  toc?: string;
  subjects: string[];
  source: string;
  formatted_citation: string;
}

export interface TextbookSearchResponse {
  ok: boolean;
  error?: string;
  query: { title: string; publisher: string; author: string };
  sources_queried: string[];
  count: number;
  results: TextbookCandidate[];
}

export interface TextbookImportResponse {
  ok: boolean;
  title: string;
  authors: string[];
  publisher: string;
  year?: number | null;
  isbn: string;
  doi: string;
  formatted_citation: string;
  pdf_downloaded: boolean;
  pdf_note: string;
  saved_files: Array<{ name: string; size: number; kind: string }>;
  ref_index: number;
  files: UploadedFileItem[];
  state: SessionState;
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

export const DISCIPLINE_OPTIONS: ReadonlyArray<{
  key: Exclude<DisciplineType, "">;
  label: string;
  hint: string;
}> = [
  { key: "engineering", label: "工科", hint: "计科 · 电子 · 机械" },
  { key: "science", label: "理科", hint: "数理化生 · 实验" },
  { key: "econ_mgmt", label: "经管社科", hint: "经管 · 实证 · 案例" },
  { key: "humanities", label: "文史哲法", hint: "文史 · 哲法 · 思政" },
  { key: "medical_interdisciplinary", label: "医农交叉", hint: "医农 · 通识交叉" },
];

export const DISCIPLINE_LABELS: Record<Exclude<DisciplineType, "">, string> = {
  engineering: "工科",
  science: "理科",
  econ_mgmt: "经管社科",
  humanities: "文史哲法",
  medical_interdisciplinary: "医农交叉",
};

export const CITATION_STYLE_OPTIONS: ReadonlyArray<{
  key: CitationStyleType;
  label: string;
  hint: string;
}> = [
  { key: "gbt7714", label: "国标 GB/T 7714", hint: "中文课程论文默认 · [1] 作者. 题名[J]" },
  { key: "apa", label: "APA 第 7 版", hint: "经管/心理/社科常用 · (Author, Year)" },
  { key: "ieee", label: "IEEE 规范", hint: "计科/电子工程常用 · [1] A. Author" },
];

export const CITATION_STYLE_LABELS: Record<CitationStyleType, string> = {
  gbt7714: "国标 GB/T 7714",
  apa: "APA",
  ieee: "IEEE",
};

export const SPECIALIST_SKILL_LABELS: Record<SpecialistSkillType, string> = {
  literature_card: "文献精读卡",
  data_viz_advisor: "数据剖析与绘图",
  diagram_architect: "架构/机理示意图",
  math_modeling: "数学建模决策",
  citation_verifier: "引文字段核验",
  anti_defensive_polish: "反防御去 AI 味",
  rubric_peer_review: "盲审与法医终审",
};

export const WORKFLOW_STAGES: ReadonlyArray<{ key: StageType; label: string }> = [
  { key: "intake", label: "需求澄清" },
  { key: "grounding", label: "资料核验" },
  { key: "outline_review", label: "大纲确认" },
  { key: "drafting", label: "分章撰写" },
  { key: "auditing", label: "四轮终审" },
  { key: "delivered", label: "规范交付" },
];

export const STAGE_LABELS: Record<StageType, string> = {
  intake: "需求澄清",
  grounding: "资料核验",
  outline_review: "大纲确认",
  drafting: "分章撰写",
  auditing: "四轮终审",
  delivered: "规范交付",
};

export const TOOL_LABELS: Record<string, string> = {
  load_skill: "加载技能规范",
  update_session_state: "同步状态账本",
  parse_assignment_brief: "解析作业要求与评分点",
  file_parser: "解析课程文档",
  session_rag_search: "跨文档证据检索",
  profile_dataset: "剖析数据与选图顾问",
  academic_search: "检索学术文献",
  textbook_search: "在线查找电子教材",
  verify_references: "多源交叉核验引文",
  web_search: "检索技术标准",
  python_sandbox: "Python 计算与绘图",
  save_section_draft: "保存章节草稿",
  read_section_draft: "读取章节草稿",
  run_independent_review: "执行全文审校",
  resolve_review_issue: "标记审校建议已完成",
  document_exporter: "导出格式化文档",
  export_defense_pptx: "生成可编辑答辩 PPT",
  cli_command: "沙箱终端命令",
  cli_file_change: "工作区文件变更",
};
