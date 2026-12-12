import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  BookOpenText,
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  FlaskConical,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  SlidersHorizontal,
  Sparkles,
  Square,
  UploadCloud,
  X,
} from "lucide-react";
import { api, getStoredToken, setStoredToken, streamChat } from "./api";
import { ApprovalCard } from "./components/ApprovalCard";
import { AuthModal } from "./components/AuthModal";
import { ConfirmStepCard } from "./components/ConfirmStepCard";
import { InspectorPanel } from "./components/InspectorPanel";
import { MarkdownView } from "./components/MarkdownView";
import { SettingsModal } from "./components/SettingsModal";
import { Sidebar } from "./components/Sidebar";
import type {
  ApprovalMode,
  ArtifactItem,
  AuthUser,
  ChatTurnItem,
  HealthInfo,
  ModelSettingsInfo,
  QuotaStatus,
  ScenarioType,
  SessionListItem,
  SessionState,
  ToolTraceItem,
  UploadedFileItem,
} from "./types";
import { SCENARIO_LABELS, STAGE_LABELS, TOOL_LABELS } from "./types";

const STARTER_CARDS: Array<{
  scenario: ScenarioType;
  title: string;
  desc: string;
  prompt: string;
  icon: typeof BookOpenText;
  accent: string;
}> = [
  {
    scenario: "term_paper",
    title: "课程结课论文",
    desc: "紧扣课件理论、检索真文献核验 DOI、先定大纲再分章撰写",
    prompt: "我需要撰写一篇 4000 字左右的《操作系统》课程结课论文，请先帮我确认选题方向与论文大纲。",
    icon: BookOpenText,
    accent: "from-blue-500/15 to-indigo-500/10 text-blue-600 ring-blue-200/70",
  },
  {
    scenario: "lab_report",
    title: "实验报告与误差分析",
    desc: "基于真实测量数据跑 Python 不确定度计算、绘图与误差机理剖析",
    prompt:
      "这是我《大学物理》单摆测重力加速度的 4 组实测数据（摆长 L=0.800 m，50 次全振动时间：89.72 s, 89.84 s, 89.68 s, 89.80 s），请用 Python 精确计算周期、A 类不确定度和 g，并写出误差分析。",
    icon: FlaskConical,
    accent: "from-violet-500/15 to-purple-500/10 text-violet-600 ring-violet-200/70",
  },
  {
    scenario: "course_design",
    title: "课程设计报告",
    desc: "锚定你的源码/建表 SQL，产出方案对比、Mermaid 架构图与测试闭环",
    prompt: "我正在做《数据库系统原理》课程设计，题目是高校实验室设备预约管理系统（MySQL + Spring Boot + Vue），请先帮我规划 6000 字报告大纲和总体架构图。",
    icon: Cpu,
    accent: "from-pink-500/15 to-rose-500/10 text-pink-600 ring-pink-200/70",
  },
];

