import { AlertTriangle, Play, ShieldQuestion } from "lucide-react";
import type { AgentRunRecord } from "../types";

interface Props {
  run: AgentRunRecord | null;
  pendingApprovalCount: number;
  onResume: (runId: string) => void;
}

export function CheckpointResumeBar({ run, pendingApprovalCount, onResume }: Props) {
  if (!run) return null;
  const resumable =
    run.status === "paused" ||
    run.status === "outcome_uncertain" ||
    run.status === "awaiting_approval" ||
    pendingApprovalCount > 0;
  if (!resumable) return null;

  return (
    <div className="mx-auto mb-2 flex max-w-3xl items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50/90 px-3.5 py-2 text-xs text-amber-900 shadow-sm">
      <div className="flex items-center gap-2">
        {run.status === "outcome_uncertain" ? (
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" />
        ) : (
          <ShieldQuestion className="h-4 w-4 shrink-0 text-amber-700" />
        )}
        <div>
          <span className="font-semibold">
            {run.status === "outcome_uncertain"
              ? "检测到上次中断存在未确认写/导出操作"
              : run.status === "awaiting_approval" || pendingApprovalCount > 0
                ? `有 ${Math.max(1, pendingApprovalCount)} 项持久化审批待恢复`
                : "上次任务已优雅暂停（已完成成果已保存）"}
          </span>
          {run.pause_reason && <p className="text-[11px] text-amber-800">{run.pause_reason}</p>}
        </div>
      </div>
      <button
        type="button"
        onClick={() => onResume(run.run_id)}
        className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-[#D97757] px-3 py-1.5 text-[11px] font-medium text-white hover:bg-[#c66647]"
      >
        <Play className="h-3 w-3" />
        继续执行
      </button>
    </div>
  );
}
