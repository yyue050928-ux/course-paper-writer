import { useRef } from "react";
import {
  FileText,
  GraduationCap,
  KeyRound,
  LogOut,
  Plus,
  Trash2,
  UploadCloud,
} from "lucide-react";
import type {
  AuthUser,
  ModelSettingsInfo,
  ScenarioType,
  SessionListItem,
  UploadedFileItem,
} from "../types";
import { SCENARIO_LABELS } from "../types";

interface Props {
  user: AuthUser;
  desktopMode?: boolean;
  modelSettings?: ModelSettingsInfo | null;
  sessions: SessionListItem[];
  activeSessionId: string;
  files: UploadedFileItem[];
  uploading: boolean;
  onNewSession: (scenario?: ScenarioType) => void;
  onSelectSession: (id: string) => void;
  onDeleteSession: (id: string) => void;
  onUploadFiles: (files: FileList | File[]) => void;
  onOpenSettings?: () => void;
  onLogout: () => void;
}

const DOT_COLORS: Record<string, string> = {
  term_paper: "bg-blue-400",
  lab_report: "bg-violet-400",
  course_design: "bg-pink-400",
  polish_and_defense: "bg-indigo-400",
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
  sessions,
  activeSessionId,
  files,
  uploading,
  onNewSession,
  onSelectSession,
  onDeleteSession,
  onUploadFiles,
  onOpenSettings,
  onLogout,
}: Props) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  return (
    <aside className="glass-panel flex h-full w-[272px] shrink-0 flex-col border-y-0 border-l-0">
      {/* Brand Header */}
      <div className="flex items-center gap-2.5 px-5 pt-5 pb-4">
        <div className="brand-gradient-bg flex h-9 w-9 items-center justify-center rounded-xl text-white shadow-sm shadow-violet-300/50">
          <GraduationCap className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <div className="truncate text-sm font-bold tracking-tight text-slate-900">
            Course Paper Writer
          </div>
          <div className="text-[11px] text-slate-400">本科课程写作协作空间</div>
        </div>
      </div>

      {/* Primary New Task Button */}
      <div className="px-4 pb-3">
        <button
          type="button"
          onClick={() => onNewSession()}
          className="brand-gradient-bg flex w-full items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold text-white shadow-sm shadow-violet-300/40 transition hover:opacity-95"
        >
          <Plus className="h-4 w-4" />
          新建课程写作任务
        </button>
      </div>

      {/* Session List */}
      <div className="flex-1 overflow-y-auto px-3 py-1">
        <div className="mb-1.5 px-2 text-[11px] font-medium tracking-wide text-slate-400">
          最近课程任务
        </div>
        <div className="space-y-1">
          {sessions.length === 0 ? (
            <div className="rounded-xl px-3 py-4 text-center text-xs text-slate-400">
              点击上方按钮开启第一篇任务
            </div>
          ) : (
            sessions.map((s) => {
              const active = s.session_id === activeSessionId;
              const title = s.title || s.course_name || `任务 ${s.session_id.slice(0, 6)}`;
              const scenLabel = s.scenario ? SCENARIO_LABELS[s.scenario] : "自动识别";
              return (
                <div
                  key={s.session_id}
                  onClick={() => onSelectSession(s.session_id)}
                  className={`group flex cursor-pointer items-center justify-between rounded-xl px-3 py-2.5 transition ${
                    active
                      ? "bg-gradient-to-r from-blue-50/90 via-violet-50/90 to-pink-50/70 text-slate-900 ring-1 ring-violet-200/80"
                      : "text-slate-600 hover:bg-white/70 hover:text-slate-900"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 shrink-0 rounded-full ${
                          DOT_COLORS[s.scenario || ""] || "bg-slate-300"
                        }`}
                      />
                      <span className="truncate text-xs font-medium">{title}</span>
                    </div>
                    <div className="mt-0.5 pl-4 text-[10px] text-slate-400">{scenLabel}</div>
                  </div>
                  <button
                    type="button"
                    title="删除会话"
                    onClick={(e) => {
                      e.stopPropagation();
                      onDeleteSession(s.session_id);
                    }}
                    className="rounded-lg p-1 text-slate-400 opacity-0 transition hover:bg-rose-50 hover:text-rose-500 group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* Course Materials Dropzone */}
      <div className="border-t border-violet-100/80 px-4 py-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-medium text-slate-500">当前课程资料（{files.length}）</span>
          <button
            type="button"
            disabled={!activeSessionId || uploading}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1 rounded-lg bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-600 transition hover:bg-violet-100 disabled:opacity-40"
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

        {files.length === 0 ? (
          <div
            onClick={() => activeSessionId && fileInputRef.current?.click()}
            className="cursor-pointer rounded-xl border border-dashed border-violet-200/90 bg-white/60 px-3 py-2.5 text-center text-[11px] text-slate-400 transition hover:border-violet-400 hover:text-violet-600"
          >
            拖入课件 PPT / 指导书 / 数据表 / 源码
          </div>
        ) : (
          <div className="max-h-24 space-y-1 overflow-y-auto">
            {files.map((f) => (
              <div
                key={f.name}
                className="flex items-center justify-between rounded-lg bg-white/80 px-2.5 py-1.5 text-[11px] text-slate-700 ring-1 ring-violet-100/70"
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <FileText className="h-3 w-3 shrink-0 text-violet-400" />
                  <span className="truncate">{f.name}</span>
                </span>
                <span className="ml-2 shrink-0 text-[10px] text-slate-400">{formatSize(f.size)}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Student Profile & Model API Key Status */}
      <div className="border-t border-violet-100/80 bg-white/55 px-4 py-3">
        {onOpenSettings && (
          <button
            type="button"
            onClick={onOpenSettings}
            className="mb-2.5 flex w-full items-center justify-between rounded-xl border border-violet-100/90 bg-white/85 px-3 py-2 text-left text-[11px] transition hover:border-violet-300 hover:bg-violet-50/50"
          >
            <span className="flex min-w-0 items-center gap-2">
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${
                  modelSettings?.has_effective_api_key ? "bg-teal-400" : "bg-pink-400"
                }`}
              />
              <span className="truncate font-medium text-slate-700">
                {modelSettings?.has_effective_api_key
                  ? modelSettings.llm_model
                  : "配置模型与 API Key"}
              </span>
            </span>
            <KeyRound className="ml-2 h-3.5 w-3.5 shrink-0 text-violet-500" />
          </button>
        )}

        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="brand-gradient-bg flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white">
              {desktopMode ? "本" : user.username.slice(0, 1).toUpperCase()}
            </div>
            <div className="min-w-0">
              <div className="truncate text-xs font-semibold text-slate-800">
                {desktopMode ? "桌面写作空间" : user.username}
              </div>
              <div className="truncate text-[10px] text-slate-400">
                {desktopMode
                  ? "本地数据隐私保存"
                  : user.student_id || "本科生账号"}
              </div>
            </div>
          </div>
          {desktopMode ? (
            <span className="shrink-0 rounded-full bg-violet-50 px-2 py-0.5 text-[10px] font-medium text-violet-500 ring-1 ring-violet-100">
              本地版
            </span>
          ) : (
            <button
              type="button"
              title="退出登录"
              onClick={onLogout}
              className="rounded-lg p-1.5 text-slate-400 transition hover:bg-pink-50 hover:text-pink-600"
            >
              <LogOut className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Verified GitHub Author Attribution */}
        <div className="mt-2.5 flex items-center justify-between border-t border-violet-100/70 pt-2 text-[10px] text-slate-400">
          <span>GitHub 认证作者</span>
          <a
            href="https://github.com/yyue050928-ux"
            target="_blank"
            rel="noopener noreferrer"
            title="访问作者 GitHub 主页 (https://github.com/yyue050928-ux)"
            className="inline-flex items-center gap-1 rounded-full bg-white/85 px-2 py-0.5 font-medium text-slate-600 ring-1 ring-violet-100/90 transition hover:bg-violet-50/80 hover:text-violet-700 hover:ring-violet-300"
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
