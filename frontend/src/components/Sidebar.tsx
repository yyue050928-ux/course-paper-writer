import { useEffect, useRef, useState } from "react";
import {
  BookMarked,
  Check,
  FileText,
  Gauge,
  GraduationCap,
  KeyRound,
  Pencil,
  Plus,
  RefreshCw,
  Terminal,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import type {
  AuthUser,
  AvailableModelsResponse,
  CLIQuotaInfo,
  ModelSettingsInfo,
  ScenarioType,
  SessionListItem,
  UploadedFileItem,
} from "../types";
import { SCENARIO_LABELS } from "../types";
import {
  formatQuotaPercent,
  getQuotaTone,
  sortQuotaBuckets,
  type CLITarget,
} from "./CLIQuotaOverview";

interface Props {
  user: AuthUser;
  desktopMode?: boolean;
  modelSettings?: ModelSettingsInfo | null;
  availableModels?: AvailableModelsResponse | null;
  cliQuotas?: Record<CLITarget, CLIQuotaInfo> | null;
  loadingCliQuotas?: boolean;
  onRefreshCliQuotas?: (forceRefresh?: boolean) => void;
  onOpenCliQuota?: () => void;
  sessions: SessionListItem[];
  activeSessionId: string;
  creatingSession?: boolean;
  files: UploadedFileItem[];
  uploading: boolean;
  onNewSession: (scenario?: ScenarioType) => void;
  onSelectSession: (id: string) => void;
  onRenameSession: (id: string, title: string) => Promise<void> | void;
  onDeleteSession: (id: string) => void;
  onUploadFiles: (files: FileList | File[]) => void;
  onOpenSettings?: () => void;
  onOpenProfile?: () => void;
  academicMajor?: string;
}

const DOT_COLORS: Record<string, string> = {
  term_paper: "bg-claude-500",
  lab_report: "bg-amber-600",
  course_design: "bg-emerald-600",
  polish_and_defense: "bg-stone-500",
};

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function Sidebar({
  user,
  desktopMode,
  modelSettings,
  availableModels,
  cliQuotas,
  loadingCliQuotas,
  onRefreshCliQuotas,
  onOpenCliQuota,
  sessions,
  activeSessionId,
  creatingSession = false,
  files,
  uploading,
  onNewSession,
  onSelectSession,
  onRenameSession,
  onDeleteSession,
  onUploadFiles,
  onOpenSettings,
  onOpenProfile,
  academicMajor,
}: Props) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const renameInputRef = useRef<HTMLInputElement | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [savingRename, setSavingRename] = useState(false);

  useEffect(() => {
    if (editingId && renameInputRef.current) {
      renameInputRef.current.focus();
      renameInputRef.current.select();
    }
  }, [editingId]);

  const startRename = (s: SessionListItem) => {
    setEditingId(s.session_id);
    setEditingTitle(s.title || s.course_name || "");
  };

  const cancelRename = () => {
    setEditingId(null);
    setEditingTitle("");
  };

  const commitRename = async (s: SessionListItem) => {
    const trimmed = editingTitle.trim();
    const current = (s.title || s.course_name || "").trim();
    if (!trimmed || trimmed === current) {
      cancelRename();
      return;
    }
    setSavingRename(true);
    try {
      await onRenameSession(s.session_id, trimmed);
      cancelRename();
    } finally {
      setSavingRename(false);
    }
  };

  return (
    <aside className="glass-panel flex h-full w-[272px] shrink-0 flex-col border-y-0 border-l-0">
      {/* Brand Header */}
      <div className="flex items-center gap-2.5 px-5 pt-5 pb-4">
        <div className="brand-gradient-bg flex h-9 w-9 items-center justify-center rounded-xl text-white shadow-sm shadow-claude-300/50">
          <GraduationCap className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <div className="truncate text-sm font-bold tracking-tight text-stone-900">
            Course Paper Writer
          </div>
          <div className="text-[11px] text-stone-400">本科课程写作协作空间</div>
        </div>
      </div>

      {/* Primary New Task Button */}
      <div className="px-4 pb-3">
        <button
          type="button"
          disabled={creatingSession}
          onClick={() => onNewSession()}
          className="brand-gradient-bg flex w-full items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold text-white shadow-sm shadow-claude-300/40 transition hover:opacity-95 disabled:opacity-50"
        >
          <Plus className="h-4 w-4" />
          新建课程写作任务
        </button>
      </div>

      {/* Session List */}
      <div className="flex-1 overflow-y-auto px-3 py-1">
        <div className="mb-1.5 px-2 text-[11px] font-medium tracking-wide text-stone-400">
          最近课程任务
        </div>
        <div className="space-y-1">
          {sessions.length === 0 ? (
            <div className="rounded-xl px-3 py-4 text-center text-xs text-stone-400">
              点击上方按钮开启第一篇任务
            </div>
          ) : (
            sessions.map((s) => {
              const active = s.session_id === activeSessionId;
              const isEditing = editingId === s.session_id;
              const title = s.title || s.course_name || `任务 ${s.session_id.slice(0, 6)}`;
              const scenLabel = s.scenario ? SCENARIO_LABELS[s.scenario] : "自动识别";
              return (
                <div
                  key={s.session_id}
                  onClick={() => {
                    if (!isEditing) onSelectSession(s.session_id);
                  }}
                  className={`group flex cursor-pointer items-center justify-between gap-1 rounded-xl px-3 py-2.5 transition ${
                    active
                      ? "bg-claude-50/95 text-stone-900 ring-1 ring-claude-200/90"
                      : "text-stone-600 hover:bg-white/70 hover:text-stone-900"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    {isEditing ? (
                      <div
                        className="flex items-center gap-1"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <input
                          ref={renameInputRef}
                          type="text"
                          value={editingTitle}
                          maxLength={120}
                          disabled={savingRename}
                          placeholder="输入任务名称"
                          onChange={(e) => setEditingTitle(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              void commitRename(s);
                            } else if (e.key === "Escape") {
                              e.preventDefault();
                              cancelRename();
                            }
                          }}
                          className="w-full min-w-0 rounded-lg border border-claude-300 bg-white px-2 py-1 text-xs font-medium text-stone-800 outline-none focus:ring-2 focus:ring-claude-200"
                        />
                        <button
                          type="button"
                          title="保存名称"
                          disabled={savingRename}
                          onClick={() => void commitRename(s)}
                          className="rounded-md p-1 text-emerald-700 transition hover:bg-teal-50 disabled:opacity-40"
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          title="取消"
                          disabled={savingRename}
                          onClick={cancelRename}
                          className="rounded-md p-1 text-stone-400 transition hover:bg-stone-100 hover:text-stone-600"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ) : (
                      <>
                        <div
                          className="flex items-center gap-2"
                          onDoubleClick={(e) => {
                            e.stopPropagation();
                            startRename(s);
                          }}
                        >
                          <span
                            className={`h-2 w-2 shrink-0 rounded-full ${
                              DOT_COLORS[s.scenario || ""] || "bg-stone-300"
                            }`}
                          />
                          <span className="truncate text-xs font-medium">{title}</span>
                        </div>
                        <div className="mt-0.5 pl-4 text-[10px] text-stone-400">{scenLabel}</div>
                      </>
                    )}
                  </div>
                  {!isEditing && (
                    <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition group-hover:opacity-100">
                      <button
                        type="button"
                        title="重命名任务"
                        onClick={(e) => {
                          e.stopPropagation();
                          startRename(s);
                        }}
                        className="rounded-lg p-1 text-stone-400 transition hover:bg-claude-50 hover:text-claude-600"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        title="删除会话"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDeleteSession(s.session_id);
                        }}
                        className="rounded-lg p-1 text-stone-400 transition hover:bg-rose-50 hover:text-rose-500"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* Course Materials Dropzone */}
      <div className="border-t border-stone-200/80 px-4 py-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-medium text-stone-500">当前课程资料（{files.length}）</span>
          <button
            type="button"
            disabled={uploading || !activeSessionId}
            onClick={() => activeSessionId && fileInputRef.current?.click()}
            className="inline-flex items-center gap-1 rounded-lg bg-claude-50 px-2 py-0.5 text-[11px] font-medium text-claude-600 transition hover:bg-claude-100 disabled:opacity-40"
          >
            <UploadCloud className="h-3 w-3" />
            {uploading ? "上传中…" : "上传"}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) {
                onUploadFiles(e.target.files);
                e.target.value = "";
              }
            }}
          />
        </div>

        {!activeSessionId ? (
          <div className="rounded-xl border border-dashed border-stone-200/90 bg-stone-50/50 px-3 py-2.5 text-center text-[11px] text-stone-400">
            新建课程写作任务后可挂载课件与教材
          </div>
        ) : files.length === 0 ? (
          <div
            onClick={() => !uploading && fileInputRef.current?.click()}
            className="cursor-pointer rounded-xl border border-dashed border-claude-200/90 bg-white/60 px-3 py-2.5 text-center text-[11px] text-stone-400 transition hover:border-claude-400 hover:text-claude-600"
          >
            拖入课件 PPT / 电子教材 / 要求模板 / 数据与源码
          </div>
        ) : (
          <div className="max-h-24 space-y-1 overflow-y-auto">
            {files.map((f) => (
              <div
                key={f.name}
                className="flex items-center justify-between rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] text-stone-700 ring-1 ring-stone-200/80/70"
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <FileText className="h-3 w-3 shrink-0 text-claude-400" />
                  <span className="truncate">{f.name}</span>
                </span>
                <span className="ml-2 shrink-0 text-[10px] text-stone-400">{formatSize(f.size)}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Student Profile & Model API Key Status */}
      <div className="border-t border-stone-200/80 bg-white/55 px-4 py-3">
        {onOpenSettings && (() => {
          const isCliMode =
            modelSettings?.llm_provider === "codex_cli" ||
            modelSettings?.llm_provider === "antigravity_cli" ||
            modelSettings?.llm_provider === "doubao_cli";
          const backendReady = Boolean(
            modelSettings?.has_effective_backend ?? modelSettings?.has_effective_api_key
          );
          const cliModelDisplay = (() => {
            const raw = (modelSettings?.cli_model || "").trim();
            if (!raw) return "";
            if (availableModels && availableModels.provider === modelSettings?.llm_provider) {
              const matched = availableModels.models.find((m) => m.id === raw);
              if (matched?.label) return matched.label;
            }
            return raw;
          })();
          const providerLabel =
            modelSettings?.llm_provider === "codex_cli"
              ? `Codex CLI${cliModelDisplay ? ` · ${cliModelDisplay}` : ""}`
              : modelSettings?.llm_provider === "antigravity_cli"
                ? `Antigravity CLI${cliModelDisplay ? ` · ${cliModelDisplay}` : ""}`
                : modelSettings?.llm_provider === "doubao_cli"
                  ? `豆包 CLI${cliModelDisplay ? ` · ${cliModelDisplay}` : ""}`
                  : backendReady
                    ? modelSettings?.llm_model || "已配置 API"
                    : desktopMode
                      ? "配置 API 或本地 CLI"
                      : "配置模型与 API Key";
          const activeCliKey: CLITarget | null =
            modelSettings?.llm_provider === "codex_cli" ||
            modelSettings?.llm_provider === "antigravity_cli" ||
            modelSettings?.llm_provider === "doubao_cli"
              ? modelSettings.llm_provider
              : null;
          const activeQuota = activeCliKey ? cliQuotas?.[activeCliKey] : null;
          const otherCliKey: CLITarget | null =
            activeCliKey
              ? (["codex_cli", "antigravity_cli", "doubao_cli"] as const).find(
                  (k) => k !== activeCliKey && Boolean(cliQuotas?.[k]?.available && cliQuotas[k].summary)
                ) || null
              : null;
          const otherQuota = otherCliKey ? cliQuotas?.[otherCliKey] : null;
          const previewItems: Array<{ id: string; label: string; remaining: number }> = [];
          if (activeQuota?.available) {
            for (const grp of activeQuota.groups) {
              const sorted = sortQuotaBuckets(grp.buckets);
              if (sorted.length === 0) continue;
              if (activeQuota.groups.length === 1) {
                for (const b of sorted.slice(0, 2)) {
                  previewItems.push({
                    id: b.id,
                    label: b.label,
                    remaining: b.remaining_percent,
                  });
                }
              } else {
                const primary = sorted[0];
                const shortGrp = grp.name.includes("Gemini")
                  ? "Gemini"
                  : grp.name.includes("Claude")
                    ? "Claude/GPT"
                    : grp.name;
                const winTag = primary.window === "weekly" ? "周" : primary.window;
                previewItems.push({
                  id: primary.id,
                  label: `${shortGrp} ${winTag}`,
                  remaining: primary.remaining_percent,
                });
              }
            }
          }

          return (
            <div className="mb-2.5 space-y-1.5">
              {onOpenProfile && (
                <button
                  type="button"
                  data-testid="open-academic-profile-btn"
                  onClick={onOpenProfile}
                  className="flex w-full items-center justify-between rounded-xl border border-stone-200/85 bg-white/85 px-3 py-2 text-left text-[11px] transition hover:border-claude-300 hover:bg-claude-50/50"
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <BookMarked className="h-3.5 w-3.5 shrink-0 text-claude-600" />
                    <span className="truncate font-medium text-stone-700">
                      我的写作档案
                      {academicMajor ? ` · ${academicMajor}` : ""}
                    </span>
                  </span>
                  <span className="ml-1 shrink-0 rounded-full bg-claude-50 px-1.5 py-0.5 text-[10px] font-medium text-claude-600">
                    习惯与避坑
                  </span>
                </button>
              )}

              <button
                type="button"
                onClick={onOpenSettings}
                className="flex w-full items-center justify-between rounded-xl border border-stone-200/85 bg-white/85 px-3 py-2 text-left text-[11px] transition hover:border-claude-300 hover:bg-claude-50/50"
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span
                    className={`h-2 w-2 shrink-0 rounded-full ${
                      backendReady ? "bg-emerald-500" : "bg-claude-400"
                    }`}
                  />
                  <span className="truncate font-medium text-stone-700">{providerLabel}</span>
                </span>
                {isCliMode ? (
                  <Terminal className="ml-2 h-3.5 w-3.5 shrink-0 text-claude-500" />
                ) : (
                  <KeyRound className="ml-2 h-3.5 w-3.5 shrink-0 text-claude-500" />
                )}
              </button>

              {desktopMode && modelSettings?.cli_backends_enabled && (
                <div className="rounded-xl border border-stone-200/80 bg-white/75 px-2.5 py-2 text-[10px]">
                  <div className="flex items-center justify-between gap-1.5">
                    <button
                      type="button"
                      onClick={() => (onOpenCliQuota ? onOpenCliQuota() : onOpenSettings())}
                      className="flex min-w-0 items-center gap-1.5 font-semibold text-stone-700 transition hover:text-claude-700"
                      title="点击查看全部 CLI 剩余额度并切换"
                    >
                      <Gauge className="h-3 w-3 shrink-0 text-claude-500" />
                      <span className="truncate">
                        {isCliMode ? "CLI 剩余额度" : "查看本地 CLI 额度"}
                      </span>
                    </button>
                    <div className="flex shrink-0 items-center gap-1">
                      {onRefreshCliQuotas && (
                        <button
                          type="button"
                          disabled={loadingCliQuotas}
                          onClick={(e) => {
                            e.stopPropagation();
                            onRefreshCliQuotas(true);
                          }}
                          className="rounded-md p-0.5 text-stone-400 transition hover:bg-claude-50 hover:text-claude-600 disabled:opacity-40"
                          title="刷新 CLI 实时额度"
                        >
                          <RefreshCw
                            className={`h-3 w-3 ${loadingCliQuotas ? "animate-spin" : ""}`}
                          />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => (onOpenCliQuota ? onOpenCliQuota() : onOpenSettings())}
                        className="rounded-md px-1 py-0.5 text-[10px] font-medium text-claude-600 transition hover:bg-claude-50"
                      >
                        详情
                      </button>
                    </div>
                  </div>

                  {isCliMode && (
                    <div
                      onClick={() => (onOpenCliQuota ? onOpenCliQuota() : onOpenSettings())}
                      className="mt-1.5 cursor-pointer space-y-1.5"
                    >
                      {loadingCliQuotas && !activeQuota ? (
                        <div className="h-5 animate-pulse rounded-md bg-stone-100" />
                      ) : previewItems.length > 0 ? (
                        <>
                          {previewItems.slice(0, 2).map((item) => {
                            const tone = getQuotaTone(item.remaining);
                            return (
                              <div key={item.id} className="space-y-0.5">
                                <div className="flex items-center justify-between text-[10px]">
                                  <span className="truncate text-stone-600">{item.label}</span>
                                  <span className={`font-mono font-semibold ${tone.text}`}>
                                    {formatQuotaPercent(item.remaining)}
                                  </span>
                                </div>
                                <div className="h-1 w-full overflow-hidden rounded-full bg-stone-200/80">
                                  <div
                                    className={`h-full rounded-full transition-all ${tone.bar}`}
                                    style={{
                                      width: `${Math.max(3, Math.min(100, item.remaining))}%`,
                                    }}
                                  />
                                </div>
                              </div>
                            );
                          })}
                          {otherQuota?.available && otherQuota.summary && (
                            <div className="truncate border-t border-stone-200/60 pt-1 text-[9.5px] text-stone-400">
                              另一 CLI（
                              {otherCliKey === "codex_cli"
                                ? "Codex"
                                : otherCliKey === "doubao_cli"
                                  ? "豆包"
                                  : "Antigravity"}
                              ）：
                              {otherQuota.summary}
                            </div>
                          )}
                        </>
                      ) : (
                        <div className="truncate text-[10px] text-stone-400">
                          {activeQuota?.note || "点击刷新查看当前 CLI 剩余额度"}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })()}

        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="brand-gradient-bg flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white">
              {desktopMode ? "本" : "学"}
            </div>
            <div className="min-w-0">
              <div className="truncate text-xs font-semibold text-stone-800">
                {desktopMode ? "桌面写作空间" : "学术写作空间"}
              </div>
              <div className="truncate text-[10px] text-stone-400">
                {desktopMode
                  ? "本地数据隐私保存"
                  : user.student_id || "免登录独立工作台"}
              </div>
            </div>
          </div>
          <span className="shrink-0 rounded-full bg-claude-50 px-2 py-0.5 text-[10px] font-medium text-claude-500 ring-1 ring-stone-200/80">
            {desktopMode ? "本地版" : "免登录"}
          </span>
        </div>

        {/* Verified GitHub Author Attribution */}
        <div className="mt-2.5 flex items-center justify-between border-t border-stone-200/70 pt-2 text-[10px] text-stone-400">
          <span>GitHub 认证作者</span>
          <a
            href="https://github.com/yyue050928-ux"
            target="_blank"
            rel="noopener noreferrer"
            title="访问作者 GitHub 主页 (https://github.com/yyue050928-ux)"
            className="inline-flex items-center gap-1 rounded-full bg-white/85 px-2 py-0.5 font-medium text-stone-600 ring-1 ring-stone-200/80/90 transition hover:bg-stone-100/80 hover:text-claude-700 hover:ring-claude-300"
          >
            <svg viewBox="0 0 16 16" fill="currentColor" className="h-3 w-3 shrink-0" aria-hidden="true">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
            </svg>
            <span>@yyue050928-ux</span>
          </a>
        </div>
      </div>
    </aside>
  );
}
