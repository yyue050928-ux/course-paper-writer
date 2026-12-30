import { useState } from "react";
import { Check, Lock, Unlock, X } from "lucide-react";
import type { CandidateRevision, LockedBlock } from "../types";

interface Props {
  candidates: CandidateRevision[];
  lockedBlocks: LockedBlock[];
  onAcceptAll: (revisionId: string) => Promise<void>;
  onAcceptPartial: (revisionId: string, indices: number[]) => Promise<void>;
  onReject: (revisionId: string) => Promise<void>;
  onUnlockBlock: (blockId: string) => Promise<void>;
}

const HIGHLIGHT_LABELS: Record<string, string> = {
  number: "数值变动",
  formula: "公式变动",
  citation: "引文变动",
};

export function DraftDiffViewer({
  candidates,
  lockedBlocks,
  onAcceptAll,
  onAcceptPartial,
  onReject,
  onUnlockBlock,
}: Props) {
  const [selectedMap, setSelectedMap] = useState<Record<string, number[]>>({});

  const toggleIdx = (revId: string, idx: number) => {
    setSelectedMap((prev) => {
      const cur = new Set(prev[revId] || []);
      if (cur.has(idx)) cur.delete(idx);
      else cur.add(idx);
      return { ...prev, [revId]: Array.from(cur) };
    });
  };

  const pending = candidates.filter((c) => c.status === "pending");

  return (
    <div className="space-y-3">
      {lockedBlocks.length > 0 && (
        <div className="rounded-xl border border-stone-200 bg-stone-50/70 p-2.5 text-xs">
          <div className="flex items-center gap-1.5 font-semibold text-stone-800">
            <Lock className="h-3.5 w-3.5 text-claude-600" />
            <span>已锁定保护段落 ({lockedBlocks.length})</span>
          </div>
          <div className="mt-1.5 space-y-1.5">
            {lockedBlocks.map((b) => (
              <div
                key={b.block_id}
                className="flex items-center justify-between gap-2 rounded-lg bg-white px-2.5 py-1.5 text-[11px] text-stone-700"
              >
                <span className="truncate">
                  [{b.section_id}] {b.text.slice(0, 48)}…
                </span>
                <button
                  type="button"
                  onClick={() => void onUnlockBlock(b.block_id)}
                  className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-stone-500 hover:bg-stone-100 hover:text-stone-900"
                >
                  <Unlock className="h-3 w-3" />
                  解锁
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {pending.length === 0 ? (
        <p className="rounded-xl border border-dashed border-stone-200 bg-stone-50/60 p-3 text-xs text-stone-500">
          当前没有待审定的候选修订稿。AI 修改建议会先落入此处展示逐段 Diff，经你接受后才会更新正式草稿。
        </p>
      ) : (
        pending.map((cand) => {
          const picked = selectedMap[cand.revision_id] || [];
          return (
            <div key={cand.revision_id} className="rounded-xl border border-stone-200 bg-white p-3 text-xs">
              <div className="flex items-center justify-between gap-2 border-b border-stone-100 pb-2">
                <div>
                  <div className="font-semibold text-stone-900">
                    候选修订 · 章节 {cand.section_id} (基于 v{cand.base_version})
                  </div>
                  {cand.change_note && <p className="text-[11px] text-stone-500">{cand.change_note}</p>}
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void onAcceptAll(cand.revision_id)}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-emerald-700"
                  >
                    <Check className="h-3 w-3" />
                    全部接受
                  </button>
                  {picked.length > 0 && (
                    <button
                      type="button"
                      onClick={() => void onAcceptPartial(cand.revision_id, picked)}
                      className="rounded-lg bg-claude-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-claude-700"
                    >
                      部分接受({picked.length})
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void onReject(cand.revision_id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-stone-200 px-2 py-1 text-[11px] text-stone-600 hover:bg-stone-100"
                  >
                    <X className="h-3 w-3" />
                    拒绝
                  </button>
                </div>
              </div>

              <div className="mt-2 space-y-2">
                {cand.diff_blocks
                  .filter((b) => b.op !== "equal")
                  .map((blk) => {
                    const checked = picked.includes(blk.index);
                    return (
                      <div key={blk.index} className="rounded-lg border border-stone-200/80 p-2 text-[11px]">
                        <div className="mb-1 flex items-center justify-between">
                          <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-stone-700">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleIdx(cand.revision_id, blk.index)}
                            />
                            <span>改动块 #{blk.index + 1} ({blk.op})</span>
                          </label>
                          <div className="flex gap-1">
                            {blk.highlights.map((h) => (
                              <span
                                key={h}
                                className="rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800"
                              >
                                {HIGHLIGHT_LABELS[h] || h}
                              </span>
                            ))}
                          </div>
                        </div>
                        {blk.old_text && (
                          <div className="rounded bg-rose-50/70 px-2 py-1 text-rose-900 line-through">
                            {blk.old_text}
                          </div>
                        )}
                        {blk.new_text && (
                          <div className="mt-1 rounded bg-emerald-50/70 px-2 py-1 text-emerald-900">
                            {blk.new_text}
                          </div>
                        )}
                      </div>
                    );
                  })}
              </div>
            </div>
          );
        })
      )}
    </div>
  );
}
