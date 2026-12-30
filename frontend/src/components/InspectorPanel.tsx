import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Download,
  Eye,
  FileOutput,
  FileText,
  History,
  ListTree,
  Loader2,
  Pencil,
  Plus,
  Presentation,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import { api, ConflictError } from "../api";
import { ConflictMergeModal } from "./ConflictMergeModal";
import { DraftDiffViewer } from "./DraftDiffViewer";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { GuardrailCard } from "./GuardrailCard";
import { TaskPlanPanel } from "./TaskPlanPanel";
import type {
  AgentRunRecord,
  ArtifactItem,
  AssignmentBrief,
  AuditGateStatus,
  CandidateRevision,
  CitationStyleType,
  ClaimWithLinks,
  ConflictPayload,
  DatasetProfileRecord,
  DeliveryLevel,
  DeliveryRunRecord,
  EvidenceItem,
  GuardrailsResponse,
  LockedBlock,
  ReviewDimension,
  ReviewIssueStatus,
  ReviewSeverity,
  RubricCoverageStatus,
  RubricItem,
  SectionDraftRecord,
  SessionState,
  StaleNodeItem,
  TaskNodeItem,
  TraceSummaryResponse,
  VerificationStatus,
} from "../types";
import {
  CITATION_STYLE_LABELS,
  CITATION_STYLE_OPTIONS,
  DISCIPLINE_LABELS,
  REVIEW_DIMENSION_LABELS,
  REVIEW_SEVERITY_LABELS,
} from "../types";

