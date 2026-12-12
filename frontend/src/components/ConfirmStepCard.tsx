import { useState } from "react";
import { CheckCircle2, Sparkles } from "lucide-react";
import type { PendingConfirmStep } from "../types";
import { MarkdownView } from "./MarkdownView";

interface Props {
  item: PendingConfirmStep;
  onResolve: (
    requestId: string,
    payload: { confirmed: boolean; selected_option: string; user_comment?: string }
  ) => Promise<void>;
}

export function ConfirmStepCard({ item, onResolve }: Props) {
  const [submitting, setSubmitting] = useState(false);
  const [customText, setCustomText] = useState("");

  if (item.resolved) {
    return (
      <div className="my-2.5 flex items-center gap-2 rounded-xl border border-violet-200/70 bg-violet-50/70 px-3.5 py-2 text-xs text-violet-800">
        <CheckCircle2 className="h-3.5 w-3.5 text-violet-500" />
        <span className="font-medium">已确认步骤 · {item.resolved.selected_option}</span>
        {item.resolved.user_comment && (
          <span className="truncate text-violet-600/80">（{item.resolved.user_comment}）</span>
        )}
      </div>
    );
  }

  const pickOption = async (opt: string, idx: number) => {
    setSubmitting(true);
    const isRejectOrModify = /取消|暂缓|暂不|拒绝|退回|调整大纲|修改大纲|重新规划/.test(opt);
    try {
      await onResolve(item.request_id, {
        confirmed: idx === 0 || !isRejectOrModify,
        selected_option: opt,
      });
    } finally {
      setSubmitting(false);
    }
  };

  const submitCustom = async () => {
    if (!customText.trim()) return;
    setSubmitting(true);
    try {
      await onResolve(item.request_id, {
        confirmed: false,
        selected_option: "自定义修改意见",
        user_comment: customText.trim(),
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="my-3 overflow-hidden rounded-2xl border border-violet-200/90 bg-gradient-to-br from-white/95 via-indigo-50/40 to-violet-50/70 shadow-sm backdrop-blur-md">
      <div className="flex items-center justify-between border-b border-violet-200/60 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-violet-500" />
          <span className="text-xs font-semibold text-slate-800">里程碑确认 · {item.step_title}</span>
        </div>
        <span className="rounded-full bg-violet-100/80 px-2.5 py-0.5 text-[11px] font-medium text-violet-700">
          由你拍板推进
        </span>
      </div>

      <div className="px-4 py-3">
        <div className="rounded-xl bg-white/80 px-3.5 py-2.5 ring-1 ring-violet-100/80">
          <MarkdownView content={item.summary} />
        </div>

        <div className="mt-3.5 flex flex-col gap-2">
          {item.options.map((opt, idx) => (
            <button
              key={opt}
              type="button"
              disabled={submitting}
              onClick={() => pickOption(opt, idx)}
              className={`group flex items-center justify-between rounded-xl px-3.5 py-2.5 text-left text-xs font-medium transition disabled:opacity-50 ${
                idx === 0
                  ? "brand-gradient-bg text-white shadow-sm hover:opacity-95"
                  : "border border-violet-200/80 bg-white/90 text-slate-700 hover:border-violet-400 hover:bg-violet-50/60"
              }`}
            >
              <span className="flex items-center gap-2">
                <span
                  className={`inline-flex h-5 w-5 items-center justify-center rounded-md text-[11px] font-semibold ${
                    idx === 0 ? "bg-white/20 text-white" : "bg-violet-100 text-violet-700"
                  }`}
                >
                  {idx + 1}
                </span>
                <span>{opt}</span>
              </span>
              {idx === 0 && (
                <span className="ml-2 shrink-0 whitespace-nowrap rounded-full bg-white/20 px-2 py-0.5 text-[10px] font-semibold">
                  推荐
                </span>
              )}
            </button>
          ))}
        </div>

        {item.allow_custom_input && (
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              value={customText}
              onChange={(e) => setCustomText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void submitCustom();
                }
              }}
              placeholder="或者直接输入自定义修改意见…"
              className="flex-1 rounded-xl border border-violet-200/90 bg-white px-3 py-2 text-xs text-slate-800 outline-none focus:border-violet-400"
            />
            <button
              type="button"
              disabled={submitting || !customText.trim()}
              onClick={submitCustom}
              className="shrink-0 whitespace-nowrap rounded-xl border border-violet-300 bg-violet-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-violet-700 disabled:opacity-40"
            >
              发送意见
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
