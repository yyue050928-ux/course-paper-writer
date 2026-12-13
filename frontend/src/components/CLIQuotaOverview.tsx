import { Gauge, Lightbulb, RefreshCw } from "lucide-react";
import type { CLIQuotaBucket, CLIQuotaInfo } from "../types";

export type CLITarget = "codex_cli" | "antigravity_cli" | "doubao_cli";

export function formatQuotaPercent(value: number): string {
  const clamped = Math.max(0, Math.min(100, value));
  if (Math.abs(clamped - Math.round(clamped)) < 0.05) {
    return `${Math.round(clamped)}%`;
  }
  return `${clamped.toFixed(1)}%`;
}

export function getQuotaTone(remainingPercent: number): {
  bar: string;
  text: string;
  badge: string;
  dot: string;
} {
  if (remainingPercent >= 50) {
    return {
      bar: "bg-emerald-500",
      text: "text-emerald-700",
      badge: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200/80",
      dot: "bg-emerald-500",
    };
  }
  if (remainingPercent >= 20) {
    return {
      bar: "bg-amber-500",
      text: "text-amber-700",
      badge: "bg-amber-50 text-amber-800 ring-1 ring-amber-200/80",
      dot: "bg-amber-500",
    };
  }
  return {
    bar: "bg-rose-500",
    text: "text-rose-700",
    badge: "bg-rose-50 text-rose-700 ring-1 ring-rose-200/80",
    dot: "bg-rose-500",
  };
}

export function sortQuotaBuckets(buckets: CLIQuotaBucket[]): CLIQuotaBucket[] {
  const rank = (win: string) => {
    const w = win.toLowerCase();
    if (w === "5h" || w.endsWith("m")) return 0;
    if (w.endsWith("h") || w === "primary") return 1;
    if (w === "weekly" || w === "7d") return 2;
    if (w === "30d" || w === "secondary") return 3;
    return 4;
  };
  return [...buckets].sort((a, b) => rank(a.window) - rank(b.window));
}

