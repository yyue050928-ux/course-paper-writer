import { useState } from "react";
import { AlertTriangle, X } from "lucide-react";
import type { ConflictPayload } from "../types";

interface Props {
  conflict: ConflictPayload | null;
  onClose: () => void;
  onResolve: (mergedContent: string, latestRevision: number, latestSectionVersion: number) => Promise<void>;
}

export function ConflictMergeModal({ conflict, onClose, onResolve }: Props) {
  const [merged, setMerged] = useState(conflict?.incoming_content || "");
  const [submitting, setSubmitting] = useState(false);

  if (!conflict) return null;

  const latestRev = conflict.current_state_revision || 1;
  const latestSecVer = conflict.current_section_version || 1;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-900/40 p-4 backdrop-blur-[1px]">
      <div className="w-full max-w-4xl rounded-2xl border border-stone-200 bg-[#FAF9F5] p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 pb-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <span>检测到并发编辑冲突（409 Conflict · 章节 {conflict.section_id}）</span>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1 text-stone-500 hover:bg-stone-200/70">
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mt-2 text-xs text-stone-600">
          你在编辑期间，数据库中的最新版本已更新至 v{latestSecVer}（会话版本 r{latestRev}）。请选择保留版本或在下方合并后再保存，避免覆盖丢失手写修改。
        </p>

        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
          <div className="rounded-xl border border-stone-200 bg-white p-2.5 text-xs">
            <div className="mb-1 font-semibold text-stone-500">编辑起点 (v{conflict.base_section_version ?? 0})</div>
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap text-[11px] text-stone-600">
              {conflict.base_content || "（空）"}
            </pre>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-2.5 text-xs">
            <div className="mb-1 font-semibold text-emerald-800">数据库当前最新 (v{latestSecVer})</div>
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap text-[11px] text-stone-800">
              {conflict.current_content || "（空）"}
            </pre>
          </div>
          <div className="rounded-xl border border-claude-200 bg-claude-50/40 p-2.5 text-xs">
            <div className="mb-1 font-semibold text-claude-800">你的本次提交</div>
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap text-[11px] text-stone-800">
              {conflict.incoming_content}
            </pre>
          </div>
        </div>

        <div className="mt-3">
          <div className="mb-1 flex items-center justify-between text-xs font-medium text-stone-800">
            <span>最终合并结果（可编辑）</span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setMerged(conflict.current_content)}
                className="rounded-md border border-stone-200 bg-white px-2 py-0.5 text-[11px] hover:bg-stone-100"
              >
                采用数据库最新
              </button>
              <button
                type="button"
                onClick={() => setMerged(conflict.incoming_content)}
                className="rounded-md border border-stone-200 bg-white px-2 py-0.5 text-[11px] hover:bg-stone-100"
              >
                保留我的提交
              </button>
            </div>
          </div>
          <textarea
            value={merged}
            onChange={(e) => setMerged(e.target.value)}
            rows={6}
            className="w-full rounded-xl border border-stone-300 bg-white p-2.5 font-mono text-xs text-stone-900"
          />
        </div>

        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-stone-200 px-3.5 py-2 text-xs font-medium text-stone-600 hover:bg-stone-100"
          >
            取消
          </button>
          <button
            type="button"
            disabled={submitting || !merged.trim()}
            onClick={async () => {
              setSubmitting(true);
              try {
                await onResolve(merged, latestRev, latestSecVer);
              } finally {
                setSubmitting(false);
              }
            }}
            className="rounded-xl bg-[#D97757] px-4 py-2 text-xs font-medium text-white hover:bg-[#c66647] disabled:opacity-50"
          >
            {submitting ? "合并保存中…" : "确认合并并保存"}
          </button>
        </div>
      </div>
    </div>
  );
}