const REF_BADGE_MAP: Record<VerificationStatus, { label: string; cls: string }> = {
  verified: { label: "已核验", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200/80" },
  check_suggested: { label: "需核对", cls: "bg-amber-50 text-amber-700 ring-amber-200/80" },
  needs_fix: { label: "必修正", cls: "bg-rose-50 text-rose-700 ring-rose-200/80" },
  unverifiable: { label: "待人工", cls: "bg-stone-100 text-stone-600 ring-stone-200/80" },
  unverified: { label: "未核验", cls: "bg-stone-100 text-stone-500 ring-stone-200/80" },
  legacy_unverified_needs_check: { label: "旧版待核", cls: "bg-amber-50 text-amber-700 ring-amber-200/80" },
};

const GATE_STYLE_MAP: Record<AuditGateStatus, { label: string; cls: string }> = {
  passed: { label: "通过", cls: "bg-emerald-50 text-emerald-700" },
  warning: { label: "留意", cls: "bg-amber-50 text-amber-700" },
  failed: { label: "阻塞", cls: "bg-rose-50 text-rose-700" },
  pending: { label: "待检", cls: "bg-stone-100 text-stone-500" },
  waived: { label: "已豁免", cls: "bg-amber-50 text-amber-800" },
  not_applicable: { label: "不适用", cls: "bg-stone-100 text-stone-400" },
};

const RUBRIC_STATUS_MAP: Record<RubricCoverageStatus, { label: string; cls: string }> = {
  covered: { label: "已覆盖", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200/80" },
  partial: { label: "部分落实", cls: "bg-amber-50 text-amber-700 ring-amber-200/80" },
  planned: { label: "已入大纲", cls: "bg-sky-50 text-sky-700 ring-sky-200/80" },
  uncovered: { label: "未覆盖", cls: "bg-claude-50 text-claude-700 ring-claude-200/80" },
};

const SEVERITY_BADGE_MAP: Record<ReviewSeverity, { cls: string }> = {
  critical: { cls: "bg-rose-50 text-rose-700 ring-rose-200/85" },
  major: { cls: "bg-amber-50 text-amber-700 ring-amber-200/85" },
  minor: { cls: "bg-sky-50 text-sky-700 ring-sky-200/85" },
};

const ISSUE_STATUS_LABEL: Record<ReviewIssueStatus, { label: string; cls: string }> = {
  open: { label: "待处理", cls: "bg-claude-50 text-claude-700" },
  proposed_fix: { label: "已提修订", cls: "bg-amber-50 text-amber-700" },
  pending_verification: { label: "待复核", cls: "bg-amber-50 text-amber-800" },
  verified: { label: "复核通过", cls: "bg-emerald-50 text-emerald-700" },
  reopened: { label: "复核退回", cls: "bg-rose-50 text-rose-700" },
  accepted: { label: "AI已修改", cls: "bg-emerald-50 text-emerald-700" },
  user_edited: { label: "我已自改", cls: "bg-teal-50 text-teal-700" },
  dismissed: { label: "已忽略", cls: "bg-stone-100 text-stone-500" },
  user_dismissed: { label: "已忽略", cls: "bg-stone-100 text-stone-500" },
  legacy_accepted_unverified: { label: "旧版未复核", cls: "bg-amber-50 text-amber-700" },
};

interface Props {
  state: SessionState | null;
  artifacts: ArtifactItem[];
  onQuickPrompt: (prompt: string) => void;
  onCitationStyleChange?: (style: CitationStyleType) => void;
  onUpdateBrief?: (payload: {
    assignment_brief?: Partial<AssignmentBrief> | null;
    rubric_items?: RubricItem[];
    confirmed_by_user?: boolean;
  }) => Promise<void> | void;
  onParseBriefText?: (rawText: string) => Promise<void> | void;
  onStateSync?: (nextState: SessionState) => void;
  onNotify?: (message: string) => void;
  savingBrief?: boolean;
  onClose?: () => void;
  /** Frameless desktop window: leave room for the window buttons in the top-right corner. */
  reserveTitleBar?: boolean;
  onToggleMaximize?: () => void;
}

type TabKey = "outline" | "drafts" | "review" | "refs" | "artifacts";

export function InspectorPanel({
  state,
  artifacts,
  onQuickPrompt,
  onCitationStyleChange,
  onUpdateBrief,
  onParseBriefText,
  onStateSync,
  onNotify,
  savingBrief = false,
  onClose,
  reserveTitleBar = false,
  onToggleMaximize,
}: Props) {
  const [tab, setTab] = useState<TabKey>("outline");
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [showCitationMenu, setShowCitationMenu] = useState(false);
  const citationMenuRef = useRef<HTMLDivElement | null>(null);

  const [editingBrief, setEditingBrief] = useState(false);
  const [pasteText, setPasteText] = useState("");
  const [draftMinWords, setDraftMinWords] = useState("");
  const [draftMaxWords, setDraftMaxWords] = useState("");
  const [draftMinRefs, setDraftMinRefs] = useState("");
  const [draftDeadline, setDraftDeadline] = useState("");
  const [draftRubrics, setDraftRubrics] = useState<RubricItem[]>([]);

  // Section drafts tab state
  const [sectionDrafts, setSectionDrafts] = useState<SectionDraftRecord[]>([]);
  const [loadingDrafts, setLoadingDrafts] = useState(false);
  const [activeSectionId, setActiveSectionId] = useState<string | null>(null);
  const [sectionVersions, setSectionVersions] = useState<SectionDraftRecord[]>([]);
  const [previewVersion, setPreviewVersion] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [savingDraft, setSavingDraft] = useState(false);
  const [addingNewSection, setAddingNewSection] = useState(false);
  const [newSectionId, setNewSectionId] = useState("");
  const [assembledPreview, setAssembledPreview] = useState<{
    markdown: string;
    total_word_count: number;
    preflight_warnings: string[];
  } | null>(null);
  const [copiedFull, setCopiedFull] = useState(false);

  // Structured review tab state
  const [runningReview, setRunningReview] = useState(false);
  const [reviewSummary, setReviewSummary] = useState("");
  const [dimFilter, setDimFilter] = useState<ReviewDimension | "all">("all");
  const [showResolvedIssues, setShowResolvedIssues] = useState(false);
  const [updatingIssueId, setUpdatingIssueId] = useState<string | null>(null);

  // v2.2 Control-centric panels: Plan, Evidence Drawer, Candidates/Diff, Guardrails, 409 Conflict & Traces
  const [planRun, setPlanRun] = useState<AgentRunRecord | null>(null);
  const [planTasks, setPlanTasks] = useState<TaskNodeItem[]>([]);
  const [planRevs, setPlanRevs] = useState<Array<{ revision_num: number; trigger_reason: string; created_at: string }>>([]);
  const [staleNodes, setStaleNodes] = useState<StaleNodeItem[]>([]);
  const [showEvidenceDrawer, setShowEvidenceDrawer] = useState(false);
  const [evData, setEvData] = useState<{
    evidences: EvidenceItem[];
    claims: ClaimWithLinks[];
    datasets: DatasetProfileRecord[];
    deliveries: DeliveryRunRecord[];
  }>({ evidences: [], claims: [], datasets: [], deliveries: [] });
  const [candidates, setCandidates] = useState<CandidateRevision[]>([]);
  const [lockedBlocks, setLockedBlocks] = useState<LockedBlock[]>([]);
  const [deliveryLevel, setDeliveryLevel] = useState<DeliveryLevel>("final_delivery");
  const [guardrails, setGuardrails] = useState<GuardrailsResponse | null>(null);
  const [delivering, setDelivering] = useState(false);
  const [conflictModal, setConflictModal] = useState<ConflictPayload | null>(null);
  const [traces, setTraces] = useState<TraceSummaryResponse | null>(null);

  const sessionId = state?.session_id || "";
  const draftMetaSig = JSON.stringify(
    (state?.draft_sections || []).map((d) => `${d.section_id}:${d.version}:${d.word_count}`)
  );

  const refreshPlanAndTraces = async (sid: string) => {
    if (!sid) return;
    try {
      const [p, t] = await Promise.all([api.getPlan(sid), api.getTraces(sid)]);
      setPlanRun(p.latest_run);
      setPlanTasks(p.tasks || []);
      setPlanRevs(p.plan_revisions || []);
      setStaleNodes(p.stale_nodes || []);
      setTraces(t);
    } catch {
      // ignore transient error
    }
  };

  const refreshGuardrails = async (sid: string, level: DeliveryLevel) => {
    if (!sid) return;
    try {
      const g = await api.getGuardrails(sid, level);
      setGuardrails(g);
    } catch {
      // ignore
    }
  };

  const refreshCandidates = async (sid: string) => {
    if (!sid) return;
    try {
      const c = await api.listCandidates(sid);
      setCandidates(c.candidates || []);
      setLockedBlocks(c.locked_blocks || []);
    } catch {
      // ignore
    }
  };

  const openEvidenceDrawer = async () => {
    setShowEvidenceDrawer(true);
    if (!sessionId) return;
    try {
      const res = await api.getEvidences(sessionId);
      setEvData({
        evidences: res.evidences || [],
        claims: res.claims || [],
        datasets: res.profiled_dataset_records || [],
        deliveries: res.delivery_runs || [],
      });
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    setActiveSectionId(null);
    setAssembledPreview(null);
    setAddingNewSection(false);
    setReviewSummary("");
    setConflictModal(null);
    if (sessionId) {
      void refreshPlanAndTraces(sessionId);
    }
  }, [sessionId]);

  useEffect(() => {
    if (!sessionId) return;
    if (tab === "drafts") {
      void refreshCandidates(sessionId);
    } else if (tab === "artifacts") {
      void refreshGuardrails(sessionId, deliveryLevel);
    } else if (tab === "outline") {
      void refreshPlanAndTraces(sessionId);
    }
  }, [sessionId, tab, deliveryLevel, state?.state_revision]);

  useEffect(() => {
    if (!sessionId || tab !== "drafts") return;
    let cancelled = false;
    setLoadingDrafts(true);
    api
      .listDrafts(sessionId)
      .then((res) => {
        if (!cancelled) {
          setSectionDrafts(res.drafts || []);
        }
      })
      .catch(() => {
        // ignore transient load failure
      })
      .finally(() => {
        if (!cancelled) setLoadingDrafts(false);
      });
    return () => {
      cancelled = true;
    };
  }, [sessionId, tab, draftMetaSig]);

  useEffect(() => {
    if (!showCitationMenu) return;
    const handlePointerDown = (ev: MouseEvent) => {
      if (citationMenuRef.current && !citationMenuRef.current.contains(ev.target as Node)) {
        setShowCitationMenu(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [showCitationMenu]);

  const currentCitationStyle: CitationStyleType = state?.project_meta.citation_style || "gbt7714";

  const outlines = state?.outline_sections || [];
  const draftMetas = state?.draft_sections || [];
  const reviewIssues = state?.review_issues || [];
  const openReviewIssues = reviewIssues.filter((i) => i.status === "open");
  const criticalOpenCount = openReviewIssues.filter((i) => i.severity === "critical").length;
  const resolvedReviewIssues = reviewIssues.filter((i) => i.status !== "open");
  const brief = state?.assignment_brief || null;
  const rubrics = state?.rubric_items || [];
  const auditGates = state?.audit_gates || [];
  const refs = state?.verified_references || [];
  const placeholders = state?.placeholders || [];
  const openPlaceholders = placeholders.filter((p) => !p.resolved).length;

  const openSectionEditor = async (secId: string) => {
    if (!sessionId) return;
    if (activeSectionId === secId) {
      setActiveSectionId(null);
      return;
    }
    setActiveSectionId(secId);
    setAddingNewSection(false);
    try {
      const res = await api.getDraftDetail(sessionId, secId);
      setEditTitle(res.draft.title);
      setEditContent(res.draft.content_md);
      setSectionVersions(res.versions || []);
      setPreviewVersion(res.draft.version);
    } catch {
      const local = sectionDrafts.find((d) => d.section_id === secId);
      if (local) {
        setEditTitle(local.title);
        setEditContent(local.content_md);
        setSectionVersions([local]);
        setPreviewVersion(local.version);
      }
    }
  };

  const handleSelectVersion = (ver: number) => {
    setPreviewVersion(ver);
    const hit = sectionVersions.find((v) => v.version === ver);
    if (hit) {
      setEditTitle(hit.title);
      setEditContent(hit.content_md);
    }
  };

  const handleSaveSectionDraft = async (restoreVer?: number) => {
    if (!sessionId) return;
    const targetSecId = addingNewSection ? newSectionId.trim() : activeSectionId;
    if (!targetSecId) {
      onNotify?.("请先填写章节编号（如 sec1）");
      return;
    }
    if (!restoreVer && !editContent.trim()) {
      onNotify?.("草稿正文内容不能为空");
      return;
    }
    setSavingDraft(true);
    try {
      const res = await api.saveDraft(sessionId, targetSecId, {
        title: editTitle.trim() || targetSecId,
        content_md: editContent,
        status: "revised",
        change_note: restoreVer ? `恢复至版本 v${restoreVer}` : "手动编辑保存",
        restore_version: restoreVer,
        base_section_version: restoreVer || addingNewSection ? undefined : (previewVersion ?? undefined),
        expected_state_revision: restoreVer || addingNewSection ? undefined : state?.state_revision,
      });
      onStateSync?.(res.state);
      setSectionVersions(res.versions || []);
      setPreviewVersion(res.draft.version);
      setEditTitle(res.draft.title);
      setEditContent(res.draft.content_md);
      setAddingNewSection(false);
      setActiveSectionId(targetSecId);
      const listRes = await api.listDrafts(sessionId);
      setSectionDrafts(listRes.drafts || []);
      onNotify?.(
        restoreVer ? `已恢复至版本 v${restoreVer}（保存为 v${res.draft.version}）` : `已保存章节草稿 v${res.draft.version}`
      );
    } catch (err) {
      if (err instanceof ConflictError) {
        setConflictModal(err.payload);
      } else {
        onNotify?.(err instanceof Error ? err.message : "保存章节草稿失败");
      }
    } finally {
      setSavingDraft(false);
    }
  };

  const handleAssemblePreview = async () => {
    if (!sessionId) return;
    if (assembledPreview) {
      setAssembledPreview(null);
      return;
    }
    try {
      const res = await api.assembleDrafts(sessionId);
      setAssembledPreview({
        markdown: res.markdown,
        total_word_count: res.total_word_count,
        preflight_warnings: res.preflight_warnings || [],
      });
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : "汇总全文失败");
    }
  };

  const handleCopyFullDraft = async () => {
    if (!sessionId) return;
    try {
      const res = assembledPreview || (await api.assembleDrafts(sessionId));
      if (!res.markdown.trim()) {
        onNotify?.("暂无已保存的章节草稿可复制");
        return;
      }
      await navigator.clipboard.writeText(res.markdown);
      setCopiedFull(true);
      setTimeout(() => setCopiedFull(false), 1800);
      onNotify?.(`已复制全文 Markdown（约 ${res.total_word_count} 字）`);
    } catch {
      onNotify?.("复制失败，请先打开全文预览手动复制");
    }
  };

  const handleRunFullReview = async () => {
    if (!sessionId || runningReview) return;
    setRunningReview(true);
    try {
      const res = await api.runReview(sessionId, { replace_open: true });
      onStateSync?.(res.state);
      setReviewSummary(res.summary || "");
      onNotify?.(res.summary || "已完成全文审校");
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : "审校请求失败");
    } finally {
      setRunningReview(false);
    }
  };

  const handleIssueDecision = async (issueId: string, status: ReviewIssueStatus, note = "") => {
    if (!sessionId) return;
    setUpdatingIssueId(issueId);
    try {
      const res = await api.patchReviewIssue(sessionId, issueId, {
        status,
        decision_note: note,
      });
      onStateSync?.(res.state);
      const label =
        status === "user_edited"
          ? "已标记为「我已自改」"
          : status === "dismissed"
            ? "已忽略该条建议"
            : status === "open"
              ? "已重新打开该条建议"
              : "已更新审校建议状态";
      onNotify?.(label);
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : "更新审校状态失败");
    } finally {
      setUpdatingIssueId(null);
    }
  };

  const hasBriefOrRubrics =
    rubrics.length > 0 ||
    Boolean(
      brief &&
        (brief.task_summary ||
          brief.deadline ||
          brief.format_constraints.min_words ||
          brief.format_constraints.max_words ||
          brief.format_constraints.min_references ||
          brief.deliverables.length > 0)
    );

  const openBriefEditor = () => {
    const fc = brief?.format_constraints;
    setDraftMinWords(fc?.min_words ? String(fc.min_words) : "");
    setDraftMaxWords(fc?.max_words ? String(fc.max_words) : "");
    setDraftMinRefs(fc?.min_references ? String(fc.min_references) : "");
    setDraftDeadline(brief?.deadline || "");
    setDraftRubrics(
      rubrics.length > 0
        ? rubrics.map((r, idx) => ({
            ...r,
            rubric_id: r.rubric_id || `R${idx + 1}`,
          }))
        : [{ rubric_id: "R1", criterion: "", weight: "", covered: false, coverage_status: "uncovered" }]
    );
    setEditingBrief(true);
  };

  const handleSaveBriefDraft = async () => {
    if (!onUpdateBrief) return;
    const parseOptInt = (val: string): number | null => {
      const n = parseInt(val.trim(), 10);
      return Number.isFinite(n) && n > 0 ? n : null;
    };
    const cleanedRubrics = draftRubrics
      .filter((r) => r.criterion.trim().length > 0)
      .map((r, idx) => ({
        ...r,
        rubric_id: r.rubric_id || `R${idx + 1}`,
        criterion: r.criterion.trim(),
        weight: (r.weight || "").trim(),
      }));

    await onUpdateBrief({
      assignment_brief: {
        deadline: draftDeadline.trim(),
        format_constraints: {
          min_words: parseOptInt(draftMinWords),
          max_words: parseOptInt(draftMaxWords),
          min_references: parseOptInt(draftMinRefs),
          required_sections: brief?.format_constraints.required_sections || [],
          font_and_layout_notes: brief?.format_constraints.font_and_layout_notes || "",
          template_file: brief?.format_constraints.template_file || "",
        },
      },
      rubric_items: cleanedRubrics,
      confirmed_by_user: true,
    });
    setEditingBrief(false);
  };

  const toggleExtraDeliverable = (delivIdx: number) => {
    if (!brief || !onUpdateBrief) return;
    const nextDeliverables = brief.deliverables.map((d, idx) =>
      idx === delivIdx ? { ...d, completed: !d.completed } : d
    );
    void onUpdateBrief({
      assignment_brief: {
        deliverables: nextDeliverables,
      },
    });
  };

  const copyRef = async (text: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx(null), 1500);
    } catch {
      // ignore
    }
  };

  return (
    <aside className="glass-panel flex h-full w-[336px] shrink-0 flex-col border-y-0 border-r-0">
      {/* Header & Tabs */}
      <div
        className={`pywebview-drag-region border-b border-stone-200/80 px-4 pb-3 ${reserveTitleBar ? "pt-10" : "pt-4"}`}
        onDoubleClick={(e) => {
          if (reserveTitleBar && e.target === e.currentTarget) onToggleMaximize?.();
        }}
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <span className="text-xs font-semibold tracking-wide text-stone-800">写作进度与生成文件</span>
          <div className="flex items-center gap-1.5">
            {state?.project_meta.discipline && (
              <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium text-stone-600">
                {DISCIPLINE_LABELS[state.project_meta.discipline]}
              </span>
            )}
            <div className="relative" ref={citationMenuRef}>
              <button
                type="button"
                onClick={() => setShowCitationMenu((v) => !v)}
                className="inline-flex items-center gap-0.5 rounded-full bg-claude-50 px-2 py-0.5 text-[10px] font-medium text-claude-700 ring-1 ring-claude-200/70 transition hover:bg-claude-100/80"
                title="切换参考文献引用格式"
              >
                <span>{CITATION_STYLE_LABELS[currentCitationStyle]}</span>
                <ChevronDown className="h-2.5 w-2.5 opacity-70" />
              </button>
              {showCitationMenu && (
                <div className="glass-card absolute right-0 top-7 z-40 w-56 rounded-2xl border border-claude-200/90 p-1.5 shadow-xl">
                  <div className="px-2.5 py-1 text-[10px] font-medium text-stone-400">
                    选择参考文献引用格式
                  </div>
                  {CITATION_STYLE_OPTIONS.map((opt) => {
                    const active = currentCitationStyle === opt.key;
                    return (
                      <button
                        key={opt.key}
                        type="button"
                        onClick={() => {
                          setShowCitationMenu(false);
                          if (opt.key !== currentCitationStyle) {
                            onCitationStyleChange?.(opt.key);
                          }
                        }}
                        className={`flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-left text-xs transition ${
                          active
                            ? "bg-claude-50 font-semibold text-claude-700"
                            : "text-stone-700 hover:bg-stone-50"
                        }`}
                      >
                        <div>
                          <div>{opt.label}</div>
                          <div className="text-[10px] font-normal text-stone-400">{opt.hint}</div>
                        </div>
                        {active && <Check className="h-3.5 w-3.5 shrink-0 text-claude-600" />}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
            {onClose && (
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg p-1 text-stone-400 transition hover:bg-claude-50 hover:text-stone-700 xl:hidden"
                title="关闭右侧面板"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-5 gap-1 rounded-xl bg-stone-100/75 p-1 text-[10.5px] font-medium">
          {(
            [
              { key: "outline", label: "要求", icon: ListTree, count: outlines.length || rubrics.length, testId: "inspector-tab-outline" },
              { key: "drafts", label: "草稿", icon: FileText, count: draftMetas.length, testId: "inspector-tab-drafts" },
              { key: "review", label: "审校", icon: ShieldCheck, count: openReviewIssues.length, testId: "inspector-tab-review" },
              { key: "refs", label: "文献", icon: BookOpen, count: refs.length, testId: "inspector-tab-refs" },
              { key: "artifacts", label: "产物", icon: FileOutput, count: artifacts.length + openPlaceholders, testId: "inspector-tab-artifacts" },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = tab === t.key;
            const urgent = t.key === "review" && criticalOpenCount > 0;
            return (
              <button
                key={t.key}
                type="button"
                data-testid={t.testId}
                onClick={() => setTab(t.key)}
                className={`flex flex-col items-center gap-0.5 whitespace-nowrap rounded-lg py-1.5 transition ${
                  active
                    ? "bg-white text-claude-700 shadow-sm"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                <div className="flex items-center gap-0.5">
                  <Icon className="h-3 w-3 shrink-0" />
                  <span>{t.label}</span>
                </div>
                {t.count > 0 && (
                  <span
                    className={`rounded-full px-1 text-[9px] leading-tight ${
                      urgent
                        ? "bg-rose-500 font-semibold text-white"
                        : t.key === "review" && openReviewIssues.length > 0
                          ? "font-semibold text-amber-600"
                          : "text-stone-400"
                    }`}
                  >
                    {t.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-4">
        {tab === "outline" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] text-stone-500">
                状态版本 r{state?.state_revision ?? 1}
              </span>
              <button
                type="button"
                onClick={() => void openEvidenceDrawer()}
                className="inline-flex items-center gap-1 rounded-lg border border-claude-200 bg-white px-2.5 py-1 text-[11px] font-medium text-claude-700 hover:bg-claude-50"
              >
                <BookOpen className="h-3 w-3" />
                证据溯源与口径抽屉
              </button>
            </div>
            <TaskPlanPanel
              latestRun={planRun}
              tasks={planTasks}
              revisions={planRevs}
              staleNodes={staleNodes}
              onRefreshAffected={() =>
                onQuickPrompt("请基于变更影响依赖图，仅定向更新受上游数据或要求变更影响的统计、图表、章节与答辩 PPT。")
              }
              onReload={() => void refreshPlanAndTraces(sessionId)}
            />
            {/* Assignment Brief & Rubric Alignment Matrix */}
            <div
              data-testid="inspector-brief-matrix"
              className="rounded-2xl border border-claude-200/80 bg-white/90 p-3 shadow-2xs"
            >
              <div className="flex items-center justify-between gap-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-stone-800">
                  <Target className="h-3.5 w-3.5 shrink-0 text-claude-600" />
                  <span>作业要求与评分点</span>
                  {rubrics.length > 0 && (
                    <span className="font-mono text-[10px] text-claude-600">
                      {rubrics.filter((r) => r.covered || r.coverage_status === "covered").length}/{rubrics.length}
                    </span>
                  )}
                </div>

                {onUpdateBrief && (
                  <button
                    type="button"
                    onClick={() => (editingBrief ? setEditingBrief(false) : openBriefEditor())}
                    className="inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[10px] font-medium text-claude-700 transition hover:bg-claude-50"
                  >
                    <Pencil className="h-2.5 w-2.5" />
                    <span>{editingBrief ? "取消" : hasBriefOrRubrics ? "编辑" : "导入要求"}</span>
                  </button>
                )}
              </div>

              {editingBrief ? (
                <div className="mt-2.5 space-y-2.5 border-t border-stone-200/75 pt-2.5 text-[11px]">
                  {onParseBriefText && (
                    <div className="space-y-1.5 rounded-xl bg-claude-50/55 p-2">
                      <textarea
                        rows={2}
                        value={pasteText}
                        onChange={(e) => setPasteText(e.target.value)}
                        placeholder="粘贴老师作业要求/评分标准原文，一键自动提取…"
                        className="w-full resize-none rounded-lg border border-stone-200 bg-white px-2 py-1.5 text-[11px] text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={savingBrief || !pasteText.trim()}
                        onClick={async () => {
                          await onParseBriefText(pasteText.trim());
                          setPasteText("");
                          setEditingBrief(false);
                        }}
                        className="brand-gradient-bg inline-flex w-full items-center justify-center gap-1 rounded-lg py-1 text-[10.5px] font-semibold text-white transition hover:opacity-95 disabled:opacity-45"
                      >
                        <Wand2 className="h-3 w-3" />
                        <span>{savingBrief ? "正在解析…" : "一键提取作业要求与评分点"}</span>
                      </button>
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-1.5">
                    <input
                      type="number"
                      value={draftMinWords}
                      onChange={(e) => setDraftMinWords(e.target.value)}
                      placeholder="最低字数 (如 3000)"
                      className="rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] text-stone-800 focus:border-claude-400 focus:outline-none"
                    />
                    <input
                      type="number"
                      value={draftMaxWords}
                      onChange={(e) => setDraftMaxWords(e.target.value)}
                      placeholder="字数上限 (可选)"
                      className="rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] text-stone-800 focus:border-claude-400 focus:outline-none"
                    />
                    <input
                      type="number"
                      value={draftMinRefs}
                      onChange={(e) => setDraftMinRefs(e.target.value)}
                      placeholder="文献下限 (如 10)"
                      className="rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] text-stone-800 focus:border-claude-400 focus:outline-none"
                    />
                    <input
                      type="text"
                      value={draftDeadline}
                      onChange={(e) => setDraftDeadline(e.target.value)}
                      placeholder="截止时间 (可选)"
                      className="rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] text-stone-800 focus:border-claude-400 focus:outline-none"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[10.5px] font-medium text-stone-500">
                      <span>评分点清单</span>
                      <button
                        type="button"
                        onClick={() =>
                          setDraftRubrics((prev) => [
                            ...prev,
                            {
                              rubric_id: `R${prev.length + 1}`,
                              criterion: "",
                              weight: "",
                              covered: false,
                              coverage_status: "uncovered",
                            },
                          ])
                        }
                        className="inline-flex items-center gap-0.5 text-claude-600 hover:text-claude-800"
                      >
                        <Plus className="h-3 w-3" /> 新增
                      </button>
                    </div>

                    {draftRubrics.map((dr, idx) => (
                      <div key={idx} className="flex items-center gap-1">
                        <input
                          type="text"
                          value={dr.criterion}
                          onChange={(e) =>
                            setDraftRubrics((prev) =>
                              prev.map((item, i) => (i === idx ? { ...item, criterion: e.target.value } : item))
                            )
                          }
                          placeholder={`R${idx + 1} 评分项（如：文献综述）`}
                          className="min-w-0 flex-1 rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] text-stone-800 focus:border-claude-400 focus:outline-none"
                        />
                        <input
                          type="text"
                          value={dr.weight || ""}
                          onChange={(e) =>
                            setDraftRubrics((prev) =>
                              prev.map((item, i) => (i === idx ? { ...item, weight: e.target.value } : item))
                            )
                          }
                          placeholder="20%"
                          className="w-12 shrink-0 rounded-lg border border-stone-200 bg-white px-1.5 py-1 text-center text-[11px] text-stone-800 focus:border-claude-400 focus:outline-none"
                        />
                        <button
                          type="button"
                          onClick={() => setDraftRubrics((prev) => prev.filter((_, i) => i !== idx))}
                          className="shrink-0 rounded p-1 text-stone-400 hover:bg-rose-50 hover:text-rose-600"
                          title="删除该评分项"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    ))}
                  </div>

                  <button
                    type="button"
                    disabled={savingBrief}
                    onClick={() => void handleSaveBriefDraft()}
                    className="w-full rounded-xl bg-stone-900 py-1.5 text-[11px] font-semibold text-white transition hover:bg-claude-700 disabled:opacity-50"
                  >
                    {savingBrief ? "保存中…" : "保存作业要求"}
                  </button>
                </div>
              ) : !hasBriefOrRubrics ? (
                <p className="mt-1.5 text-[11px] leading-relaxed text-stone-400">
                  上传任务书/要求截图，或点击右上角「导入要求」，系统会自动帮你核对字数、文献篇数和每一项评分点的完成情况。
                </p>
              ) : (
                <div className="mt-2 space-y-2">
                  {/* Hard format constraint chips */}
                  {(brief?.format_constraints.min_words ||
                    brief?.format_constraints.max_words ||
                    brief?.format_constraints.min_references ||
                    brief?.deadline) && (
                    <div className="flex flex-wrap gap-1 text-[10px]">
                      {(brief.format_constraints.min_words || brief.format_constraints.max_words) && (
                        <span className="rounded-full bg-stone-100 px-2 py-0.5 font-medium text-stone-700">
                          {brief.format_constraints.min_words && brief.format_constraints.max_words
                            ? `${brief.format_constraints.min_words}–${brief.format_constraints.max_words}字`
                            : brief.format_constraints.min_words
                              ? `≥${brief.format_constraints.min_words}字`
                              : `≤${brief.format_constraints.max_words}字`}
                        </span>
                      )}
                      {brief.format_constraints.min_references && (
                        <span className="rounded-full bg-stone-100 px-2 py-0.5 font-medium text-stone-700">
                          文献≥{brief.format_constraints.min_references}篇
                        </span>
                      )}
                      {brief.deadline && (
                        <span className="max-w-full truncate rounded-full bg-amber-50 px-2 py-0.5 font-medium text-amber-800">
                          截止: {brief.deadline}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Extra non-paper deliverables checklist */}
                  {brief && brief.deliverables.some((d) => d.kind !== "paper") && (
                    <div className="flex flex-wrap gap-1">
                      {brief.deliverables.map((d, dIdx) => {
                        if (d.kind === "paper") return null;
                        return (
                          <button
                            key={`${d.kind}_${dIdx}`}
                            type="button"
                            onClick={() => toggleExtraDeliverable(dIdx)}
                            title="点击切换该配套交付物的准备状态"
                            className={`inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[10px] font-medium ring-1 transition ${
                              d.completed
                                ? "bg-emerald-50 text-emerald-700 ring-emerald-200/80 line-through"
                                : "bg-amber-50/70 text-amber-800 ring-amber-200/80 hover:bg-amber-100/70"
                            }`}
                          >
                            <Check className={`h-2.5 w-2.5 ${d.completed ? "opacity-100" : "opacity-35"}`} />
                            <span className="max-w-[200px] truncate">{d.name}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {/* Rubric alignment rows */}
                  {rubrics.length > 0 && (
                    <div className="space-y-1.5">
                      {rubrics.map((item, i) => {
                        const effStatus: RubricCoverageStatus =
                          item.coverage_status || (item.covered ? "covered" : "uncovered");
                        const st = RUBRIC_STATUS_MAP[effStatus] || RUBRIC_STATUS_MAP.uncovered;
                        const rid = item.rubric_id || `R${i + 1}`;
                        return (
                          <div
                            key={`${rid}_${item.criterion}`}
                            className="rounded-xl bg-stone-50/85 px-2.5 py-2 text-[11px] ring-1 ring-stone-200/80"
                          >
                            <div className="flex items-start justify-between gap-1.5">
                              <div className="min-w-0 flex-1 font-medium text-stone-800">
                                <span className="mr-1 font-mono text-[10px] font-semibold text-claude-600">
                                  {rid}
                                </span>
                                <span>{item.criterion}</span>
                                {item.weight && (
                                  <span className="ml-1 text-[10px] font-semibold text-amber-700">
                                    ({item.weight})
                                  </span>
                                )}
                              </div>
                              <span
                                className={`shrink-0 rounded-full px-1.5 py-0.5 text-[9.5px] font-medium ring-1 ${st.cls}`}
                              >
                                {st.label}
                              </span>
                            </div>

                            {item.evidence_requirement && effStatus !== "covered" && (
                              <p className="mt-1 text-[10px] leading-snug text-stone-500">
                                要求：{item.evidence_requirement}
                              </p>
                            )}

                            <div className="mt-1 flex flex-wrap items-center justify-between gap-1 text-[10px]">
                              <div className="min-w-0 truncate text-stone-500">
                                {item.evidence_pointer ? (
                                  <span className="text-emerald-700">已写位置：{item.evidence_pointer}</span>
                                ) : item.mapped_sections && item.mapped_sections.length > 0 ? (
                                  <span>安排章节：{item.mapped_sections.join(", ")}</span>
                                ) : (
                                  <span className="text-stone-400">暂未安排章节</span>
                                )}
                              </div>

                              {effStatus !== "covered" && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    onQuickPrompt(
                                      `请帮我重点补充并完善评分项 ${rid}「${item.criterion}」${
                                        item.evidence_requirement ? `（得分要求：${item.evidence_requirement}）` : ""
                                      }，写完后顺便标记对应的章节位置。`
                                    )
                                  }
                                  className="shrink-0 font-semibold text-claude-600 hover:text-claude-800 hover:underline"
                                >
                                  去补齐 →
                                </button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>

            {outlines.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-claude-200/80 bg-white/60 p-4 text-center text-xs text-stone-400">
                大纲确认后将自动同步各章节字数与写作进度。
              </div>
            ) : (
              <div className="space-y-2">
                {outlines.map((sec) => {
                  const done = sec.status === "completed" || sec.status === "revised";
                  return (
                    <div
                      key={sec.section_id}
                      className="rounded-xl border border-stone-200/85 bg-white/85 p-3 shadow-2xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-xs font-semibold text-stone-800">
                          <span className="mr-1.5 font-mono text-claude-500">{sec.section_id}</span>
                          {sec.title}
                        </div>
                        {done ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-teal-500" />
                        ) : (
                          <span className="shrink-0 rounded-full bg-claude-50 px-2 py-0.5 text-[10px] text-claude-600">
                            {sec.status === "in_progress" ? "撰写中" : "待写"}
                          </span>
                        )}
                      </div>
                      {(sec.target_words || (sec.rubric_ids && sec.rubric_ids.length > 0)) && (
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-stone-400">
                          {sec.target_words && <span>预计约 {sec.target_words} 字</span>}
                          {(sec.rubric_ids || []).map((rid) => (
                            <span
                              key={rid}
                              className="rounded bg-claude-50 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-claude-700"
                            >
                              {rid}
                            </span>
                          ))}
                        </div>
                      )}
                      {sec.summary && (
                        <p className="mt-1.5 text-[11px] leading-relaxed text-stone-500">{sec.summary}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {auditGates.length > 0 && (
              <div>
                <div className="mb-2 flex items-center justify-between text-[11px] font-semibold text-stone-500">
                  <span>交稿前四轮门禁</span>
                  <span className="font-mono text-[10px] text-claude-600">
                    {auditGates.filter((g) => g.status === "passed").length}/{auditGates.length}
                  </span>
                </div>
                <div className="space-y-1.5">
                  {auditGates.map((gate) => {
                    const st = GATE_STYLE_MAP[gate.status] || GATE_STYLE_MAP.pending;
                    return (
                      <div
                        key={gate.gate_id}
                        className="rounded-xl bg-white/85 px-2.5 py-2 text-[11px] ring-1 ring-stone-200/80"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-stone-700">{gate.label || gate.gate_id}</span>
                          <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${st.cls}`}>
                            {st.label}
                          </span>
                        </div>
                        {gate.notes && (
                          <p className="mt-1 text-[10px] leading-relaxed text-stone-500">{gate.notes}</p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {(state?.terminology_ledger?.length || 0) > 0 && (
              <div>
                <div className="mb-2 text-[11px] font-semibold text-stone-500">术语锁定账本</div>
                <div className="space-y-1">
                  {state!.terminology_ledger!.map((t) => (
                    <div
                      key={t.canonical}
                      className="rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] ring-1 ring-stone-200/80"
                    >
                      <div className="font-semibold text-claude-700">{t.canonical}</div>
                      {t.first_use_definition && (
                        <div className="truncate text-[10px] text-stone-500">{t.first_use_definition}</div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {(state?.symbol_table?.length || 0) > 0 && (
              <div>
                <div className="mb-2 text-[11px] font-semibold text-stone-500">统一符号表</div>
                <div className="space-y-1">
                  {state!.symbol_table.map((sym) => (
                    <div
                      key={sym.symbol}
                      className="flex items-center justify-between rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] ring-1 ring-stone-200/80"
                    >
                      <span className="font-mono font-semibold text-claude-700">{sym.symbol}</span>
                      <span className="truncate px-2 text-stone-600">{sym.meaning}</span>
                      <span className="text-[10px] text-stone-400">{sym.unit || "-"}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {tab === "drafts" && (
          <div className="space-y-3" data-testid="inspector-drafts-panel">
            {(candidates.some((c) => c.status === "pending") || lockedBlocks.length > 0) && (
              <DraftDiffViewer
                candidates={candidates}
                lockedBlocks={lockedBlocks}
                onAcceptAll={async (revId) => {
                  const r = await api.acceptCandidate(sessionId, revId);
                  onStateSync?.(r.state);
                  await refreshCandidates(sessionId);
                  onNotify?.("已接受候选修订稿并更新正式草稿");
                }}
                onAcceptPartial={async (revId, idxs) => {
                  await api.acceptCandidatePartial(sessionId, revId, idxs);
                  await refreshCandidates(sessionId);
                  onNotify?.("已按勾选段落重组新候选修订稿，建议先独立复核");
                }}
                onReject={async (revId) => {
                  await api.rejectCandidate(sessionId, revId);
                  await refreshCandidates(sessionId);
                  onNotify?.("已拒绝该候选修订稿，正式草稿保持不变");
                }}
                onUnlockBlock={async (bid) => {
                  await api.unlockBlock(sessionId, bid);
                  await refreshCandidates(sessionId);
                  onNotify?.("已解锁该保护段落");
                }}
              />
            )}
            {/* Summary & Quick Actions */}
            <div className="rounded-2xl border border-claude-200/80 bg-white/90 p-3 shadow-2xs">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-[11px] font-semibold text-stone-800">逐章正文草稿</div>
                  <div className="mt-0.5 text-[10px] text-stone-500">
                    已保存 <span className="font-semibold text-claude-700">{draftMetas.length}</span> 章 · 共约{" "}
                    <span className="font-semibold text-claude-700">
                      {draftMetas.reduce((acc, d) => acc + (d.word_count || 0), 0)}
                    </span>{" "}
                    字
                    {state?.project_meta.target_word_count
                      ? ` / 目标 ${state.project_meta.target_word_count} 字`
                      : ""}
                  </div>
                </div>
                <button
                  type="button"
                  data-testid="add-draft-section-btn"
                  onClick={() => {
                    setAddingNewSection((v) => !v);
                    setActiveSectionId(null);
                    setNewSectionId(`sec${draftMetas.length + 1}`);
                    setEditTitle("");
                    setEditContent("");
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-claude-50 px-2 py-1 text-[10px] font-medium text-claude-700 ring-1 ring-claude-200/75 transition hover:bg-claude-100"
                >
                  <Plus className="h-3 w-3" />
                  <span>{addingNewSection ? "取消" : "手写章节"}</span>
                </button>
              </div>

              {draftMetas.length > 0 && (
                <div className="mt-2.5 flex items-center gap-1.5 border-t border-stone-100 pt-2">
                  <button
                    type="button"
                    data-testid="toggle-assemble-preview-btn"
                    onClick={() => void handleAssemblePreview()}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg border border-stone-200 bg-stone-50/80 py-1 text-[10.5px] font-medium text-stone-700 transition hover:bg-stone-100"
                  >
                    <Eye className="h-3 w-3 text-claude-600" />
                    <span>{assembledPreview ? "收起全文预览" : "预览整篇正文"}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleCopyFullDraft()}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg border border-stone-200 bg-stone-50/80 py-1 text-[10.5px] font-medium text-stone-700 transition hover:bg-stone-100"
                  >
                    {copiedFull ? (
                      <>
                        <Check className="h-3 w-3 text-teal-600" />
                        <span>已复制全文</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3 text-claude-600" />
                        <span>复制全文</span>
                      </>
                    )}
                  </button>
                </div>
              )}
            </div>

            {/* Manual Add New Section Form */}
            {addingNewSection && (
              <div className="space-y-2 rounded-2xl border border-claude-200 bg-white p-3 text-xs shadow-xs">
                <div className="text-[11px] font-semibold text-stone-700">新增或粘贴单章草稿</div>
                <div className="grid grid-cols-3 gap-1.5">
                  <input
                    type="text"
                    value={newSectionId}
                    onChange={(e) => setNewSectionId(e.target.value)}
                    placeholder="编号 如 sec1"
                    data-testid="new-draft-section-id"
                    className="rounded-lg border border-stone-200 px-2 py-1 text-[11px] outline-none focus:border-claude-400"
                  />
                  <input
                    type="text"
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    placeholder="章节标题 如 1 引言"
                    data-testid="new-draft-title"
                    className="col-span-2 rounded-lg border border-stone-200 px-2 py-1 text-[11px] outline-none focus:border-claude-400"
                  />
                </div>
                <textarea
                  rows={6}
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  placeholder="粘贴或输入本章 Markdown 正文..."
                  data-testid="new-draft-content"
                  className="w-full rounded-xl border border-stone-200 p-2 text-[11px] leading-relaxed outline-none focus:border-claude-400"
                />
                <div className="flex justify-end gap-1.5">
                  <button
                    type="button"
                    onClick={() => setAddingNewSection(false)}
                    className="rounded-lg px-2.5 py-1 text-[11px] text-stone-500 hover:bg-stone-100"
                  >
                    取消
                  </button>
                  <button
                    type="button"
                    disabled={savingDraft}
                    data-testid="save-new-draft-btn"
                    onClick={() => void handleSaveSectionDraft()}
                    className="brand-gradient-bg inline-flex items-center gap-1 rounded-lg px-3 py-1 text-[11px] font-medium text-white shadow-2xs disabled:opacity-50"
                  >
                    <Save className="h-3 w-3" />
                    <span>{savingDraft ? "保存中..." : "保存草稿"}</span>
                  </button>
                </div>
              </div>
            )}

            {/* Full Assembled Preview Box */}
            {assembledPreview && (
              <div
                data-testid="assembled-draft-preview"
                className="space-y-2 rounded-2xl border border-claude-200/85 bg-white p-3 text-xs shadow-2xs"
              >
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold text-claude-700">
                    全文汇总预览（约 {assembledPreview.total_word_count} 字）
                  </span>
                  <button
                    type="button"
                    onClick={() => setAssembledPreview(null)}
                    className="text-[10px] text-stone-400 hover:text-stone-600"
                  >
                    关闭
                  </button>
                </div>
                {assembledPreview.preflight_warnings.length > 0 && (
                  <div className="space-y-1 rounded-xl bg-amber-50/85 p-2 text-[10px] text-amber-800">
                    <div className="font-semibold">交稿前自检提醒：</div>
                    {assembledPreview.preflight_warnings.map((w, idx) => (
                      <div key={idx}>• {w}</div>
                    ))}
                  </div>
                )}
                <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-xl bg-stone-50 p-2.5 font-sans text-[11px] leading-relaxed text-stone-700">
                  {assembledPreview.markdown || "暂无内容"}
                </pre>
              </div>
            )}

            {/* Saved Section Cards */}
            {loadingDrafts && draftMetas.length === 0 ? (
              <div className="flex items-center justify-center gap-1.5 py-6 text-xs text-stone-400">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>正在加载草稿...</span>
              </div>
            ) : draftMetas.length === 0 && outlines.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-claude-200/80 bg-white/60 p-4 text-center text-xs leading-relaxed text-stone-400">
                AI 每写完一章会自动保存在这里，支持随时查看历史版本、手动微调或一键汇总导出，再也不怕长文改丢段落。
              </div>
            ) : (
              <div className="space-y-2">
                {draftMetas.map((meta) => {
                  const isOpen = activeSectionId === meta.section_id;
                  return (
                    <div
                      key={meta.section_id}
                      data-testid={`draft-card-${meta.section_id}`}
                      className="rounded-xl border border-stone-200/85 bg-white/90 p-3 text-xs shadow-2xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate font-semibold text-stone-800">{meta.title}</span>
                            <span className="shrink-0 rounded-full bg-claude-50 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-claude-700">
                              v{meta.version}
                            </span>
                          </div>
                          <div className="mt-0.5 text-[10px] text-stone-400">
                            {meta.word_count} 字 · {meta.status === "revised" ? "已修改" : meta.status === "approved" ? "已定稿" : "已保存"}
                          </div>
                        </div>
                        <button
                          type="button"
                          data-testid={`edit-draft-btn-${meta.section_id}`}
                          onClick={() => void openSectionEditor(meta.section_id)}
                          className="shrink-0 rounded-lg bg-stone-100 px-2 py-1 text-[10px] font-medium text-stone-700 transition hover:bg-claude-50 hover:text-claude-700"
                        >
                          {isOpen ? "收起" : "查看 / 修改"}
                        </button>
                      </div>

                      {!isOpen && meta.summary && (
                        <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-stone-500">
                          {meta.summary}
                        </p>
                      )}

                      {isOpen && (
                        <div className="mt-2.5 space-y-2 border-t border-stone-100 pt-2.5">
                          {sectionVersions.length > 1 && (
                            <div className="flex items-center justify-between gap-1.5 rounded-lg bg-stone-50 px-2 py-1 text-[10px]">
                              <span className="inline-flex items-center gap-1 text-stone-500">
                                <History className="h-3 w-3" />
                                历史版本：
                              </span>
                              <div className="flex items-center gap-1">
                                <select
                                  aria-label="选择草稿历史版本"
                                  data-testid={`version-select-${meta.section_id}`}
                                  value={previewVersion ?? meta.version}
                                  onChange={(e) => handleSelectVersion(Number(e.target.value))}
                                  className="rounded border border-stone-200 bg-white px-1.5 py-0.5 text-[10px] text-stone-700"
                                >
                                  {sectionVersions.map((v) => (
                                    <option key={v.version} value={v.version}>
                                      v{v.version} ({v.word_count}字 · {v.change_note || "保存"})
                                    </option>
                                  ))}
                                </select>
                                {previewVersion !== null && previewVersion !== meta.version && (
                                  <button
                                    type="button"
                                    disabled={savingDraft}
                                    data-testid={`restore-version-btn-${meta.section_id}`}
                                    onClick={() => void handleSaveSectionDraft(previewVersion)}
                                    className="inline-flex items-center gap-0.5 rounded bg-amber-50 px-1.5 py-0.5 font-medium text-amber-700 ring-1 ring-amber-200 hover:bg-amber-100"
                                  >
                                    <RotateCcw className="h-2.5 w-2.5" />
                                    恢复此版
                                  </button>
                                )}
                              </div>
                            </div>
                          )}

                          <input
                            type="text"
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            className="w-full rounded-lg border border-stone-200 px-2 py-1 text-[11px] font-medium text-stone-800 outline-none focus:border-claude-400"
                          />
                          <textarea
                            rows={8}
                            data-testid={`edit-draft-textarea-${meta.section_id}`}
                            value={editContent}
                            onChange={(e) => setEditContent(e.target.value)}
                            className="w-full rounded-xl border border-stone-200 p-2 text-[11px] leading-relaxed text-stone-700 outline-none focus:border-claude-400"
                          />
                          <div className="flex items-center justify-between gap-1.5">
                            <button
                              type="button"
                              onClick={() =>
                                onQuickPrompt(
                                  `请先调用 read_section_draft 读取章节「${meta.title}」(section_id="${meta.section_id}") 的最新草稿，帮我进一步充实论证细节与学术表达，完成后调用 save_section_draft 保存新版本。`
                                )
                              }
                              className="inline-flex items-center gap-1 rounded-lg bg-claude-50 px-2 py-1 text-[10px] font-medium text-claude-700 hover:bg-claude-100"
                            >
                              <Wand2 className="h-3 w-3" />
                              <span>让 AI 润色本章</span>
                            </button>
                            <button
                              type="button"
                              disabled={savingDraft}
                              data-testid={`save-draft-btn-${meta.section_id}`}
                              onClick={() => void handleSaveSectionDraft()}
                              className="brand-gradient-bg inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[10.5px] font-medium text-white shadow-2xs disabled:opacity-50"
                            >
                              <Save className="h-3 w-3" />
                              <span>{savingDraft ? "保存中..." : "保存修改"}</span>
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}

                {/* Outline sections not yet drafted */}
                {outlines
                  .filter((o) => !draftMetas.some((d) => d.section_id === o.section_id))
                  .map((o) => (
                    <div
                      key={`pending_${o.section_id}`}
                      className="flex items-center justify-between gap-2 rounded-xl border border-dashed border-stone-200 bg-white/60 p-2.5 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-medium text-stone-600">{o.title}</div>
                        <div className="text-[10px] text-stone-400">
                          大纲待写章节{o.target_words ? ` · 约 ${o.target_words} 字` : ""}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          onQuickPrompt(
                            `请按照已确认的大纲与评分要求，开始撰写章节「${o.title}」(section_id="${o.section_id}") 的完整正文，写完后立即调用 save_section_draft 保存草稿。`
                          )
                        }
                        className="shrink-0 rounded-lg bg-claude-50 px-2 py-1 text-[10px] font-medium text-claude-700 transition hover:bg-claude-100"
                      >
                        让 AI 写这章
                      </button>
                    </div>
                  ))}
              </div>
            )}
          </div>
        )}

        {tab === "review" && (
          <div className="space-y-3" data-testid="inspector-review-panel">
            {/* Top Review Trigger Card */}
            <div className="rounded-2xl border border-claude-200/80 bg-white/90 p-3 shadow-2xs">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-[11px] font-semibold text-stone-800">全文审校建议</div>
                  <div className="mt-0.5 text-[10px] text-stone-500">
                    待处理 <span className="font-semibold text-claude-700">{openReviewIssues.length}</span> 条
                    {resolvedReviewIssues.length > 0 && ` · 已处理 ${resolvedReviewIssues.length} 条`}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={runningReview || !sessionId}
                  data-testid="run-full-review-btn"
                  onClick={() => void handleRunFullReview()}
                  className="brand-gradient-bg inline-flex items-center gap-1 rounded-xl px-3 py-1.5 text-[11px] font-medium text-white shadow-2xs transition hover:opacity-95 disabled:opacity-55"
                >
                  {runningReview ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      <span>审校中...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-3.5 w-3.5" />
                      <span>{reviewIssues.length > 0 ? "重新全面审校" : "发起全面审校"}</span>
                    </>
                  )}
                </button>
              </div>

              {reviewSummary && (
                <p className="mt-2 rounded-xl bg-claude-50/60 px-2.5 py-1.5 text-[10.5px] leading-relaxed text-stone-700">
                  {reviewSummary}
                </p>
              )}

              {reviewIssues.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1 border-t border-stone-100 pt-2">
                  {(
                    [
                      { key: "all", label: "全部" },
                      { key: "rubric_gap", label: "评分点" },
                      { key: "logic", label: "逻辑" },
                      { key: "evidence_refs", label: "文献/数据" },
                      { key: "format_consistency", label: "字数/格式" },
                      { key: "narrative_deai", label: "去套话" },
                    ] as const
                  ).map((f) => (
                    <button
                      key={f.key}
                      type="button"
                      onClick={() => setDimFilter(f.key)}
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium transition ${
                        dimFilter === f.key
                          ? "bg-claude-600 text-white"
                          : "bg-stone-100 text-stone-600 hover:bg-stone-200/80"
                      }`}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Open Review Issues */}
            {openReviewIssues.length === 0 && resolvedReviewIssues.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-claude-200/80 bg-white/60 p-4 text-center text-xs leading-relaxed text-stone-400">
                写完草稿后点击上方「发起全面审校」，系统将跳出当前对话视角，对照老师评分标准逐条检查遗漏点、引用编号、占位符与套话。
              </div>
            ) : (
              <div className="space-y-2.5">
                {openReviewIssues
                  .filter((i) => dimFilter === "all" || i.dimension === dimFilter)
                  .map((iss) => (
                    <div
                      key={iss.issue_id}
                      data-testid={`review-issue-${iss.issue_id}`}
                      className="rounded-xl border border-stone-200/90 bg-white p-3 text-xs shadow-2xs"
                    >
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`rounded-full px-1.5 py-0.5 text-[9.5px] font-semibold ring-1 ${
                              (SEVERITY_BADGE_MAP[iss.severity] || SEVERITY_BADGE_MAP.major).cls
                            }`}
                          >
                            {REVIEW_SEVERITY_LABELS[iss.severity] || "重要建议"}
                          </span>
                          <span className="rounded-md bg-stone-100 px-1.5 py-0.5 text-[9.5px] font-medium text-stone-600">
                            {REVIEW_DIMENSION_LABELS[iss.dimension] || iss.dimension}
                          </span>
                        </div>
                        <span className="font-mono text-[9.5px] text-stone-400">
                          {iss.section_id ? `章节 ${iss.section_id}` : "全文"} · {iss.issue_id}
                        </span>
                      </div>

                      {iss.quote && (
                        <div className="mb-1.5 rounded-lg border-l-2 border-claude-300 bg-stone-50 px-2 py-1 text-[10.5px] italic text-stone-500">
                          “{iss.quote}”
                        </div>
                      )}

                      <p className="text-[11.5px] font-medium leading-relaxed text-stone-800">{iss.problem}</p>
                      {iss.suggestion && (
                        <p className="mt-1 text-[11px] leading-relaxed text-stone-600">
                          <span className="font-semibold text-claude-700">修改建议：</span>
                          {iss.suggestion}
                        </p>
                      )}

                      <div className="mt-2.5 flex items-center gap-1.5 border-t border-stone-100 pt-2">
                        <button
                          type="button"
                          data-testid={`issue-ai-fix-${iss.issue_id}`}
                          onClick={() =>
                            onQuickPrompt(
                              `请针对审校建议 ${iss.issue_id}${
                                iss.section_id ? `（先调用 read_section_draft 读取章节 "${iss.section_id}" 最新草稿）` : ""
                              }进行修改：\n- 问题：${iss.problem}\n- 修改建议：${iss.suggestion}\n完成后请调用 save_section_draft 保存新版本草稿，并将 resolved_issue_ids 设为 ["${iss.issue_id}"]（或调用 resolve_review_issue 标记完成）。`
                            )
                          }
                          className="brand-gradient-bg inline-flex flex-1 items-center justify-center gap-1 rounded-lg py-1.5 text-[10.5px] font-medium text-white shadow-2xs transition hover:opacity-95"
                        >
                          <Wand2 className="h-3 w-3" />
                          <span>让 AI 按此修改</span>
                        </button>
                        <button
                          type="button"
                          disabled={updatingIssueId === iss.issue_id}
                          data-testid={`issue-self-edited-${iss.issue_id}`}
                          onClick={() => void handleIssueDecision(iss.issue_id, "user_edited", "我已手动修改")}
                          className="rounded-lg border border-teal-200 bg-teal-50/70 px-2 py-1.5 text-[10.5px] font-medium text-teal-700 transition hover:bg-teal-100"
                        >
                          我已自改
                        </button>
                        <button
                          type="button"
                          disabled={updatingIssueId === iss.issue_id}
                          data-testid={`issue-dismiss-${iss.issue_id}`}
                          onClick={() => void handleIssueDecision(iss.issue_id, "dismissed", "确认无需修改")}
                          className="rounded-lg border border-stone-200 bg-stone-50 px-2 py-1.5 text-[10.5px] text-stone-500 transition hover:bg-stone-100 hover:text-stone-700"
                        >
                          忽略
                        </button>
                      </div>
                    </div>
                  ))}

                {openReviewIssues.length === 0 && resolvedReviewIssues.length > 0 && (
                  <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/50 p-3 text-center text-xs text-emerald-700">
                    本轮待处理审校建议已全部清零，可以导出终稿啦！
                  </div>
                )}

                {/* Resolved Issues Collapsible */}
                {resolvedReviewIssues.length > 0 && (
                  <div className="pt-1">
                    <button
                      type="button"
                      data-testid="toggle-resolved-issues-btn"
                      onClick={() => setShowResolvedIssues((v) => !v)}
                      className="flex w-full items-center justify-between rounded-xl bg-stone-100/75 px-3 py-1.5 text-[10.5px] font-medium text-stone-600 hover:bg-stone-200/60"
                    >
                      <span>已处理的审校记录（{resolvedReviewIssues.length}）</span>
                      <ChevronDown
                        className={`h-3.5 w-3.5 transition ${showResolvedIssues ? "rotate-180" : ""}`}
                      />
                    </button>
                    {showResolvedIssues && (
                      <div className="mt-2 space-y-2">
                        {resolvedReviewIssues.map((iss) => {
                          const st = ISSUE_STATUS_LABEL[iss.status] || ISSUE_STATUS_LABEL.accepted;
                          return (
                            <div
                              key={iss.issue_id}
                              data-testid={`resolved-issue-${iss.issue_id}`}
                              className="rounded-xl border border-stone-200/70 bg-white/70 p-2.5 text-[11px] text-stone-500"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className={`rounded-full px-1.5 py-0.5 text-[9.5px] font-medium ${st.cls}`}>
                                  {st.label}
                                </span>
                                <button
                                  type="button"
                                  onClick={() => void handleIssueDecision(iss.issue_id, "open")}
                                  className="text-[10px] text-claude-600 hover:underline"
                                >
                                  重新打开
                                </button>
                              </div>
                              <p className="mt-1 line-clamp-2 text-stone-600">{iss.problem}</p>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {tab === "refs" && (
          <div className="space-y-2.5">
            {refs.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-claude-200/80 bg-white/60 p-4 text-center text-xs text-stone-400">
                仅收录经学术检索核验或你上传的真实文献，杜绝虚假引用。
              </div>
            ) : (
              refs.map((r) => (
                <div
                  key={r.ref_index}
                  className="rounded-xl border border-stone-200/85 bg-white/85 p-3 text-xs shadow-2xs"
                >
                  <div className="mb-1 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-[11px] font-semibold text-claude-600">[{r.ref_index}]</span>
                      {r.verification_status && (
                        <span
                          className={`rounded-full px-1.5 py-0.5 text-[9px] font-medium ring-1 ${
                            (REF_BADGE_MAP[r.verification_status] || REF_BADGE_MAP.verified).cls
                          }`}
                        >
                          {(REF_BADGE_MAP[r.verification_status] || REF_BADGE_MAP.verified).label}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => copyRef(r.formatted_citation, r.ref_index)}
                      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] text-stone-400 transition hover:bg-claude-50 hover:text-claude-600"
                    >
                      {copiedIdx === r.ref_index ? (
                        <>
                          <Check className="h-3 w-3 text-teal-500" /> 已复制
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" /> 复制引文
                        </>
                      )}
                    </button>
                  </div>
                  <p className="text-[11px] leading-relaxed text-stone-700">{r.formatted_citation}</p>
                  {r.verification_note && (
                    <p className="mt-1 rounded-lg bg-amber-50/70 px-2 py-1 text-[10px] leading-relaxed text-amber-700">
                      {r.verification_note}
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {tab === "artifacts" && (
          <div className="space-y-3">
            <GuardrailCard
              guardrails={guardrails}
              deliveryLevel={deliveryLevel}
              onChangeLevel={(lv) => setDeliveryLevel(lv)}
              onWaiveGate={async (gateId, reason) => {
                await api.waiveGuardrail(sessionId, {
                  gate_id: gateId,
                  reason,
                  snapshot_id: state?.active_snapshot_id,
                });
                await refreshGuardrails(sessionId, deliveryLevel);
                onNotify?.(`已签发 ${gateId} 知情豁免令牌（将如实记录于交付清单）`);
              }}
              onDeliver={async (lv, fmt) => {
                setDelivering(true);
                try {
                  const res = await api.deliverManuscript(sessionId, {
                    delivery_level: lv,
                    target_format: fmt,
                    output_path: `course_paper.${fmt}`,
                  });
                  onStateSync?.(res.state);
                  await refreshGuardrails(sessionId, lv);
                  if (res.ok) {
                    onNotify?.(`四步交付成功（${res.validation?.status || "structure_passed"}）`);
                  } else {
                    onNotify?.(res.error || "门禁拦截，请先处理未通过项或签发豁免");
                  }
                } catch (e) {
                  onNotify?.(e instanceof Error ? e.message : "交付失败");
                } finally {
                  setDelivering(false);
                }
              }}
              delivering={delivering}
            />
            {placeholders.length > 0 && (
              <div className="space-y-1.5 rounded-2xl border border-claude-200/75 bg-claude-50/35 p-2.5">
                <div className="flex items-center gap-1 text-[10.5px] font-semibold text-claude-700">
                  <AlertCircle className="h-3 w-3" />
                  <span>待补实测数据与截图（未完成 {openPlaceholders} 项）</span>
                </div>
                {placeholders.map((p) => (
                  <div
                    key={p.placeholder_id}
                    className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                      p.resolved
                        ? "border-teal-200/70 bg-teal-50/40 text-stone-500 line-through"
                        : "border-claude-200/80 bg-white/85 text-stone-800"
                    }`}
                  >
                    <span className="mr-1.5 font-mono text-[10px] font-semibold text-claude-600">
                      {p.placeholder_id}
                    </span>
                    <span>{p.description}</span>
                  </div>
                ))}
              </div>
            )}
            {artifacts.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-claude-200/80 bg-white/60 p-4 text-center text-xs text-stone-400">
                生成的 Matplotlib 实验图表与导出的 Word / LaTeX 文档会显示在这里。
              </div>
            ) : (
              artifacts.map((art) => {
                const href = api.artifactUrl(art.url);
                return (
                  <div
                    key={`${art.kind}_${art.name}`}
                    className="overflow-hidden rounded-xl border border-stone-200/80 bg-white/90 shadow-2xs"
                  >
                    {art.is_image && (
                      <a href={href} target="_blank" rel="noreferrer" className="block bg-white p-2">
                        <img
                          src={href}
                          alt={art.name}
                          className="max-h-40 w-full rounded-lg object-contain"
                        />
                      </a>
                    )}
                    <div className="flex items-center justify-between border-t border-claude-50 px-3 py-2">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-medium text-stone-800">{art.name}</div>
                        <div className="text-[10px] text-stone-400">
                          {art.kind === "exports" ? "定稿导出" : "沙箱图表"}
                        </div>
                      </div>
                      <a
                        href={href}
                        download={art.name}
                        className="inline-flex items-center gap-1 rounded-lg bg-claude-50 px-2.5 py-1 text-[11px] font-medium text-claude-700 transition hover:bg-claude-100"
                      >
                        <Download className="h-3 w-3" />
                        下载
                      </a>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}
      </div>

      {/* Collapsible Runtime Tracing & Token Watermark Footer */}
      {traces && traces.totals.span_count > 0 && (
        <details className="border-t border-stone-200/70 bg-stone-50/70 px-3 py-2 text-[10.5px] text-stone-600">
          <summary className="cursor-pointer select-none font-medium text-stone-700">
            运行轨迹与消耗 · {traces.totals.prompt_tokens + traces.totals.completion_tokens} tok · {(traces.totals.latency_ms / 1000).toFixed(1)}s
          </summary>
          <div className="mt-1.5 space-y-1">
            {Object.entries(traces.by_role).map(([role, r]) => (
              <div key={role} className="flex justify-between font-mono text-[10px]">
                <span>{role} ({r.calls})</span>
                <span>{r.prompt_tokens + r.completion_tokens} tok</span>
              </div>
            ))}
          </div>
        </details>
      )}

      {/* Quick Workflow & Export Footer */}
      <div className="grid grid-cols-3 gap-1.5 border-t border-stone-200/80 p-3">
        <button
          type="button"
          onClick={() => {
            setTab("review");
            void handleRunFullReview();
          }}
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/85 bg-white/90 py-2 text-[11px] font-medium text-claude-700 transition hover:border-claude-300 hover:bg-claude-50/70"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          全文审校
        </button>
        <button
          type="button"
          onClick={() =>
            onQuickPrompt(
              "请将当前已保存的全部章节草稿（调用 document_exporter 并设置 use_saved_drafts=true）整理导出为规范排版的 Word (.docx) 文档。"
            )
          }
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/85 bg-white/90 py-2 text-[11px] font-medium text-claude-700 transition hover:border-claude-300 hover:bg-claude-50/70"
        >
          <FileOutput className="h-3.5 w-3.5" />
          导出Word
        </button>
        <button
          type="button"
          onClick={() =>
            onQuickPrompt(
              "请加载 polish_and_defense 并调用 export_defense_pptx，根据当前报告生成一份 8–10 页可编辑的 16:9 蓝紫粉白学术答辩 PPT（含演讲者备注与高质量版式节奏），并附 6 道高频追问 Q&A。"
            )
          }
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/85 bg-white/90 py-2 text-[11px] font-medium text-claude-700 transition hover:border-claude-300 hover:bg-claude-50/70"
        >
          <Presentation className="h-3.5 w-3.5" />
          答辩PPT
        </button>
      </div>

      <EvidenceDrawer
        open={showEvidenceDrawer}
        onClose={() => setShowEvidenceDrawer(false)}
        evidences={evData.evidences}
        claims={evData.claims}
        datasets={evData.datasets}
        references={refs}
        deliveries={evData.deliveries}
      />

      <ConflictMergeModal
        conflict={conflictModal}
        onClose={() => setConflictModal(null)}
        onResolve={async (merged, latestRev, latestSecVer) => {
          if (!conflictModal || !sessionId) return;
          const res = await api.saveDraft(sessionId, conflictModal.section_id, {
            title: editTitle.trim() || conflictModal.section_id,
            content_md: merged,
            status: "revised",
            change_note: "409 冲突三方合并保存",
            base_section_version: latestSecVer,
            expected_state_revision: latestRev,
          });
          onStateSync?.(res.state);
          setEditContent(res.draft.content_md);
          setPreviewVersion(res.draft.version);
          setSectionVersions(res.versions || []);
          setConflictModal(null);
          onNotify?.(`冲突合并保存成功（v${res.draft.version}）`);
        }}
      />
    </aside>
  );
}
