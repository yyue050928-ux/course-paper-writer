import { useState } from "react";
import { AlertTriangle, Check, ShieldCheck, Terminal, X } from "lucide-react";
import type { PendingToolApproval } from "../types";
import { TOOL_LABELS } from "../types";

interface Props {
  item: PendingToolApproval;
  onResolve: (
    requestId: string,
    decision: "approve" | "approve_session" | "reject",
    feedback?: string
  ) => Promise<void>;
}

export function ApprovalCard({ item, onResolve }: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [showReject, setShowReject] = useState(false);
  const [feedback, setFeedback] = useState("");

  const label = TOOL_LABELS[item.tool] || item.tool;

  if (item.resolved) {
    const isRejected = item.resolved.decision === "reject";
    return (
      <div
        className={`my-2.5 flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs ${
          isRejected
            ? "border-rose-200/80 bg-rose-50/70 text-rose-700"
            : "border-stone-200/80 bg-white/90 text-stone-600"
        }`}
      >
        {isRejected ? (
          <X className="h-3.5 w-3.5 text-rose-500" />
        ) : (
          <Check className="h-3.5 w-3.5 text-emerald-600" />
        )}
        <span className="font-medium">
          {isRejected
            ? `已跳过 · ${label}`
            : item.resolved.decision === "approve_session"
              ? `本会话自动允许 · ${label}`
              : `已批准执行 · ${label}`}
        </span>
        {item.resolved.feedback && (
          <span className="truncate text-stone-500">（{item.resolved.feedback}）</span>
        )}
      </div>
    );
  }

  const submit = async (decision: "approve" | "approve_session" | "reject") => {
    setSubmitting(true);
    try {
      await onResolve(item.request_id, decision, feedback.trim());
    } finally {
      setSubmitting(false);
    }
  };

  const isPython = item.tool === "python_sandbox";
  const isExport = item.tool === "document_exporter";
  const isPptx = item.tool === "export_defense_pptx";
  const isOverwrite = (isExport || isPptx) && item.export_exists;

  return (
    <div
      className={`my-3 overflow-hidden rounded-2xl border shadow-sm backdrop-blur-md transition ${
        isOverwrite
          ? "border-rose-300/90 bg-rose-50/75"
          : "border-claude-200/90 bg-gradient-to-br from-white/95 via-claude-50/50 to-stone-50/80"
      }`}
    >
      <div className="flex items-center justify-between border-b border-claude-200/60 px-4 py-2.5">
        <div className="flex items-center gap-2">
          {isOverwrite ? (
            <AlertTriangle className="h-4 w-4 text-rose-500" />
          ) : isPython ? (
            <Terminal className="h-4 w-4 text-claude-500" />
          ) : (
            <ShieldCheck className="h-4 w-4 text-claude-600" />
          )}
          <span className="text-xs font-semibold tracking-wide text-stone-800">
            {isOverwrite ? `覆盖确认 · ${label}` : `步骤审批 · ${label}`}
          </span>
          <span className="rounded-full bg-white/90 px-2 py-0.5 font-mono text-[11px] text-claude-700 ring-1 ring-claude-200/80">
            {item.tool}
          </span>
        </div>
        <span className="text-[11px] text-claude-600">等待你的确认</span>
      </div>

      <div className="px-4 py-3 text-xs">
        {isPython ? (
          <div>
            <div className="mb-2 flex items-center gap-3 text-[11px] text-stone-500">
              <span>
                计算目的：<strong className="text-claude-700">{String(item.args.purpose || "statistics")}</strong>
              </span>
              <span>超时限制：{String(item.args.timeout_sec || 20)}s</span>
            </div>
            <pre className="max-h-56 overflow-auto rounded-xl bg-[#1f1e1c] p-3.5 font-mono text-[12px] leading-relaxed text-[#f5f3ee]">
              <code>{String(item.args.code || "").trim()}</code>
            </pre>
          </div>
        ) : isExport ? (
          <div className="space-y-1.5 text-stone-700">
            <div>
              导出格式：<strong className="uppercase text-claude-700">{String(item.args.target_format || "docx")}</strong>
            </div>
            <div>
              目标路径：<code className="rounded bg-white/90 px-1.5 py-0.5 font-mono">{String(item.args.output_path || "")}</code>
            </div>
            {isOverwrite && (
              <p className="mt-2 rounded-lg bg-rose-100/80 px-3 py-1.5 font-medium text-rose-700">
                目标文件已存在，确认后将覆盖原文档。
              </p>
            )}
          </div>
        ) : isPptx ? (
          <div className="space-y-1.5 text-stone-700">
            <div>
              答辩标题：<strong className="text-claude-700">{String(item.args.deck_title || "课程答辩汇报")}</strong>
            </div>
            <div>
              预计页数：<strong>{1 + (Array.isArray(item.args.slides) ? item.args.slides.length : 0)} 页</strong>（含封面与演讲备注）
            </div>
            <div>
              目标路径：<code className="rounded bg-white/90 px-1.5 py-0.5 font-mono">{String(item.args.output_path || "defense_slides.pptx")}</code>
            </div>
            {isOverwrite && (
              <p className="mt-2 rounded-lg bg-rose-100/80 px-3 py-1.5 font-medium text-rose-700">
                目标 PPTX 文件已存在，确认后将覆盖原文件。
              </p>
            )}
          </div>
        ) : (
          <pre className="max-h-40 overflow-auto rounded-xl bg-white/90 p-3 font-mono text-[12px] text-stone-700 ring-1 ring-stone-200">
            {JSON.stringify(item.args, null, 2)}
          </pre>
        )}

        {showReject && (
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder="告诉 Agent 为什么拒绝或如何调整（选填）…"
              className="flex-1 rounded-xl border border-stone-200 bg-white px-3 py-1.5 text-xs text-stone-800 outline-none focus:border-claude-500"
            />
            <button
              type="button"
              disabled={submitting}
              onClick={() => submit("reject")}
              className="rounded-xl bg-rose-500 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-rose-600 disabled:opacity-50"
            >
              确认拒绝
            </button>
          </div>
        )}

        <div className="mt-3.5 flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={submitting}
            onClick={() => submit("approve")}
            className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:opacity-95 disabled:opacity-50 ${
              isOverwrite ? "bg-rose-500 hover:bg-rose-600" : "brand-gradient-bg"
            }`}
          >
            <Check className="h-3.5 w-3.5" />
            {isOverwrite ? "确认覆盖导出" : "批准执行"}
          </button>

          {!isOverwrite && (
            <button
              type="button"
              disabled={submitting}
              onClick={() => submit("approve_session")}
              className="rounded-xl border border-claude-200/90 bg-white/90 px-3.5 py-1.5 text-xs font-medium text-claude-700 transition hover:bg-claude-50 disabled:opacity-50"
            >
              本会话始终允许
            </button>
          )}

          <button
            type="button"
            disabled={submitting}
            onClick={() => (showReject ? submit("reject") : setShowReject(true))}
            className="rounded-xl border border-stone-200/90 bg-white/90 px-3.5 py-1.5 text-xs font-medium text-stone-600 transition hover:border-rose-300 hover:text-rose-700 disabled:opacity-50"
          >
            拒绝并反馈
          </button>
        </div>
      </div>
    </div>
  );
}
