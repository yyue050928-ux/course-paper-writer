import { useState } from "react";
import { CheckCircle2, FileOutput, ShieldAlert, ShieldCheck, Slash } from "lucide-react";
import type { DeliveryLevel, GuardrailsResponse } from "../types";

interface Props {
  guardrails: GuardrailsResponse | null;
  deliveryLevel: DeliveryLevel;
  onChangeLevel: (level: DeliveryLevel) => void;
  onWaiveGate: (gateId: string, reason: string) => Promise<void>;
  onDeliver: (level: DeliveryLevel, format: "docx" | "tex") => Promise<void>;
  delivering?: boolean;
}

const STATE_BADGE: Record<string, { label: string; cls: string }> = {
  passed: { label: "通过", cls: "bg-emerald-50 text-emerald-700" },
  failed: { label: "拦截", cls: "bg-rose-50 text-rose-700" },
  waived: { label: "已豁免", cls: "bg-amber-50 text-amber-800" },
  not_applicable: { label: "不适用", cls: "bg-stone-100 text-stone-500" },
  pending: { label: "待检", cls: "bg-stone-100 text-stone-600" },
};

export function GuardrailCard({
  guardrails,
  deliveryLevel,
  onChangeLevel,
  onWaiveGate,
  onDeliver,
  delivering = false,
}: Props) {
  const [waivingGate, setWaivingGate] = useState<string | null>(null);
  const [waiveReason, setWaiveReason] = useState("");

  const gates = guardrails ? Object.values(guardrails.gates) : [];

  return (
    <div className="rounded-2xl border border-stone-200/90 bg-white p-3.5 text-xs shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-stone-900">
          {guardrails?.can_proceed ? (
            <ShieldCheck className="h-4 w-4 text-emerald-600" />
          ) : (
            <ShieldAlert className="h-4 w-4 text-claude-600" />
          )}
          <span>分级交付与九道硬门禁 (G1–G9)</span>
        </div>
      </div>

      {/* 3-level delivery selector */}
      <div className="mt-2.5 grid grid-cols-3 gap-1 rounded-xl bg-stone-100/80 p-1 text-[11px]">
        {(
          [
            ["draft_preview", "草稿预览"],
            ["for_review", "送审版本"],
            ["final_delivery", "正式交付"],
          ] as const
        ).map(([lv, label]) => (
          <button
            key={lv}
            type="button"
            onClick={() => onChangeLevel(lv)}
            className={`rounded-lg py-1 font-medium transition ${
              deliveryLevel === lv
                ? "bg-white text-stone-900 shadow-sm"
                : "text-stone-500 hover:text-stone-800"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {gates.length > 0 && (
        <div className="mt-3 space-y-1.5">
          {gates.map((g) => {
            const st = STATE_BADGE[g.status] || STATE_BADGE.pending;
            return (
              <div
                key={g.gate_id}
                className="rounded-lg border border-stone-100 bg-stone-50/60 px-2.5 py-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-medium text-stone-800">
                    {g.status === "passed" ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                    ) : g.status === "not_applicable" ? (
                      <Slash className="h-3 w-3 text-stone-400" />
                    ) : null}
                    {g.gate_id} · {g.title}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${st.cls}`}>
                      {st.label}
                    </span>
                    {g.status === "failed" && g.waivable && (
                      <button
                        type="button"
                        onClick={() => setWaivingGate(g.gate_id)}
                        className="rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 hover:bg-amber-100"
                      >
                        知情豁免
                      </button>
                    )}
                  </div>
                </div>
                <p className="mt-1 text-[11px] text-stone-500">{g.reason}</p>

                {waivingGate === g.gate_id && (
                  <div className="mt-2 flex gap-1.5">
                    <input
                      value={waiveReason}
                      onChange={(e) => setWaiveReason(e.target.value)}
                      placeholder="填写知情豁免说明（将如实披露于交付清单）"
                      className="flex-1 rounded-lg border border-stone-300 bg-white px-2 py-1 text-[11px]"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        if (!waiveReason.trim()) return;
                        await onWaiveGate(g.gate_id, waiveReason.trim());
                        setWaivingGate(null);
                        setWaiveReason("");
                      }}
                      className="rounded-lg bg-amber-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-amber-700"
                    >
                      确认豁免
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="mt-3 flex gap-2">
        <button
          type="button"
          disabled={delivering}
          onClick={() => void onDeliver(deliveryLevel, "docx")}
          className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-[#D97757] px-3 py-2 text-xs font-medium text-white hover:bg-[#c66647] disabled:opacity-50"
        >
          <FileOutput className="h-3.5 w-3.5" />
          {delivering ? "验收交付中…" : "导出 Word (.docx)"}
        </button>
        <button
          type="button"
          disabled={delivering}
          onClick={() => void onDeliver(deliveryLevel, "tex")}
          className="rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-50"
        >
          LaTeX
        </button>
      </div>
    </div>
  );
}
