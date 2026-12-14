import { useState } from "react";
import { CheckCircle2, Sparkles } from "lucide-react";
import type { PendingConfirmStep } from "../types";
import { MarkdownView } from "./MarkdownView";
import { detectPalettePresetFromText } from "./VisualPickerCard";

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
      <div className="my-2.5 flex items-center gap-2 rounded-xl border border-claude-200/80 bg-claude-50/80 px-3.5 py-2 text-xs text-claude-800">
        <CheckCircle2 className="h-3.5 w-3.5 text-claude-500" />
        <span className="font-medium">已确认步骤 · {item.resolved.selected_option}</span>
        {item.resolved.user_comment && (
          <span className="truncate text-claude-700/80">（{item.resolved.user_comment}）</span>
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
    <div className="my-3 overflow-hidden rounded-2xl border border-claude-200/90 bg-gradient-to-br from-white/95 via-stone-50/60 to-claude-50/60 shadow-sm backdrop-blur-md">
      <div className="flex items-center justify-between border-b border-claude-200/60 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-claude-500" />
          <span className="text-xs font-semibold text-stone-800">里程碑确认 · {item.step_title}</span>
        </div>
        <span className="rounded-full bg-claude-100/90 px-2.5 py-0.5 text-[11px] font-medium text-claude-700">
          由你拍板推进
        </span>
      </div>

      <div className="px-4 py-3">
        <div className="rounded-xl bg-white/90 px-3.5 py-2.5 ring-1 ring-stone-200/80">
          <MarkdownView
            content={item.summary}
            visualPickerDisabled={submitting || Boolean(item.resolved)}
            visualPickerCollapsed={Boolean(item.resolved)}
            onVisualPick={(text) => {
              if (submitting || item.resolved) return;
              setSubmitting(true);
              void onResolve(item.request_id, {
                confirmed: true,
                selected_option: "确认绘图风格与配色方案",
                user_comment: text,
              }).finally(() => setSubmitting(false));
            }}
          />
        </div>

        <div className="mt-3.5 flex flex-col gap-2">
          {item.options.map((opt, idx) => {
            const palettePreset = detectPalettePresetFromText(opt);
            return (
              <button
                key={opt}
                type="button"
                disabled={submitting}
                onClick={() => pickOption(opt, idx)}
                className={`group flex items-center justify-between gap-2 rounded-xl px-3.5 py-2.5 text-left text-xs font-medium transition disabled:opacity-50 ${
                  idx === 0
                    ? "brand-gradient-bg text-white shadow-sm hover:opacity-95"
                    : "border border-stone-200/90 bg-white/95 text-stone-700 hover:border-claude-400 hover:bg-claude-50/60"
                }`}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span
                    className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[11px] font-semibold ${
                      idx === 0 ? "bg-white/20 text-white" : "bg-claude-100 text-claude-700"
                    }`}
                  >
                    {idx + 1}
                  </span>
                  <span className="truncate">{opt}</span>
                </span>
                <span className="ml-2 flex shrink-0 items-center gap-1.5">
                  {palettePreset && (
                    <span
                      className={`inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 ${
                        idx === 0 ? "bg-white/20" : "border border-stone-200 bg-stone-50"
                      }`}
                      title={`配色预览：${palettePreset.label}`}
                    >
                      {palettePreset.colors.slice(0, 5).map((hex) => (
                        <span
                          key={hex}
                          className="inline-block h-2.5 w-2.5 rounded-full ring-1 ring-black/15"
                          style={{ backgroundColor: hex }}
                        />
                      ))}
                    </span>
                  )}
                  {idx === 0 && (
                    <span className="whitespace-nowrap rounded-full bg-white/20 px-2 py-0.5 text-[10px] font-semibold">
                      AI 推荐
                    </span>
                  )}
                </span>
              </button>
            );
          })}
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
              className="flex-1 rounded-xl border border-stone-200/90 bg-white px-3 py-2 text-xs text-stone-800 outline-none focus:border-claude-500"
            />
            <button
              type="button"
              disabled={submitting || !customText.trim()}
              onClick={submitCustom}
              className="shrink-0 whitespace-nowrap rounded-xl border border-claude-600 bg-claude-600 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-claude-700 disabled:opacity-40"
            >
              发送意见
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