function ToolTraceChip({ trace }: { trace: ToolTraceItem }) {
  const [open, setOpen] = useState(false);
  const label = TOOL_LABELS[trace.tool] || trace.tool;

  return (
    <div className="my-1.5 rounded-xl border border-violet-100/90 bg-white/80 text-xs shadow-2xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-3 py-1.5 text-left"
      >
        <span className="flex items-center gap-2">
          {trace.status === "running" ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-500" />
          ) : trace.status === "ok" ? (
            <Check className="h-3.5 w-3.5 text-teal-500" />
          ) : (
            <X className="h-3.5 w-3.5 text-pink-500" />
          )}
          <span className="font-medium text-slate-700">{label}</span>
          <span className="font-mono text-[10px] text-slate-400">{trace.tool}</span>
        </span>
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
        )}
      </button>
      {open && (
        <div className="border-t border-violet-100/80 px-3 py-2 font-mono text-[11px] text-slate-600">
          <div className="mb-1 text-[10px] font-sans text-slate-400">输入参数</div>
          <pre className="max-h-32 overflow-auto rounded-lg bg-slate-50 p-2">
            {JSON.stringify(trace.args, null, 2)}
          </pre>
          {trace.result && (
            <>
              <div className="mt-2 mb-1 text-[10px] font-sans text-slate-400">执行结果</div>
              <pre className="max-h-36 overflow-auto rounded-lg bg-slate-50 p-2">
                {JSON.stringify(trace.result, null, 2)}
              </pre>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [quota, setQuota] = useState<QuotaStatus | null>(null);
  const [authReady, setAuthReady] = useState(false);

  const [sessions, setSessions] = useState<SessionListItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState("");
  const [sessionState, setSessionState] = useState<SessionState | null>(null);
  const [messages, setMessages] = useState<ChatTurnItem[]>([]);
  const [files, setFiles] = useState<UploadedFileItem[]>([]);
  const [artifacts, setArtifacts] = useState<ArtifactItem[]>([]);
  const [approvalMode, setApprovalMode] = useState<ApprovalMode>("confirm");
  const [demoMode, setDemoMode] = useState(false);
  const [modelSettings, setModelSettings] = useState<ModelSettingsInfo | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showInspector, setShowInspector] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1180 : true
  );

  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [toast, setToast] = useState("");

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const composerFileRef = useRef<HTMLInputElement | null>(null);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? "" : cur)), 3200);
  };

  const loadSessionDetail = useCallback(async (sid: string) => {
    const detail = await api.getSession(sid);
    setActiveSessionId(sid);
    setSessionState(detail.state);
    setMessages(detail.messages.map((m) => ({ ...m })));
    setFiles(detail.files);
    setArtifacts(detail.artifacts);
    setApprovalMode(detail.approval_mode);
  }, []);

  const refreshSessions = useCallback(async () => {
    const res = await api.listSessions();
    setSessions(res.sessions);
    return res.sessions;
  }, []);

  const createAndOpenSession = useCallback(
    async (scenario?: ScenarioType) => {
      const created = await api.createSession(scenario ? { scenario } : undefined);
      await refreshSessions();
      await loadSessionDetail(created.session_id);
      return created.session_id;
    },
    [loadSessionDetail, refreshSessions]
  );

  // Bootstrap health + auth check (with seamless auto-login in native desktop mode)
  useEffect(() => {
    (async () => {
      let healthInfo: HealthInfo | null = null;
      try {
        healthInfo = await api.health();
        setHealth(healthInfo);
        if (!healthInfo.has_llm_key && healthInfo.allow_demo_mode) {
          setDemoMode(true);
        }
      } catch {
        // backend may still be starting
      }

      let loggedIn = false;
      if (getStoredToken()) {
        try {
          const me = await api.me();
          setUser(me.user);
          setQuota(me.quota);
          loggedIn = true;
        } catch {
          setStoredToken("");
        }
      }

      if (!loggedIn && healthInfo?.desktop_mode) {
        try {
          const desktopRes = await api.desktopLogin();
          setStoredToken(desktopRes.token);
          setUser(desktopRes.user);
          setQuota(desktopRes.quota);
        } catch {
          // fallback to auth modal if desktop login fails
        }
      }
      setAuthReady(true);
    })();
  }, []);

  // Load sessions & user model settings after login
  useEffect(() => {
    if (!user) return;
    (async () => {
      try {
        const [list, settings] = await Promise.all([
          refreshSessions(),
          api.getSettings().catch(() => null),
        ]);
        if (settings) {
          setModelSettings(settings);
          setDemoMode(!settings.has_effective_api_key && (health?.allow_demo_mode ?? true));
        }
        if (list.length > 0) {
          await loadSessionDetail(list[0].session_id);
        } else {
          await createAndOpenSession();
        }
      } catch (err) {
        notify(err instanceof Error ? err.message : "加载会话失败");
      }
    })();
  }, [user, health?.allow_demo_mode, refreshSessions, loadSessionDetail, createAndOpenSession]);

  // Smooth scroll to bottom on message updates
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Auto-collapse right inspector on narrow/split-screen viewports (<1180px)
  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth < 1180) {
        setShowInspector(false);
      }
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const handleUploadFiles = async (fileList: FileList | File[]) => {
    let sid = activeSessionId;
    if (!sid) {
      sid = await createAndOpenSession();
    }
    setUploading(true);
    try {
      const arr = Array.from(fileList);
      for (const f of arr) {
        await api.uploadFile(sid, f);
      }
      const detail = await api.getSession(sid);
      setFiles(detail.files);
      notify(`已上传 ${arr.length} 个课程文件`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploading(false);
    }
  };

  const handleModeChange = async (mode: ApprovalMode) => {
    setApprovalMode(mode);
    if (!activeSessionId) return;
    try {
      await api.setApprovalMode(activeSessionId, mode);
    } catch (err) {
      notify(err instanceof Error ? err.message : "切换审批模式失败");
    }
  };

  const handleDeleteSession = async (sid: string) => {
    try {
      await api.deleteSession(sid);
      const list = await refreshSessions();
      if (sid === activeSessionId) {
        if (list.length > 0) {
          await loadSessionDetail(list[0].session_id);
        } else {
          await createAndOpenSession();
        }
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : "删除失败");
    }
  };

  const updateAssistantTurn = (turnId: string, updater: (t: ChatTurnItem) => ChatTurnItem) => {
    setMessages((prev) => prev.map((m) => (m.id === turnId ? updater(m) : m)));
  };

  const sendMessage = async (textOverride?: string, forceDemo?: boolean) => {
    const text = (textOverride ?? input).trim();
    if (!text || streaming) return;

    let sid = activeSessionId;
    if (!sid) {
      sid = await createAndOpenSession();
    }

    const useDemo = forceDemo ?? demoMode;
    if (forceDemo) setDemoMode(true);
    if (!textOverride) setInput("");

    const userMsgId = `u_${Date.now()}`;
    const assistantMsgId = `a_${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        streaming: true,
        tools: [],
        approvals: [],
        confirmSteps: [],
      },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;
    setStreaming(true);

    try {
      await streamChat(
        sid,
        { message: text, demo_mode: useDemo },
        {
          onMeta: (data) => {
            setQuota(data.quota);
          },
          onToken: (piece) => {
            updateAssistantTurn(assistantMsgId, (t) => ({
              ...t,
              content: t.content + piece,
            }));
          },
          onToolApproveRequest: (req) => {
            updateAssistantTurn(assistantMsgId, (t) => ({
              ...t,
              approvals: [...(t.approvals || []), { ...req }],
            }));
          },
          onConfirmStepRequest: (req) => {
            updateAssistantTurn(assistantMsgId, (t) => ({
              ...t,
              confirmSteps: [...(t.confirmSteps || []), { ...req }],
            }));
          },
          onToolStart: (ev) => {
            updateAssistantTurn(assistantMsgId, (t) => ({
              ...t,
              tools: [
                ...(t.tools || []),
                {
                  id: `tool_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                  tool: ev.tool,
                  args: ev.args,
                  status: "running",
                },
              ],
            }));
          },
          onToolEnd: (ev) => {
            updateAssistantTurn(assistantMsgId, (t) => {
              const tools = [...(t.tools || [])];
              for (let i = tools.length - 1; i >= 0; i--) {
                if (tools[i].tool === ev.tool && tools[i].status === "running") {
                  tools[i] = {
                    ...tools[i],
                    status: ev.result.ok ? "ok" : ev.result.rejected_by_user ? "rejected" : "error",
                    result: ev.result,
                  };
                  break;
                }
              }
              return { ...t, tools };
            });
          },
          onStateUpdate: (data) => {
            setSessionState(data.state);
            setArtifacts(data.artifacts);
          },
          onDone: (data) => {
            setSessionState(data.state);
            setArtifacts(data.artifacts);
            setQuota(data.quota);
            updateAssistantTurn(assistantMsgId, (t) => ({
              ...t,
              content: t.content || data.reply,
              streaming: false,
            }));
          },
          onError: (msg) => {
            updateAssistantTurn(assistantMsgId, (t) => ({
              ...t,
              content: t.content ? `${t.content}\n\n> 错误：${msg}` : `> 错误：${msg}`,
              streaming: false,
            }));
          },
        },
        controller.signal
      );
      await refreshSessions();
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        const msg = err instanceof Error ? err.message : "连接中断";
        updateAssistantTurn(assistantMsgId, (t) => ({
          ...t,
          content: t.content || `> 请求出错：${msg}`,
          streaming: false,
        }));
      } else {
        updateAssistantTurn(assistantMsgId, (t) => ({ ...t, streaming: false }));
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  };

  const handleResolveToolApproval = async (
    turnId: string,
    requestId: string,
    decision: "approve" | "approve_session" | "reject",
    feedback?: string
  ) => {
    await api.resolveApproval(requestId, { decision, feedback });
    updateAssistantTurn(turnId, (t) => ({
      ...t,
      approvals: (t.approvals || []).map((a) =>
        a.request_id === requestId ? { ...a, resolved: { decision, feedback } } : a
      ),
    }));
  };

  const handleResolveConfirmStep = async (
    turnId: string,
    requestId: string,
    payload: { confirmed: boolean; selected_option: string; user_comment?: string }
  ) => {
    await api.resolveApproval(requestId, payload);
    updateAssistantTurn(turnId, (t) => ({
      ...t,
      confirmSteps: (t.confirmSteps || []).map((c) =>
        c.request_id === requestId
          ? { ...c, resolved: { selected_option: payload.selected_option, user_comment: payload.user_comment } }
          : c
      ),
    }));
  };

  if (!authReady) {
    return (
      <div className="aurora-canvas flex h-screen items-center justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-violet-500" />
      </div>
    );
  }

  if (!user) {
    return (
      <AuthModal
        allowDemo={health?.allow_demo_mode ?? true}
        onSuccess={(u, q) => {
          setUser(u);
          setQuota(q);
        }}
      />
    );
  }

  return (
    <div
      className="aurora-canvas relative flex h-screen w-screen overflow-hidden"
      onDragOver={(e) => {
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDragOver(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDragOver(false);
        if (e.dataTransfer.files?.length) {
          void handleUploadFiles(e.dataTransfer.files);
        }
      }}
    >
      {/* Full-window drag-and-drop frosted overlay */}
      {dragOver && (
        <div className="pointer-events-none absolute inset-0 z-50 flex items-center justify-center bg-violet-100/60 backdrop-blur-md">
          <div className="glass-card flex flex-col items-center gap-3 rounded-3xl border-2 border-dashed border-violet-400 px-12 py-10">
            <UploadCloud className="h-10 w-10 text-violet-500" />
            <div className="text-base font-semibold text-slate-800">松开即可挂载课程资料</div>
            <div className="text-xs text-slate-500">支持 PPTX · PDF · DOCX · CSV · XLSX · 源码</div>
          </div>
        </div>
      )}

      {/* Toast Notification */}
      {toast && (
        <div className="glass-card fixed top-4 left-1/2 z-50 -translate-x-1/2 rounded-full border-violet-200 px-4 py-2 text-xs font-medium text-violet-800 shadow-lg">
          {toast}
        </div>
      )}

      {/* Left Sidebar */}
      <Sidebar
        user={user}
        quota={quota}
        desktopMode={Boolean(health?.desktop_mode)}
        modelSettings={modelSettings}
        sessions={sessions}
        activeSessionId={activeSessionId}
        files={files}
        uploading={uploading}
        onNewSession={(sc) => void createAndOpenSession(sc)}
        onSelectSession={(sid) => void loadSessionDetail(sid)}
        onDeleteSession={(sid) => void handleDeleteSession(sid)}
        onUploadFiles={(fl) => void handleUploadFiles(fl)}
        onOpenSettings={() => setShowSettings(true)}
        onLogout={() => {
          setStoredToken("");
          setUser(null);
          setModelSettings(null);
          setSessions([]);
          setMessages([]);
        }}
      />

      {/* In-App Model & API Settings Modal */}
      <SettingsModal
        open={showSettings}
        initialSettings={modelSettings}
        onClose={() => setShowSettings(false)}
        onSaved={(next) => {
          setModelSettings(next);
          if (next.has_effective_api_key) {
            setDemoMode(false);
            notify(`已保存模型配置（${next.llm_model}），已切换至真实模型模式`);
          } else {
            notify("模型配置已更新");
          }
        }}
      />

      {/* Center Workspace */}
      <main className="flex min-w-0 flex-1 flex-col">
        {/* Minimalist Top Bar */}
        <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-violet-100/80 bg-white/55 px-5 py-2 backdrop-blur-md">
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-sm font-semibold text-slate-800">
              {sessionState?.project_meta.title ||
                sessionState?.project_meta.course_name ||
                "新课程写作任务"}
            </h2>
            {sessionState?.scenario && (
              <span className="shrink-0 whitespace-nowrap rounded-full bg-violet-100/80 px-2.5 py-0.5 text-[11px] font-medium text-violet-700">
                {SCENARIO_LABELS[sessionState.scenario]}
              </span>
            )}
            {sessionState?.stage && (
              <span className="hidden shrink-0 whitespace-nowrap rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-medium text-blue-600 md:inline-flex">
                {STAGE_LABELS[sessionState.stage]}
              </span>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {/* Codex-style Approval Mode Segmented Control */}
            <div className="flex shrink-0 items-center rounded-xl bg-violet-50/80 p-0.5 text-[11px] font-medium ring-1 ring-violet-100">
              {(
                [
                  { mode: "strict", label: "逐步确认" },
                  { mode: "confirm", label: "平衡审批" },
                  { mode: "auto", label: "自动模式" },
                ] as const
              ).map((item) => (
                <button
                  key={item.mode}
                  type="button"
                  onClick={() => void handleModeChange(item.mode)}
                  className={`whitespace-nowrap rounded-lg px-2.5 py-1 transition ${
                    approvalMode === item.mode
                      ? "bg-white text-violet-700 shadow-2xs"
                      : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>

            {(health?.allow_user_api_keys ?? true) && (
              <button
                type="button"
                onClick={() => setShowSettings(true)}
                className={`inline-flex shrink-0 whitespace-nowrap items-center gap-1.5 rounded-xl px-2.5 py-1 text-[11px] font-medium transition ${
                  modelSettings?.has_effective_api_key
                    ? "bg-white/80 text-slate-600 ring-1 ring-violet-100 hover:border-violet-300 hover:text-violet-700"
                    : "bg-gradient-to-r from-blue-50 via-violet-50 to-pink-50 text-violet-700 ring-1 ring-violet-200/90 hover:ring-violet-300"
                }`}
                title="配置大模型 API Key、Base URL 与联网检索"
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    modelSettings?.has_effective_api_key ? "bg-teal-400" : "bg-pink-400"
                  }`}
                />
                <SlidersHorizontal className="h-3 w-3" />
                模型设置
              </button>
            )}

            {health?.allow_demo_mode && (
              <button
                type="button"
                onClick={() => {
                  if (demoMode && !modelSettings?.has_effective_api_key) {
                    setShowSettings(true);
                    return;
                  }
                  setDemoMode((v) => !v);
                }}
                className={`inline-flex shrink-0 whitespace-nowrap items-center gap-1 rounded-xl px-2.5 py-1 text-[11px] font-medium transition ${
                  demoMode
                    ? "bg-pink-100/80 text-pink-700 ring-1 ring-pink-200"
                    : "bg-white/80 text-slate-500 ring-1 ring-violet-100 hover:text-violet-700"
                }`}
                title="开启后无需真实模型 API Key，直接演示流式审批流程"
              >
                <Sparkles className="h-3 w-3" />
                {demoMode ? "演示模式" : "真实模型"}
              </button>
            )}

            <button
              type="button"
              onClick={() => setShowInspector((v) => !v)}
              className="shrink-0 rounded-xl p-2 text-slate-500 transition hover:bg-white/80 hover:text-violet-700"
              title="切换右侧一致性账本"
            >
              {showInspector ? (
                <PanelRightClose className="h-4 w-4" />
              ) : (
                <PanelRightOpen className="h-4 w-4" />
              )}
            </button>
          </div>
        </header>

        {/* Scrollable Message Stream */}
        <div className="flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-[780px]">
            {messages.length === 0 ? (
              <div className="py-10">
                <div className="mb-8 text-center">
                  <div className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-violet-200/80 bg-white/80 px-3.5 py-1 text-[11px] font-medium text-violet-600 shadow-2xs">
                    <Sparkles className="h-3.5 w-3.5 text-pink-500" />
                    透明步骤审批 · 真实文献核验 · 隔离 Python 沙箱
                  </div>
                  <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                    让每一篇
                    <span className="brand-gradient-text mx-1.5">结课论文、实验报告与课程设计</span>
                    更有章法
                  </h1>
                  <p className="mx-auto mt-2.5 max-w-lg text-xs leading-relaxed text-slate-500">
                    上传你的课程 PPT、实验指导书、原始数据表或代码，Agent 将先与你确认大纲，再分章高质量推进——每一步计算与导出都清晰可控。
                  </p>
                </div>

                <div className="grid gap-3.5 sm:grid-cols-3">
                  {STARTER_CARDS.map((card) => {
                    const Icon = card.icon;
                    return (
                      <button
                        key={card.scenario}
                        type="button"
                        onClick={() => void sendMessage(card.prompt)}
                        className="glass-card group flex flex-col items-start rounded-2xl p-4 text-left transition hover:-translate-y-0.5 hover:border-violet-300/80 hover:shadow-md"
                      >
                        <div
                          className={`mb-3 inline-flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br ring-1 ${card.accent}`}
                        >
                          <Icon className="h-4 w-4" />
                        </div>
                        <div className="text-sm font-semibold text-slate-800 group-hover:text-violet-700">
                          {card.title}
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-slate-500">{card.desc}</p>
                      </button>
                    );
                  })}
                </div>

                {health?.allow_demo_mode && (
                  <div className="mt-6 text-center">
                    <button
                      type="button"
                      onClick={() =>
                        void sendMessage("帮我处理《大学物理》单摆测重力加速度的 4 组实测实验数据", true)
                      }
                      className="inline-flex items-center gap-2 rounded-full border border-pink-200/90 bg-white/90 px-4 py-2 text-xs font-medium text-violet-700 shadow-2xs transition hover:border-violet-300 hover:bg-violet-50/60"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-pink-500" />
                      立即体验完整「Python 审批 + 里程碑大纲确认」离线演示
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-6">
                {messages.map((m) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex justify-end">
                      <div className="max-w-[82%] rounded-2xl rounded-br-md border border-blue-200/70 bg-gradient-to-br from-blue-50/95 via-indigo-50/90 to-violet-50/85 px-4 py-3 text-sm leading-relaxed text-slate-800 shadow-2xs">
                        {m.content}
                      </div>
                    </div>
                  ) : (
                    <div key={m.id} className="space-y-1.5">
                      <div className="flex items-center gap-2 text-[11px] font-medium text-violet-500">
                        <span className="brand-gradient-bg inline-block h-2 w-2 rounded-full" />
                        <span>Course Paper Writer</span>
                        {m.streaming && (
                          <Loader2 className="h-3 w-3 animate-spin text-pink-400" />
                        )}
                      </div>

                      {/* Tool Traces */}
                      {(m.tools || []).map((tr) => (
                        <ToolTraceChip key={tr.id} trace={tr} />
                      ))}

                      {/* Inline Codex Tool Approval Cards */}
                      {(m.approvals || []).map((ap) => (
                        <ApprovalCard
                          key={ap.request_id}
                          item={ap}
                          onResolve={(rid, dec, fb) => handleResolveToolApproval(m.id, rid, dec, fb)}
                        />
                      ))}

                      {/* Inline Milestone Confirmation Cards */}
                      {(m.confirmSteps || []).map((cs) => (
                        <ConfirmStepCard
                          key={cs.request_id}
                          item={cs}
                          onResolve={(rid, payload) => handleResolveConfirmStep(m.id, rid, payload)}
                        />
                      ))}

                      {/* Streamed Markdown Prose */}
                      {m.content && (
                        <div className="pt-1">
                          <MarkdownView content={m.content} />
                        </div>
                      )}
                    </div>
                  )
                )}
                <div ref={bottomRef} />
              </div>
            )}
          </div>
        </div>

        {/* Floating Bottom Composer */}
        <div className="shrink-0 px-6 pb-5 pt-2">
          <div className="mx-auto max-w-[780px]">
            {files.length > 0 && (
              <div className="mb-2 flex flex-wrap items-center gap-1.5 px-1">
                <span className="text-[10px] text-slate-400">快速引用：</span>
                {files.slice(0, 6).map((f) => (
                  <button
                    key={f.name}
                    type="button"
                    onClick={() => setInput((prev) => `${prev}${prev ? " " : ""}@${f.name} `)}
                    className="rounded-full border border-violet-200/70 bg-white/80 px-2.5 py-0.5 text-[11px] text-violet-700 transition hover:bg-violet-50"
                  >
                    @{f.name}
                  </button>
                ))}
              </div>
            )}

            <div className="glass-card flex items-end gap-2 rounded-2xl p-2.5 transition focus-within:border-violet-400/70 focus-within:ring-2 focus-within:ring-violet-200/60">
              <button
                type="button"
                title="上传课程课件、数据表或源码"
                onClick={() => composerFileRef.current?.click()}
                className="rounded-xl p-2.5 text-slate-400 transition hover:bg-violet-50 hover:text-violet-600"
              >
                <Paperclip className="h-4 w-4" />
              </button>
              <input
                ref={composerFileRef}
                type="file"
                multiple
                className="hidden"
                onChange={(e) => {
                  if (e.target.files?.length) {
                    void handleUploadFiles(e.target.files);
                    e.target.value = "";
                  }
                }}
              />

              <textarea
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void sendMessage();
                  }
                }}
                placeholder="输入课程题目、实验数据或修改需求…（支持拖入课件）"
                className="max-h-40 min-h-[40px] flex-1 resize-none bg-transparent py-2 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none"
              />

              {streaming ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-rose-500 text-white shadow-sm transition hover:bg-rose-600"
                  title="停止生成"
                >
                  <Square className="h-4 w-4 fill-current" />
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!input.trim()}
                  onClick={() => void sendMessage()}
                  className="brand-gradient-bg flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-white shadow-sm shadow-violet-300/50 transition hover:opacity-95 disabled:opacity-35"
                  title="发送"
                >
                  <ArrowUp className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      </main>

      {/* Right Collapsible Inspector */}
      {showInspector && (
        <InspectorPanel
          state={sessionState}
          artifacts={artifacts}
          onQuickPrompt={(p) => void sendMessage(p)}
        />
      )}
    </div>
  );
}
