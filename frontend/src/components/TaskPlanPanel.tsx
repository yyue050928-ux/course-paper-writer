import { RefreshCw, CheckCircle2, Clock, AlertTriangle, GitBranch } from "lucide-react";
import type { AgentRunRecord, StaleNodeItem, TaskNodeItem } from "../types";

interface Props {
  latestRun: AgentRunRecord | null;
  tasks: TaskNodeItem[];
  revisions: Array<{ revision_num: number; trigger_reason: string; created_at: string }>;
  staleNodes: StaleNodeItem[];
  onRefreshAffected: () => void;
  onReload: () => void;
}

const NODE_STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  completed: { label: "已完成", cls: "bg-emerald-50 text-emerald-700" },
  in_progress: { label: "进行中", cls: "bg-claude-50 text-claude-700" },
  pending: { label: "待执行", cls: "bg-stone-100 text-stone-600" },
  blocked: { label: "已阻塞", cls: "bg-amber-50 text-amber-700" },
  awaiting_confirm: { label: "待确认", cls: "bg-amber-50 text-amber-800" },
  stale: { label: "已过期", cls: "bg-rose-50 text-rose-700" },
  skipped: { label: "已跳过", cls: "bg-stone-100 text-stone-400" },
};

export function TaskPlanPanel({
  latestRun,
  tasks,
  revisions,
  staleNodes,
  onRefreshAffected,
  onReload,
}: Props) {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-stone-800">
          <GitBranch className="h-3.5 w-3.5 text-claude-600" />
          <span>任务计划与增量刷新</span>
        </div>
        <button
          type="button"
          onClick={onReload}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-stone-500 hover:bg-stone-100 hover:text-stone-800"
        >
          <RefreshCw className="h-3 w-3" />
          刷新
        </button>
      </div>

      {staleNodes.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-2.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium text-amber-900">
              检测到 {staleNodes.length} 项受上游数据变更影响的下游内容
            </span>
            <button
              type="button"
              onClick={onRefreshAffected}
              className="rounded-lg bg-claude-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-claude-700"
            >
              仅更新受影响内容
            </button>
          </div>
          <ul className="mt-1.5 space-y-1 text-[11px] text-amber-800">
            {staleNodes.slice(0, 5).map((n) => (
              <li key={n.node_id}>
                • [{n.kind}] {n.label} — {n.stale_reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {latestRun && (
        <div className="rounded-xl border border-stone-200/80 bg-white px-3 py-2 text-[11px] text-stone-600">
          <div className="flex items-center justify-between">
            <span className="font-medium text-stone-800">最近执行：{latestRun.goal || latestRun.run_id}</span>
            <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium text-stone-700">
              {latestRun.status}
            </span>
          </div>
          {latestRun.pause_reason && (
            <p className="mt-1 text-amber-700">{latestRun.pause_reason}</p>
          )}
        </div>
      )}

      {tasks.length === 0 ? (
        <p className="rounded-xl border border-dashed border-stone-200 bg-stone-50/60 p-3 text-xs text-stone-500">
          简单问答直通执行；发起完整课程论文、实证分析或答辩全包任务后将自动生成可追踪 DAG 任务图。
        </p>
      ) : (
        <div className="space-y-1.5">
          {tasks.map((t) => {
            const st = NODE_STATUS_STYLE[t.status] || NODE_STATUS_STYLE.pending;
            return (
              <div
                key={t.task_id}
                className="rounded-xl border border-stone-200/80 bg-white p-2.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-medium text-stone-800">
                    {t.status === "completed" ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                    ) : t.status === "stale" || t.status === "blocked" ? (
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                    ) : (
                      <Clock className="h-3.5 w-3.5 text-stone-400" />
                    )}
                    {t.title}
                  </span>
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${st.cls}`}>
                    {st.label}
                  </span>
                </div>
                {t.notes && <p className="mt-1 text-[11px] text-stone-500">{t.notes}</p>}
              </div>
            );
          })}
        </div>
      )}

      {revisions.length > 0 && (
        <details className="rounded-xl border border-stone-200/80 bg-stone-50/60 p-2.5 text-[11px] text-stone-600">
          <summary className="cursor-pointer font-medium text-stone-700">
            动态重规划记录 ({revisions.length})
          </summary>
          <ul className="mt-2 space-y-1">
            {revisions.slice(0, 6).map((r) => (
              <li key={`${r.revision_num}-${r.created_at}`}>
                v{r.revision_num} · {r.trigger_reason || "初始化计划"}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