function formatLocalTime(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

interface AllocationAdvice {
  tone: "good" | "warn";
  text: string;
}

function buildAllocationAdvice(
  quotas: Record<CLITarget, CLIQuotaInfo> | null
): AllocationAdvice | null {
  if (!quotas) return null;

  interface Candidate {
    label: string;
    minRemaining: number;
    shortRemaining: number;
  }
  const candidates: Candidate[] = [];
  for (const key of ["codex_cli", "antigravity_cli", "doubao_cli"] as const) {
    const q = quotas[key];
    if (!q?.available) continue;
    for (const grp of q.groups) {
      if (grp.buckets.length === 0) continue;
      const sorted = sortQuotaBuckets(grp.buckets);
      const minRem = Math.min(...sorted.map((b) => b.remaining_percent));
      const shortRem = sorted[0].remaining_percent;
      const label =
        key === "codex_cli"
          ? grp.name === "Codex 订阅额度"
            ? "OpenAI Codex CLI"
            : grp.name
          : key === "doubao_cli"
            ? `豆包 CLI · ${grp.name}`
            : `Antigravity · ${grp.name}`;
      candidates.push({ label, minRemaining: minRem, shortRemaining: shortRem });
    }
  }
  if (candidates.length === 0) return null;

  const tight = candidates.filter((c) => c.minRemaining < 25).sort((a, b) => a.minRemaining - b.minRemaining);
  const abundant = candidates
    .filter((c) => c.minRemaining >= 45 || c.shortRemaining >= 55)
    .sort((a, b) => b.shortRemaining - a.shortRemaining);

  if (tight.length > 0 && abundant.length > 0) {
    const tightTop = tight[0];
    const best = abundant[0];
    return {
      tone: "warn",
      text: `「${tightTop.label}」余量偏紧（最低 ${formatQuotaPercent(tightTop.minRemaining)}），建议初稿与大纲优先使用余量更充裕的「${best.label}」（${formatQuotaPercent(best.shortRemaining)}），把紧张额度留给终稿润色或关键审稿。`,
    };
  }
  if (tight.length > 0) {
    const tightTop = tight[0];
    return {
      tone: "warn",
      text: `「${tightTop.label}」当前余量偏紧（最低 ${formatQuotaPercent(tightTop.minRemaining)}），建议精简单轮上下文或暂切 API Key 模式等待窗口刷新。`,
    };
  }
  return {
    tone: "good",
    text: "已接入的官方 CLI 额度整体充裕，可按写作阶段（如大纲规划、数据分析、润色终审）自由搭配使用。",
  };
}

interface Props {
  quotas: Record<CLITarget, CLIQuotaInfo> | null;
  loading: boolean;
  selectedProvider?: CLITarget;
  onSelectProvider?: (provider: CLITarget) => void;
  onRefresh: () => void;
}

export function CLIQuotaOverview({
  quotas,
  loading,
  selectedProvider,
  onSelectProvider,
  onRefresh,
}: Props) {
  const latestFetchedAt =
    quotas?.antigravity_cli?.fetched_at ||
    quotas?.codex_cli?.fetched_at ||
    quotas?.doubao_cli?.fetched_at ||
    "";
  const updatedText = formatLocalTime(latestFetchedAt);
  const advice = buildAllocationAdvice(quotas);

  return (
    <div className="rounded-2xl border border-stone-200/85 bg-white/75 p-3.5">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Gauge className="h-3.5 w-3.5 text-claude-500" />
          <span className="text-xs font-semibold text-stone-800">各 CLI 剩余额度总览</span>
          {updatedText && (
            <span className="text-[10px] text-stone-400">· {updatedText} 更新</span>
          )}
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={onRefresh}
          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-claude-600 transition hover:bg-claude-50 disabled:opacity-50"
          title="重新查询官方 CLI 实时额度"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          {loading ? "查询中…" : "刷新额度"}
        </button>
      </div>

      {!quotas && loading ? (
        <div className="space-y-2 py-2">
          <div className="h-14 animate-pulse rounded-xl bg-stone-100/90" />
          <div className="h-20 animate-pulse rounded-xl bg-stone-100/90" />
        </div>
      ) : !quotas ? (
        <div className="rounded-xl bg-stone-50/90 px-3 py-2.5 text-[11px] text-stone-500">
          点击右上角「刷新额度」即可查看本机已登录的 Codex、Antigravity 与豆包官方 CLI 状态与剩余用量。
        </div>
      ) : (
        <div className="space-y-2.5">
          {(["codex_cli", "antigravity_cli", "doubao_cli"] as const).map((key) => {
            const q = quotas[key];
            if (!q) return null;
            const isSelected = selectedProvider === key;
            return (
              <div
                key={key}
                className={`rounded-xl border p-2.5 transition ${
                  isSelected
                    ? "border-claude-300/90 bg-claude-50/35"
                    : "border-stone-200/80 bg-white/85"
                }`}
              >
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span className="truncate text-[11px] font-bold text-stone-800">
                      {q.display_name}
                    </span>
                    {q.plan_label && (
                      <span className="shrink-0 rounded-full bg-stone-100 px-1.5 py-0.5 text-[10px] font-medium text-stone-600">
                        {q.plan_label}
                      </span>
                    )}
                    {isSelected && (
                      <span className="shrink-0 rounded-full bg-claude-100/90 px-1.5 py-0.5 text-[10px] font-medium text-claude-700">
                        当前选择
                      </span>
                    )}
                  </div>
                  {onSelectProvider && !isSelected && q.available && (
                    <button
                      type="button"
                      onClick={() => onSelectProvider(key)}
                      className="shrink-0 rounded-lg px-2 py-0.5 text-[10px] font-medium text-claude-600 transition hover:bg-claude-50"
                    >
                      切换使用
                    </button>
                  )}
                </div>

                {q.available && q.groups.length > 0 ? (
                  <div className="space-y-2.5">
                    {q.groups.map((grp) => {
                      const orderedBuckets = sortQuotaBuckets(grp.buckets);
                      return (
                        <div key={grp.name} className="space-y-1.5">
                          {(q.groups.length > 1 || grp.description) && (
                            <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
                              <span className="text-[11px] font-semibold text-stone-700">
                                {grp.name}
                              </span>
                              {grp.description && (
                                <span
                                  className="max-w-full truncate text-[10px] text-stone-400"
                                  title={grp.description}
                                >
                                  {grp.description}
                                </span>
                              )}
                            </div>
                          )}
                          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                            {orderedBuckets.map((b) => {
                              const tone = getQuotaTone(b.remaining_percent);
                              return (
                                <div
                                  key={b.id}
                                  className="rounded-lg border border-stone-200/70 bg-stone-50/75 px-2.5 py-1.5"
                                >
                                  <div className="flex items-center justify-between gap-2 text-[11px]">
                                    <span className="font-medium text-stone-700">{b.label}</span>
                                    <span className={`font-mono font-bold ${tone.text}`}>
                                      剩 {formatQuotaPercent(b.remaining_percent)}
                                    </span>
                                  </div>
                                  <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-stone-200/80">
                                    <div
                                      className={`h-full rounded-full transition-all duration-300 ${tone.bar}`}
                                      style={{
                                        width: `${Math.max(2, Math.min(100, b.remaining_percent))}%`,
                                      }}
                                    />
                                  </div>
                                  {b.reset_hint && (
                                    <div className="mt-1 text-[10px] text-stone-400">
                                      {b.reset_hint}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })}
                    {q.credits_label && (
                      <div className="text-[10px] font-medium text-stone-500">
                        {q.credits_label}
                      </div>
                    )}
                    {q.note && (
                      <div className="rounded-lg bg-amber-50/80 px-2.5 py-1.5 text-[10px] text-amber-800">
                        {q.note}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="text-[11px] leading-relaxed text-stone-500">
                    {q.note || "暂未获取到额度信息。"}
                  </div>
                )}
              </div>
            );
          })}

          {advice && (
            <div
              className={`flex items-start gap-2 rounded-xl px-3 py-2 text-[11px] leading-relaxed ${
                advice.tone === "warn"
                  ? "border border-amber-200/80 bg-amber-50/70 text-amber-950"
                  : "border border-emerald-200/70 bg-emerald-50/60 text-emerald-900"
              }`}
            >
              <Lightbulb
                className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                  advice.tone === "warn" ? "text-amber-600" : "text-emerald-600"
                }`}
              />
              <span>
                <strong>用量分配建议：</strong>
                {advice.text}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
