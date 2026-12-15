import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Download,
  FileOutput,
  ListTree,
  Pencil,
  Plus,
  Presentation,
  ShieldCheck,
  Target,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  ArtifactItem,
  AssignmentBrief,
  AuditGateStatus,
  CitationStyleType,
  RubricCoverageStatus,
  RubricItem,
  SessionState,
  VerificationStatus,
} from "../types";
import {
  CITATION_STYLE_LABELS,
  CITATION_STYLE_OPTIONS,
  DISCIPLINE_LABELS,
} from "../types";

const REF_BADGE_MAP: Record<VerificationStatus, { label: string; cls: string }> = {
  verified: { label: "已核验", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200/80" },
  check_suggested: { label: "需核对", cls: "bg-amber-50 text-amber-700 ring-amber-200/80" },
  needs_fix: { label: "必修正", cls: "bg-rose-50 text-rose-700 ring-rose-200/80" },
  unverifiable: { label: "待人工", cls: "bg-stone-100 text-stone-600 ring-stone-200/80" },
  unverified: { label: "未核验", cls: "bg-stone-100 text-stone-500 ring-stone-200/80" },
};

const GATE_STYLE_MAP: Record<AuditGateStatus, { label: string; cls: string }> = {
  passed: { label: "通过", cls: "bg-emerald-50 text-emerald-700" },
  warning: { label: "留意", cls: "bg-amber-50 text-amber-700" },
  failed: { label: "阻塞", cls: "bg-rose-50 text-rose-700" },
  pending: { label: "待检", cls: "bg-stone-100 text-stone-500" },
};

const RUBRIC_STATUS_MAP: Record<RubricCoverageStatus, { label: string; cls: string }> = {
  covered: { label: "已覆盖", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200/80" },
  partial: { label: "部分落实", cls: "bg-amber-50 text-amber-700 ring-amber-200/80" },
  planned: { label: "已入大纲", cls: "bg-sky-50 text-sky-700 ring-sky-200/80" },
  uncovered: { label: "未覆盖", cls: "bg-claude-50 text-claude-700 ring-claude-200/80" },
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
  savingBrief?: boolean;
  onClose?: () => void;
  /** Frameless desktop window: leave room for the window buttons in the top-right corner. */
  reserveTitleBar?: boolean;
  onToggleMaximize?: () => void;
}

type TabKey = "outline" | "refs" | "placeholders" | "artifacts";

export function InspectorPanel({
  state,
  artifacts,
  onQuickPrompt,
  onCitationStyleChange,
  onUpdateBrief,
  onParseBriefText,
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
  const brief = state?.assignment_brief || null;
  const rubrics = state?.rubric_items || [];
  const auditGates = state?.audit_gates || [];
  const refs = state?.verified_references || [];
  const placeholders = state?.placeholders || [];
  const openPlaceholders = placeholders.filter((p) => !p.resolved).length;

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
    <aside className="glass-panel flex h-full w-[316px] shrink-0 flex-col border-y-0 border-r-0">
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

        <div className="grid grid-cols-4 gap-1 rounded-xl bg-stone-100/75 p-1 text-[11px] font-medium">
          {(
            [
              { key: "outline", label: "大纲", icon: ListTree, count: outlines.length },
              { key: "refs", label: "引文", icon: BookOpen, count: refs.length },
              { key: "placeholders", label: "待补", icon: AlertCircle, count: openPlaceholders },
              { key: "artifacts", label: "文件", icon: FileOutput, count: artifacts.length },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = tab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setTab(t.key)}
                className={`flex flex-col items-center gap-0.5 rounded-lg py-1.5 transition ${
                  active
                    ? "bg-white text-claude-700 shadow-sm"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                <div className="flex items-center gap-1">
                  <Icon className="h-3 w-3" />
                  <span>{t.label}</span>
                </div>
                {t.count > 0 && (
                  <span
                    className={`text-[9px] ${
                      t.key === "placeholders" && openPlaceholders > 0
                        ? "font-semibold text-claude-500"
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

        {tab === "placeholders" && (
          <div className="space-y-2.5">
            {placeholders.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-teal-200/80 bg-teal-50/30 p-4 text-center text-xs text-teal-700/80">
                暂无待补齐的实测数据或截图占位符。
              </div>
            ) : (
              placeholders.map((p) => (
                <div
                  key={p.placeholder_id}
                  className={`rounded-xl border p-3 text-xs ${
                    p.resolved
                      ? "border-teal-200/70 bg-teal-50/40 text-stone-500"
                      : "border-claude-200/80 bg-claude-50/50 text-stone-800"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] font-semibold text-claude-600">{p.placeholder_id}</span>
                    <span className="text-[10px] text-stone-400">{p.section_id || "正文"}</span>
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed">{p.description}</p>
                </div>
              ))
            )}
          </div>
        )}

        {tab === "artifacts" && (
          <div className="space-y-3">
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

      {/* Quick Workflow & Export Footer */}
      <div className="grid grid-cols-3 gap-1.5 border-t border-stone-200/80 p-3">
        <button
          type="button"
          onClick={() =>
            onQuickPrompt(
              "请加载 rubric_peer_review 对当前文档执行四轮交稿门禁与 12 轴法医一致性终审，并更新审计门禁状态。"
            )
          }
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/85 bg-white/90 py-2 text-[11px] font-medium text-claude-700 transition hover:border-claude-300 hover:bg-claude-50/70"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          终审
        </button>
        <button
          type="button"
          onClick={() => onQuickPrompt("请把当前已完成的报告内容整理并导出为规范排版的 Word (.docx) 文档。")}
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/85 bg-white/90 py-2 text-[11px] font-medium text-claude-700 transition hover:border-claude-300 hover:bg-claude-50/70"
        >
          <FileOutput className="h-3.5 w-3.5" />
          Word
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
    </aside>
  );
}
