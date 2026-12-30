import { AlertTriangle, BookOpenCheck, Database, FileCheck2, X } from "lucide-react";
import type {
  ClaimWithLinks,
  DatasetProfileRecord,
  DeliveryRunRecord,
  EvidenceItem,
  VerifiedReference,
} from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  evidences: EvidenceItem[];
  claims: ClaimWithLinks[];
  datasets: DatasetProfileRecord[];
  references: VerifiedReference[];
  deliveries: DeliveryRunRecord[];
}

export function EvidenceDrawer({
  open,
  onClose,
  evidences,
  claims,
  datasets,
  references,
  deliveries,
}: Props) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-stone-900/30 backdrop-blur-[1px]">
      <div className="flex h-full w-full max-w-lg flex-col border-l border-stone-200 bg-[#FAF9F5] shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200/80 px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
            <BookOpenCheck className="h-4 w-4 text-claude-600" />
            <span>学术证据溯源与三维核验抽屉</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-stone-500 hover:bg-stone-200/60 hover:text-stone-900"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5 text-xs">
          {/* Dataset Scope & Truncation Transparency */}
          <section className="space-y-2">
            <div className="flex items-center gap-1.5 font-semibold text-stone-800">
              <Database className="h-3.5 w-3.5 text-claude-600" />
              <span>数据剖析口径与哈希记录 ({datasets.length})</span>
            </div>
            {datasets.length === 0 ? (
              <p className="text-stone-500">当前会话暂无表格数据剖析记录。</p>
            ) : (
              datasets.map((d, idx) => (
                <div key={`${d.file_name}-${idx}`} className="rounded-xl border border-stone-200 bg-white p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-stone-900">{d.file_name}</span>
                    {d.is_truncated ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                        <AlertTriangle className="h-3 w-3" />
                        已抽样前 {d.processed_rows.toLocaleString()} 行
                      </span>
                    ) : (
                      <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
                        全量 ({d.total_rows} 行)
                      </span>
                    )}
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-2 text-[11px] text-stone-500">
                    {d.actual_sheet_name && <span>Sheet: {d.actual_sheet_name}</span>}
                    <span>口径: {d.calculation_scope}</span>
                    {d.sha256 && <span className="font-mono">SHA256: {d.sha256.slice(0, 12)}</span>}
                  </div>
                </div>
              ))
            )}
          </section>

          {/* 3D Reference Verification */}
          <section className="space-y-2">
            <div className="font-semibold text-stone-800">三维文献核验清单 ({references.length})</div>
            {references.length === 0 ? (
              <p className="text-stone-500">暂无已登记参考文献。</p>
            ) : (
              references.map((r) => (
                <div key={r.ref_index} className="rounded-xl border border-stone-200 bg-white p-3">
                  <div className="font-medium text-stone-900">
                    [{r.ref_index}] {r.title || r.formatted_citation}
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5 text-[10px]">
                    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-700">
                      本体: {r.existence_status || "unchecked"}
                    </span>
                    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-700">
                      元数据: {r.metadata_status || "unchecked"}
                    </span>
                    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-stone-700">
                      全文: {r.fulltext_status || "none"}
                    </span>
                  </div>
                </div>
              ))
            )}
          </section>

          {/* Claims & Evidence Links */}
          <section className="space-y-2">
            <div className="font-semibold text-stone-800">核心论断与证据支持 ({claims.length})</div>
            {claims.length === 0 ? (
              <p className="text-stone-500">暂无登记的论断-证据映射。</p>
            ) : (
              claims.map((c) => (
                <div key={c.claim_id} className="rounded-xl border border-stone-200 bg-white p-3">
                  <p className="font-medium text-stone-900">{c.claim_text}</p>
                  <div className="mt-1.5 space-y-1">
                    {c.links.map((l) => (
                      <div key={l.link_id} className="flex items-center justify-between text-[11px] text-stone-600">
                        <span>{l.source_location || l.evidence_id}</span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                            l.support_status === "supported"
                              ? "bg-emerald-50 text-emerald-700"
                              : l.support_status === "contradicted"
                                ? "bg-rose-50 text-rose-700"
                                : "bg-amber-50 text-amber-700"
                          }`}
                        >
                          {l.support_status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))
            )}
          </section>

          {/* Raw Evidences & Delivery History */}
          {evidences.length > 0 && (
            <section className="space-y-2">
              <div className="font-semibold text-stone-800">证据对象库 ({evidences.length})</div>
              {evidences.slice(0, 8).map((ev) => (
                <div key={ev.evidence_id} className="rounded-lg border border-stone-200/80 bg-white px-3 py-2 text-[11px]">
                  <div className="flex justify-between">
                    <span className="font-medium text-stone-800">{ev.source_file || ev.source_type}</span>
                    <span className={ev.is_stale ? "text-rose-600" : "text-emerald-700"}>
                      {ev.is_stale ? "已标脏" : ev.verification_status}
                    </span>
                  </div>
                </div>
              ))}
            </section>
          )}

          {deliveries.length > 0 && (
            <section className="space-y-2">
              <div className="flex items-center gap-1.5 font-semibold text-stone-800">
                <FileCheck2 className="h-3.5 w-3.5 text-claude-600" />
                <span>交付快照与验收记录 ({deliveries.length})</span>
              </div>
              {deliveries.slice(0, 5).map((d) => (
                <div key={d.delivery_id} className="rounded-xl border border-stone-200 bg-white p-3 text-[11px]">
                  <div className="flex items-center justify-between font-medium text-stone-900">
                    <span>{d.delivery_level} · {d.snapshot_id}</span>
                    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px]">{d.status}</span>
                  </div>
                  {d.validation_result?.visual_note && (
                    <p className="mt-1 text-stone-500">{d.validation_result.visual_note}</p>
                  )}
                  {d.waivers?.length > 0 && (
                    <p className="mt-1 text-amber-700">含 {d.waivers.length} 项学生知情豁免披露</p>
                  )}
                </div>
              ))}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
