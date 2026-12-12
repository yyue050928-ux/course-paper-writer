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
  Presentation,
  ShieldCheck,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  ArtifactItem,
  AuditGateStatus,
  CitationStyleType,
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

interface Props {
  state: SessionState | null;
  artifacts: ArtifactItem[];
  onQuickPrompt: (prompt: string) => void;
  onCitationStyleChange?: (style: CitationStyleType) => void;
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
  onClose,
  reserveTitleBar = false,
  onToggleMaximize,
}: Props) {
  const [tab, setTab] = useState<TabKey>("outline");
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [showCitationMenu, setShowCitationMenu] = useState(false);
  const citationMenuRef = useRef<HTMLDivElement | null>(null);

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
  const rubrics = state?.rubric_items || [];
  const auditGates = state?.audit_gates || [];
  const refs = state?.verified_references || [];
  const placeholders = state?.placeholders || [];
  const openPlaceholders = placeholders.filter((p) => !p.resolved).length;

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
                      {sec.target_words && (
                        <div className="mt-1 text-[10px] text-stone-400">预计约 {sec.target_words} 字</div>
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

            {rubrics.length > 0 && (
              <div>
                <div className="mb-2 flex items-center justify-between text-[11px] font-semibold text-stone-500">
                  <span>课程采分点对齐</span>
                  <span className="font-mono text-[10px] text-claude-600">
                    {rubrics.filter((r) => r.covered).length}/{rubrics.length}
                  </span>
                </div>
                <div className="space-y-1">
                  {rubrics.map((item, i) => (
                    <div
                      key={`${item.criterion}_${i}`}
                      className="flex items-center justify-between gap-2 rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] ring-1 ring-stone-200/80"
                    >
                      <span className="truncate text-stone-700">{item.criterion}</span>
                      <span
                        className={`shrink-0 text-[10px] font-medium ${
                          item.covered ? "text-emerald-700" : "text-claude-500"
                        }`}
                      >
                        {item.covered ? "已覆盖" : item.weight || "待补"}
                      </span>
                    </div>
                  ))}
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
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/80 bg-white/90 py-2 text-[11px] font-medium text-claude-600 transition hover:border-claude-300 hover:bg-claude-50/60"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          终审
        </button>
        <button
          type="button"
          onClick={() => onQuickPrompt("请把当前已完成的报告内容整理并导出为规范排版的 Word (.docx) 文档。")}
          className="flex items-center justify-center gap-1 rounded-xl border border-claude-200/90 bg-white/90 py-2 text-[11px] font-medium text-claude-700 transition hover:border-claude-300 hover:bg-stone-100/75"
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
          className="flex items-center justify-center gap-1 rounded-xl border border-stone-200/90 bg-white/90 py-2 text-[11px] font-medium text-stone-700 transition hover:border-claude-300 hover:bg-claude-50/60 hover:text-claude-700"
        >
          <Presentation className="h-3.5 w-3.5" />
          答辩PPT
        </button>
      </div>
    </aside>
  );
}
