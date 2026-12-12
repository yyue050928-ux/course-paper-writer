import { useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FileOutput,
  ListTree,
} from "lucide-react";
import { api } from "../api";
import type { ArtifactItem, SessionState } from "../types";

interface Props {
  state: SessionState | null;
  artifacts: ArtifactItem[];
  onQuickPrompt: (prompt: string) => void;
}

type TabKey = "outline" | "refs" | "placeholders" | "artifacts";

export function InspectorPanel({ state, artifacts, onQuickPrompt }: Props) {
  const [tab, setTab] = useState<TabKey>("outline");
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const outlines = state?.outline_sections || [];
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
      <div className="border-b border-violet-100/80 px-4 pt-4 pb-3">
        <div className="mb-3 flex items-center justify-between">
          <span className="text-xs font-semibold tracking-wide text-slate-800">一致性账本与产物</span>
          {state?.project_meta.citation_style && (
            <span className="rounded-full bg-violet-50 px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-violet-600">
              {state.project_meta.citation_style}
            </span>
          )}
        </div>

        <div className="grid grid-cols-4 gap-1 rounded-xl bg-violet-50/70 p-1 text-[11px] font-medium">
          {(
            [
              { key: "outline", label: "大纲", icon: ListTree, count: outlines.length },
              { key: "refs", label: "引文", icon: BookOpen, count: refs.length },
              { key: "placeholders", label: "待补", icon: AlertCircle, count: openPlaceholders },
              { key: "artifacts", label: "产物", icon: FileOutput, count: artifacts.length },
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
                    ? "bg-white text-violet-700 shadow-sm"
                    : "text-slate-500 hover:text-slate-800"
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
                        ? "font-semibold text-pink-500"
                        : "text-slate-400"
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
              <div className="rounded-2xl border border-dashed border-violet-200/80 bg-white/60 p-4 text-center text-xs text-slate-400">
                大纲确认后将自动同步各章节字数与写作进度。
              </div>
            ) : (
              <div className="space-y-2">
                {outlines.map((sec) => {
                  const done = sec.status === "completed" || sec.status === "revised";
                  return (
                    <div
                      key={sec.section_id}
                      className="rounded-xl border border-violet-100/90 bg-white/85 p-3 shadow-2xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-xs font-semibold text-slate-800">
                          <span className="mr-1.5 font-mono text-violet-500">{sec.section_id}</span>
                          {sec.title}
                        </div>
                        {done ? (
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-teal-500" />
                        ) : (
                          <span className="shrink-0 rounded-full bg-pink-50 px-2 py-0.5 text-[10px] text-pink-600">
                            {sec.status === "in_progress" ? "撰写中" : "待写"}
                          </span>
                        )}
                      </div>
                      {sec.target_words && (
                        <div className="mt-1 text-[10px] text-slate-400">预计约 {sec.target_words} 字</div>
                      )}
                      {sec.summary && (
                        <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">{sec.summary}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {(state?.symbol_table?.length || 0) > 0 && (
              <div>
                <div className="mb-2 text-[11px] font-semibold text-slate-500">统一符号表</div>
                <div className="space-y-1">
                  {state!.symbol_table.map((sym) => (
                    <div
                      key={sym.symbol}
                      className="flex items-center justify-between rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] ring-1 ring-violet-100"
                    >
                      <span className="font-mono font-semibold text-violet-700">{sym.symbol}</span>
                      <span className="truncate px-2 text-slate-600">{sym.meaning}</span>
                      <span className="text-[10px] text-slate-400">{sym.unit || "-"}</span>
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
              <div className="rounded-2xl border border-dashed border-violet-200/80 bg-white/60 p-4 text-center text-xs text-slate-400">
                仅收录经学术检索核验或你上传的真实文献，杜绝虚假引用。
              </div>
            ) : (
              refs.map((r) => (
                <div
                  key={r.ref_index}
                  className="rounded-xl border border-violet-100/90 bg-white/85 p-3 text-xs shadow-2xs"
                >
                  <div className="mb-1 flex items-center justify-between">
                    <span className="font-mono text-[11px] font-semibold text-blue-600">[{r.ref_index}]</span>
                    <button
                      type="button"
                      onClick={() => copyRef(r.formatted_citation, r.ref_index)}
                      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] text-slate-400 transition hover:bg-violet-50 hover:text-violet-600"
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
                  <p className="text-[11px] leading-relaxed text-slate-700">{r.formatted_citation}</p>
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
                      ? "border-teal-200/70 bg-teal-50/40 text-slate-500"
                      : "border-pink-200/80 bg-pink-50/50 text-slate-800"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] font-semibold text-pink-600">{p.placeholder_id}</span>
                    <span className="text-[10px] text-slate-400">{p.section_id || "正文"}</span>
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
              <div className="rounded-2xl border border-dashed border-violet-200/80 bg-white/60 p-4 text-center text-xs text-slate-400">
                生成的 Matplotlib 实验图表与导出的 Word / LaTeX 文档会显示在这里。
              </div>
            ) : (
              artifacts.map((art) => {
                const href = api.artifactUrl(art.url);
                return (
                  <div
                    key={`${art.kind}_${art.name}`}
                    className="overflow-hidden rounded-xl border border-violet-100 bg-white/90 shadow-2xs"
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
                    <div className="flex items-center justify-between border-t border-violet-50 px-3 py-2">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-medium text-slate-800">{art.name}</div>
                        <div className="text-[10px] text-slate-400">
                          {art.kind === "exports" ? "定稿导出" : "沙箱图表"}
                        </div>
                      </div>
                      <a
                        href={href}
                        download={art.name}
                        className="inline-flex items-center gap-1 rounded-lg bg-violet-50 px-2.5 py-1 text-[11px] font-medium text-violet-700 transition hover:bg-violet-100"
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

      {/* Quick Export Footer */}
      <div className="border-t border-violet-100/80 p-3">
        <button
          type="button"
          onClick={() => onQuickPrompt("请把当前已完成的报告内容整理并导出为规范排版的 Word (.docx) 文档。")}
          className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-violet-200/90 bg-white/90 py-2 text-xs font-medium text-violet-700 transition hover:border-violet-300 hover:bg-violet-50/70"
        >
          <FileOutput className="h-3.5 w-3.5" />
          一键请求导出 Word 定稿
        </button>
      </div>
    </aside>
  );
}
