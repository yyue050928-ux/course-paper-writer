import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  ChevronRight,
  GraduationCap,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Square,
  UploadCloud,
  X,
} from "lucide-react";
import { api, getStoredToken, setStoredToken, streamChat } from "./api";
import { ApprovalCard } from "./components/ApprovalCard";
import { CheckpointResumeBar } from "./components/CheckpointResumeBar";
import { ComposerModelPicker } from "./components/ComposerModelPicker";
import { ConfirmStepCard } from "./components/ConfirmStepCard";
import { InspectorPanel } from "./components/InspectorPanel";
import { LaunchTransition } from "./components/LaunchTransition";
import { MarkdownView } from "./components/MarkdownView";
import {
  ALL_STARTER_PROMPTS,
  getScenarioTemplateLabel,
  SessionOnboardingModal,
  type OnboardingStep,
  type StarterCardSpec,
} from "./components/SessionOnboardingModal";
import { SettingsModal } from "./components/SettingsModal";
import { Sidebar } from "./components/Sidebar";
import { useDesktopWindow, WindowControls } from "./components/WindowControls";
import {
  loadStoredEffort,
  ReasoningEffortSlider,
  storeEffort,
  type ReasoningEffort,
} from "./components/ReasoningEffortSlider";
import type {
  AcademicProfile,
  AgentRunRecord,
  ApprovalMode,
  ArtifactItem,
  AssignmentBrief,
  AuthUser,
  AvailableModelsResponse,
  ChatTurnItem,
  CitationStyleType,
  CLIQuotaInfo,
  DisciplineType,
  HealthInfo,
  ModelSettingsInfo,
  RubricItem,
  ScenarioType,
  SessionListItem,
  SessionState,
  SpecialistSkillType,
  TextbookCandidate,
  ToolTraceItem,
  UploadedFileItem,
} from "./types";
import {
  CITATION_STYLE_LABELS,
  DISCIPLINE_LABELS,
  SCENARIO_LABELS,
  SPECIALIST_SKILL_LABELS,
  TOOL_LABELS,
  WORKFLOW_STAGES,
} from "./types";

const ONBOARDED_SESSIONS_KEY = "cpw_onboarded_sessions_v1";

function loadOnboardedSessionIds(): Set<string> {
  try {
    const raw = localStorage.getItem(ONBOARDED_SESSIONS_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? new Set(parsed.filter((x): x is string => typeof x === "string")) : new Set();
  } catch {
    return new Set();
  }
}

function saveOnboardedSessionIds(ids: Set<string>): void {
  try {
    localStorage.setItem(ONBOARDED_SESSIONS_KEY, JSON.stringify(Array.from(ids).slice(-200)));
  } catch {
    // ignore storage quota errors
  }
}

const ALL_TEMPLATE_PROMPTS = ALL_STARTER_PROMPTS;

function ToolTraceChip({ trace }: { trace: ToolTraceItem }) {
  const [open, setOpen] = useState(false);
  const label = TOOL_LABELS[trace.tool] || trace.tool;

  return (
    <div className="my-1.5 rounded-xl border border-stone-200/85 bg-white/80 text-xs shadow-2xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-3 py-1.5 text-left"
      >
        <span className="flex items-center gap-2">
          {trace.status === "running" ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-claude-500" />
          ) : trace.status === "ok" ? (
            <Check className="h-3.5 w-3.5 text-teal-500" />
          ) : (
            <X className="h-3.5 w-3.5 text-claude-500" />
          )}
          <span className="font-medium text-stone-700">{label}</span>
          <span className="font-mono text-[10px] text-stone-400">{trace.tool}</span>
        </span>
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 text-stone-400" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-stone-400" />
        )}
      </button>
      {open && (
        <div className="border-t border-stone-200/80 px-3 py-2 font-mono text-[11px] text-stone-600">
          <div className="mb-1 text-[10px] font-sans text-stone-400">输入参数</div>
          <pre className="max-h-32 overflow-auto rounded-lg bg-stone-50 p-2">
            {JSON.stringify(trace.args, null, 2)}
          </pre>
          {trace.result && (
            <>
              <div className="mt-2 mb-1 text-[10px] font-sans text-stone-400">执行结果</div>
              <pre className="max-h-36 overflow-auto rounded-lg bg-stone-50 p-2">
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
  const [bootError, setBootError] = useState("");
  const [showLaunch, setShowLaunch] = useState(true);
  const [workspaceEntered, setWorkspaceEntered] = useState(false);

  const [sessions, setSessions] = useState<SessionListItem[]>([]);
  const [activeSessionId, setActiveSessionId] = useState("");
  const [resumableRun, setResumableRun] = useState<AgentRunRecord | null>(null);
  const [pendingApprovalCount, setPendingApprovalCount] = useState(0);
  const [sessionState, setSessionState] = useState<SessionState | null>(null);
  const [messages, setMessages] = useState<ChatTurnItem[]>([]);
  const [files, setFiles] = useState<UploadedFileItem[]>([]);
  const [artifacts, setArtifacts] = useState<ArtifactItem[]>([]);
  const [approvalMode, setApprovalMode] = useState<ApprovalMode>("confirm");
  const [modelSettings, setModelSettings] = useState<ModelSettingsInfo | null>(null);
  const [availableModels, setAvailableModels] = useState<AvailableModelsResponse | null>(null);
  const [loadingModels, setLoadingModels] = useState(false);
  const [switchingModel, setSwitchingModel] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState<"api" | "cli" | "profile" | undefined>(undefined);
  const [academicProfile, setAcademicProfile] = useState<AcademicProfile | null>(null);
  const [cliQuotas, setCliQuotas] = useState<
    Record<"codex_cli" | "antigravity_cli" | "doubao_cli", CLIQuotaInfo> | null
  >(null);
  const [loadingCliQuotas, setLoadingCliQuotas] = useState(false);
  const autoQuotaFetchedRef = useRef(false);
  const desktopWin = useDesktopWindow();
  const [reasoningEffort, setReasoningEffort] = useState<ReasoningEffort>(loadStoredEffort);
  const reasoningEffortRef = useRef<ReasoningEffort>(reasoningEffort);
  reasoningEffortRef.current = reasoningEffort;
  const [showInspector, setShowInspector] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1180 : true
  );

  const [input, setInput] = useState("");
  const [sessionBootstrapped, setSessionBootstrapped] = useState(false);
  const [onboardingStep, setOnboardingStep] = useState<OnboardingStep>(1);
  const [pendingDiscipline, setPendingDiscipline] = useState<DisciplineType>("");
  const [pendingScenario, setPendingScenario] = useState<ScenarioType | null>(null);
  const [selectedTaskTitle, setSelectedTaskTitle] = useState("");
  const [onboardedSessionIds, setOnboardedSessionIds] = useState<Set<string>>(loadOnboardedSessionIds);
  const [creatingSession, setCreatingSession] = useState(false);
  const [streaming, setStreaming] = useState(false);

  useEffect(() => {
    if (!activeSessionId) {
      setResumableRun(null);
      setPendingApprovalCount(0);
      return;
    }
    api
      .getPlan(activeSessionId)
      .then((res) => {
        setResumableRun(res.latest_run || null);
        setPendingApprovalCount((res.pending_approvals || []).length);
      })
      .catch(() => {
        setResumableRun(null);
        setPendingApprovalCount(0);
      });
  }, [activeSessionId, streaming]);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [toast, setToast] = useState("");
  const [textbookTitle, setTextbookTitle] = useState("");
  const [textbookPublisher, setTextbookPublisher] = useState("");
  const [searchingTextbooks, setSearchingTextbooks] = useState(false);
  const [textbookSearched, setTextbookSearched] = useState(false);
  const [textbookResults, setTextbookResults] = useState<TextbookCandidate[]>([]);
  const [importingTextbookId, setImportingTextbookId] = useState("");
  const [importedTextbookIds, setImportedTextbookIds] = useState<string[]>([]);
  const [parsingBrief, setParsingBrief] = useState(false);
  const [savingBrief, setSavingBrief] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const composerFileRef = useRef<HTMLInputElement | null>(null);
  const composerTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const creatingSessionRef = useRef(false);

  const markSessionOnboarded = useCallback((sid: string) => {
    if (!sid) return;
    setOnboardedSessionIds((prev) => {
      if (prev.has(sid)) return prev;
      const next = new Set(prev);
      next.add(sid);
      saveOnboardedSessionIds(next);
      return next;
    });
  }, []);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? "" : cur)), 3200);
  };

  const refreshCliQuotas = useCallback(async (forceRefresh = false) => {
    setLoadingCliQuotas(true);
    try {
      const res = await api.getCliQuota(forceRefresh);
      setCliQuotas(res.providers);
    } catch {
      // Keep UI responsive if quota query fails transiently
    } finally {
      setLoadingCliQuotas(false);
    }
  }, []);

  const refreshAvailableModels = useCallback(async (forceRefresh = false) => {
    setLoadingModels(true);
    try {
      const res = await api.getModels(forceRefresh);
      setAvailableModels(res);
    } catch {
      // Keep composer usable even if remote /models probe fails transiently
    } finally {
      setLoadingModels(false);
    }
  }, []);

  const clearActiveSession = useCallback(() => {
    setActiveSessionId("");
    setSessionState(null);
    setMessages([]);
    setFiles([]);
    setArtifacts([]);
    setApprovalMode("confirm");
    setOnboardingStep(1);
    setPendingDiscipline("");
    setPendingScenario(null);
    setSelectedTaskTitle("");
    setTextbookTitle("");
    setTextbookPublisher("");
    setTextbookResults([]);
    setTextbookSearched(false);
    setImportedTextbookIds([]);
  }, []);

  const loadSessionDetail = useCallback(async (sid: string) => {
    const detail = await api.getSession(sid);
    setActiveSessionId(sid);
    setSessionState(detail.state);
    setMessages(detail.messages.map((m) => ({ ...m })));
    setFiles(detail.files);
    setArtifacts(detail.artifacts);
    setApprovalMode(detail.approval_mode);
    const disc = detail.state.project_meta.discipline || "";
    const scen = detail.state.scenario;
    setPendingDiscipline(disc);
    setPendingScenario(scen);
    setSelectedTaskTitle(scen ? SCENARIO_LABELS[scen] : "");
    if (detail.messages.length === 0 && !detail.state.project_meta.onboarding_completed) {
      if (scen) {
        setOnboardingStep(3);
      } else if (disc || detail.state.project_meta.discipline_confirmed) {
        setOnboardingStep(2);
      } else {
        setOnboardingStep(1);
      }
    }
    setTextbookTitle("");
    setTextbookPublisher("");
    setTextbookResults([]);
    setTextbookSearched(false);
    setImportedTextbookIds([]);
  }, []);

  const refreshSessions = useCallback(async () => {
    const res = await api.listSessions();
    setSessions(res.sessions);
    return res.sessions;
  }, []);

  const createAndOpenSession = useCallback(
    async (scenario?: ScenarioType) => {
      if (creatingSessionRef.current) return "";
      creatingSessionRef.current = true;
      setCreatingSession(true);
      try {
        const created = await api.createSession(scenario ? { scenario } : undefined);
        setActiveSessionId(created.session_id);
        setSessionState(created.state);
        setMessages([]);
        setFiles([]);
        setArtifacts([]);
        setApprovalMode(created.approval_mode);
        setOnboardingStep(scenario ? 3 : 1);
        setPendingDiscipline(created.state.project_meta.discipline || "");
        setPendingScenario(created.state.scenario);
        setSelectedTaskTitle(created.state.scenario ? SCENARIO_LABELS[created.state.scenario] : "");
        setTextbookTitle("");
        setTextbookPublisher("");
        setTextbookResults([]);
        setTextbookSearched(false);
        setImportedTextbookIds([]);
        if (!scenario) {
          setInput("");
        }
        await refreshSessions();
        return created.session_id;
      } catch (err) {
        notify(err instanceof Error ? err.message : "新建课程写作任务失败");
        return "";
      } finally {
        creatingSessionRef.current = false;
        setCreatingSession(false);
      }
    },
    [refreshSessions]
  );

  // Seamless passwordless workspace bootstrap (desktop local user or isolated web guest)
  const bootstrapWorkspace = useCallback(async () => {
    setBootError("");
    const maxAttempts = 4;
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      try {
        const healthInfo = await api.health();
        setHealth(healthInfo);

        if (getStoredToken()) {
          try {
            const me = await api.me();
            setUser(me.user);
            return;
          } catch {
            setStoredToken("");
          }
        }

        const entry = healthInfo.desktop_mode
          ? await api.desktopLogin()
          : await api.guestLogin();
        setStoredToken(entry.token);
        setUser(entry.user);
        return;
      } catch {
        if (attempt < maxAttempts - 1) {
          await new Promise((r) => window.setTimeout(r, 550));
        }
      }
    }
    setBootError("未能连接到工作台后端服务，请稍候点击下方按钮重试。");
  }, []);

  useEffect(() => {
    void bootstrapWorkspace();
  }, [bootstrapWorkspace]);

  // Load sessions & user model settings after login
  useEffect(() => {
    if (!user) return;
    (async () => {
      try {
        const [list, settings, profRes] = await Promise.all([
          refreshSessions(),
          api.getSettings().catch(() => null),
          api.getProfile().catch(() => null),
        ]);
        if (profRes?.profile) {
          setAcademicProfile(profRes.profile);
        }
        if (settings) {
          setModelSettings(settings);
          if (
            settings.cli_backends_enabled &&
            (settings.llm_provider === "codex_cli" ||
              settings.llm_provider === "antigravity_cli" ||
              settings.llm_provider === "doubao_cli") &&
            !autoQuotaFetchedRef.current
          ) {
            autoQuotaFetchedRef.current = true;
            void refreshCliQuotas(false);
          }
        }
        if (list.length > 0) {
          await loadSessionDetail(list[0].session_id);
        } else {
          clearActiveSession();
        }
      } catch (err) {
        notify(err instanceof Error ? err.message : "加载会话失败");
      } finally {
        setSessionBootstrapped(true);
      }
    })();
  }, [user, refreshSessions, loadSessionDetail, clearActiveSession, refreshCliQuotas]);

  // Auto-fetch selectable models whenever active backend credentials/provider become ready
  useEffect(() => {
    if (!user || !modelSettings) return;
    const ready = Boolean(modelSettings.has_effective_backend ?? modelSettings.has_effective_api_key);
    if (!ready) {
      setAvailableModels(null);
      return;
    }
    void refreshAvailableModels(false);
  }, [
    user,
    modelSettings?.llm_provider,
    modelSettings?.llm_base_url,
    modelSettings?.has_effective_backend,
    modelSettings?.has_effective_api_key,
    refreshAvailableModels,
  ]);

  // Smooth scroll to bottom on message updates
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Auto-grow composer textarea height smoothly up to 160px
  useEffect(() => {
    const el = composerTextareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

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
    if (!activeSessionId) {
      notify("请先新建课程写作任务，再上传课程资料");
      return;
    }
    const sid = activeSessionId;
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

  const handleQuickSwitchModel = async (modelId: string) => {
    if (!modelSettings || switchingModel) return;
    const provider = modelSettings.llm_provider || "api";
    const isCli =
      provider === "codex_cli" ||
      provider === "antigravity_cli" ||
      provider === "doubao_cli";
    setSwitchingModel(true);
    try {
      const updated = await api.saveSettings(
        isCli
          ? { llm_provider: provider, cli_model: modelId }
          : { llm_provider: "api", llm_model: modelId }
      );
      setModelSettings(updated);
      setAvailableModels((prev) =>
        prev && prev.provider === provider
          ? {
              ...prev,
              current_model: modelId,
              models:
                modelId && !prev.models.some((m) => m.id === modelId)
                  ? [{ id: modelId, label: modelId }, ...prev.models]
                  : prev.models,
            }
          : prev
      );
      const matched = availableModels?.models.find((m) => m.id === modelId);
      if (isCli && !modelId) {
        notify(
          provider === "codex_cli"
            ? "已恢复跟随 Codex CLI 默认模型"
            : provider === "doubao_cli"
              ? "已恢复跟随豆包 CLI 默认模型"
              : "已恢复跟随 Antigravity CLI 默认模型"
        );
      } else {
        notify(`已切换模型：${matched?.label || modelId}`);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : "切换模型失败");
    } finally {
      setSwitchingModel(false);
    }
  };

  const focusComposerEnd = (nextValue?: string) => {
    window.requestAnimationFrame(() => {
      const el = composerTextareaRef.current;
      if (!el) return;
      el.focus();
      const pos = (nextValue ?? el.value).length;
      el.setSelectionRange(pos, pos);
    });
  };

  const handleOnboardingSelectDiscipline = async (discipline: DisciplineType) => {
    if (!activeSessionId) return;
    setPendingDiscipline(discipline);
    setSelectedTaskTitle("");
    setOnboardingStep(2);
    try {
      const res = await api.setDiscipline(activeSessionId, {
        discipline,
        confirmed: Boolean(discipline),
      });
      setSessionState(res.state);
      await refreshSessions();
    } catch (err) {
      notify(err instanceof Error ? err.message : "更新学科大类失败");
    }
  };

  const applyTaskSelection = async (opts: {
    scenario: ScenarioType;
    title: string;
    prompt: string;
  }) => {
    if (!activeSessionId) return;
    setPendingScenario(opts.scenario);
    setSelectedTaskTitle(opts.title);
    const trimmed = input.trim();
    if (!trimmed || ALL_TEMPLATE_PROMPTS.has(trimmed)) {
      setInput(opts.prompt);
    }
    setOnboardingStep(3);
    try {
      const res = await api.setScenario(activeSessionId, opts.scenario);
      setSessionState(res.state);
      await refreshSessions();
    } catch (err) {
      notify(err instanceof Error ? err.message : "切换写作任务失败");
    }
  };

  const handleSelectStarterCard = (card: StarterCardSpec) => {
    void applyTaskSelection({
      scenario: card.scenario,
      title: card.title,
      prompt: card.prompt,
    });
  };

  const handleCompleteOnboarding = async () => {
    if (!activeSessionId) return;
    markSessionOnboarded(activeSessionId);
    setSessionState((prev) =>
      prev
        ? {
            ...prev,
            project_meta: { ...prev.project_meta, onboarding_completed: true },
          }
        : prev
    );
    focusComposerEnd();
    try {
      const res = await api.completeOnboarding(activeSessionId, true);
      setSessionState(res.state);
      await refreshSessions();
    } catch (err) {
      notify(err instanceof Error ? err.message : "保存引导状态失败");
    }
  };

  const syncTextbookNoteIntoComposer = (title: string, publisher: string) => {
    const cleanTitle = title.trim().replace(/^[《〈]+|[》〉]+$/g, "");
    const cleanPub = publisher.trim();
    if (!cleanTitle) return;
    const noteLine = cleanPub
      ? `参考教材：《${cleanTitle}》（${cleanPub}）`
      : `参考教材：《${cleanTitle}》`;
    setInput((prev) => {
      if (prev.includes(`《${cleanTitle}》`)) return prev;
      const cleaned = prev.replace(/\n?参考教材：《书名》（出版社）/g, "").trimEnd();
      return cleaned ? `${cleaned}\n${noteLine}` : noteLine;
    });
  };

  const handleSearchTextbooks = async () => {
    if (!activeSessionId) return;
    const cleanTitle = textbookTitle.trim();
    if (!cleanTitle) {
      notify("请先输入教材书名，再点击在线查找电子书");
      return;
    }
    setSearchingTextbooks(true);
    setTextbookSearched(false);
    try {
      const res = await api.searchTextbooks(activeSessionId, {
        title: cleanTitle,
        publisher: textbookPublisher.trim(),
        limit: 6,
      });
      setTextbookResults(res.results || []);
      setTextbookSearched(true);
      if ((res.results || []).length > 0) {
        const oaCount = (res.results || []).filter((b) => b.ebook_status === "oa_pdf").length;
        notify(
          oaCount > 0
            ? `查找到 ${res.results.length} 本相关电子书籍（其中 ${oaCount} 本含开放全文 PDF），点击「导入教材」即可加入课程资料`
            : `查找到 ${res.results.length} 本匹配教材电子书目与在线阅读源，点击「导入教材」即可入库`
        );
      } else {
        notify("公开电子书库暂未检索到同名条目，可直接将书名+出版社带入对话交由 Agent 核验");
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : "在线查找电子书失败");
    } finally {
      setSearchingTextbooks(false);
    }
  };

  const handleImportTextbook = async (book: TextbookCandidate) => {
    if (!activeSessionId || importingTextbookId) return;
    setImportingTextbookId(book.id);
    try {
      const { id: _ignoreId, ...bookPayload } = book;
      const res = await api.importTextbook(activeSessionId, bookPayload);
      setFiles(res.files);
      setSessionState(res.state);
      setImportedTextbookIds((prev) => (prev.includes(book.id) ? prev : [...prev, book.id]));
      syncTextbookNoteIntoComposer(book.title, book.publisher || textbookPublisher);
      notify(
        res.pdf_downloaded
          ? `已下载《${res.title}》开放电子书 PDF 与教材档案至当前课程资料库`
          : `已导入《${res.title}》电子教材档案与标准引文 [M] 至当前课程资料库`
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : "导入电子教材失败");
    } finally {
      setImportingTextbookId("");
    }
  };

  const handleCitationStyleChange = async (citationStyle: CitationStyleType) => {
    if (!activeSessionId) return;
    try {
      const res = await api.setCitationStyle(activeSessionId, citationStyle);
      setSessionState(res.state);
      notify(`已切换参考文献格式：${CITATION_STYLE_LABELS[citationStyle]}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "更新参考文献格式失败");
    }
  };

  const handleUploadAndParseBrief = async (opts: {
    files?: File[];
    rawText?: string;
    useExistingFiles?: boolean;
  }) => {
    if (!activeSessionId || parsingBrief) return;
    const sid = activeSessionId;
    setParsingBrief(true);
    try {
      const uploadedNames: string[] = [];
      if (opts.files && opts.files.length > 0) {
        for (const f of opts.files) {
          const up = await api.uploadFile(sid, f);
          uploadedNames.push(up.name);
        }
        const detail = await api.getSession(sid);
        setFiles(detail.files);
      }

      const targetFilePaths = opts.useExistingFiles
        ? files
            .map((f) => f.name)
            .filter((name) => !name.startsWith("教材档案_"))
        : uploadedNames;

      const res = await api.parseBrief(sid, {
        file_paths: targetFilePaths,
        raw_text: opts.rawText || "",
        apply_to_state: true,
        overwrite_meta: true,
      });

      if (!res.ok) {
        notify(res.error || "未能提取到明确的作业要求，请尝试直接粘贴要求文字");
        return;
      }

      setSessionState(res.state);
      const nextDisc = res.state.project_meta.discipline || "";
      const nextScen = res.state.scenario;
      if (nextDisc) setPendingDiscipline(nextDisc);
      if (nextScen) {
        setPendingScenario(nextScen);
        setSelectedTaskTitle(SCENARIO_LABELS[nextScen]);
      }

      // Pre-fill composer smoothly if empty or still holding a generic starter prompt
      const trimmedInput = input.trim();
      if (!trimmedInput || ALL_TEMPLATE_PROMPTS.has(trimmedInput)) {
        const coursePart = res.state.project_meta.course_name
          ? `《${res.state.project_meta.course_name}》`
          : "本门课程";
        const scenPart = nextScen ? SCENARIO_LABELS[nextScen] : "课程作业";
        const wcPart = res.state.project_meta.target_word_count
          ? `（目标约 ${res.state.project_meta.target_word_count} 字）`
          : "";
        setInput(
          `我已导入${coursePart}${scenPart}的作业要求和评分标准${wcPart}，请结合课程资料和评分点先帮我梳理选题与章节大纲。`
        );
      }

      if (onboardingStep === 1) {
        setOnboardingStep(nextScen ? 3 : 2);
      }
      await refreshSessions();

      const rubricCount = (res.rubric_items || []).length;
      const warnNote = res.warnings && res.warnings.length > 0 ? `（提示：${res.warnings[0]}）` : "";
      notify(
        rubricCount > 0
          ? `已提取作业要求与 ${rubricCount} 项评分点${warnNote}`
          : `已提取作业格式与字数要求${warnNote}`
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : "解析作业要求失败");
    } finally {
      setParsingBrief(false);
    }
  };

  const handleUpdateBrief = async (payload: {
    assignment_brief?: Partial<AssignmentBrief> | null;
    rubric_items?: RubricItem[];
    confirmed_by_user?: boolean;
  }) => {
    if (!activeSessionId) return;
    setSavingBrief(true);
    try {
      const res = await api.updateBrief(activeSessionId, payload);
      setSessionState(res.state);
      notify("已保存作业要求与评分点");
    } catch (err) {
      notify(err instanceof Error ? err.message : "保存作业要求失败");
    } finally {
      setSavingBrief(false);
    }
  };

  const handleInspectorParseBriefText = async (rawText: string) => {
    if (!activeSessionId || !rawText.trim()) return;
    setSavingBrief(true);
    try {
      const res = await api.parseBrief(activeSessionId, {
        raw_text: rawText,
        apply_to_state: true,
        overwrite_meta: false,
      });
      if (!res.ok) {
        notify(res.error || "未能提取到有效的作业要求");
        return;
      }
      setSessionState(res.state);
      await refreshSessions();
      notify(`已提取 ${(res.rubric_items || []).length} 项评分点与格式要求`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "提取作业要求失败");
    } finally {
      setSavingBrief(false);
    }
  };

  const handleRenameSession = async (sid: string, title: string) => {
    const trimmed = title.trim();
    if (!trimmed) return;
    try {
      const res = await api.renameSession(sid, trimmed);
      if (sid === activeSessionId) {
        setSessionState(res.state);
      }
      await refreshSessions();
      notify(`已重命名任务：${trimmed}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "重命名失败");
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
          clearActiveSession();
        }
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : "删除失败");
    }
  };

  const updateAssistantTurn = (turnId: string, updater: (t: ChatTurnItem) => ChatTurnItem) => {
    setMessages((prev) => prev.map((m) => (m.id === turnId ? updater(m) : m)));
  };

  const sendMessage = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || streaming) return;

    const backendReady = Boolean(
      modelSettings?.has_effective_backend ?? modelSettings?.has_effective_api_key
    );
    if (modelSettings && !backendReady) {
      if (textOverride) {
        setInput(text);
      }
      notify(
        health?.cli_backends_enabled
          ? "已将你选定的方案填入输入框，请先在「模型设置」中配置 API Key 或切换为本地官方 CLI"
          : "已将你选定的方案填入输入框，请先在「模型设置」中填入大模型 API Key 再发送"
      );
      setShowSettings(true);
      return;
    }

    const sid = activeSessionId;
    if (!sid) {
      notify("请先新建课程写作任务");
      return;
    }
    markSessionOnboarded(sid);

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

    const isUsingCli =
      modelSettings?.llm_provider === "codex_cli" ||
      modelSettings?.llm_provider === "antigravity_cli" ||
      modelSettings?.llm_provider === "doubao_cli";

    try {
      await streamChat(
        sid,
        isUsingCli
          ? { message: text }
          : { message: text, reasoning_effort: reasoningEffortRef.current },
        {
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

  const hasActiveSession = Boolean(activeSessionId);
  const inspectorVisible = hasActiveSession && showInspector;

  return (
    <div className="aurora-canvas relative h-screen w-screen overflow-hidden">
      {desktopWin.frameless && (
        <WindowControls
          maximized={desktopWin.maximized}
          onToggleMaximize={() => void desktopWin.toggleMaximize()}
          onResized={() => desktopWin.setMaximized(false)}
        />
      )}
      {user && (
        <div
          className={`cpw-workspace-shell relative flex h-full w-full overflow-hidden ${
            workspaceEntered ? "cpw-workspace-entered" : "cpw-workspace-staged"
          }`}
          onDragOver={(e) => {
            e.preventDefault();
            if (hasActiveSession) setDragOver(true);
          }}
          onDragLeave={(e) => {
            if (e.currentTarget === e.target) setDragOver(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            if (!hasActiveSession) {
              if (e.dataTransfer.files?.length) {
                notify("请先新建课程写作任务，再挂载课程资料");
              }
              return;
            }
            if (e.dataTransfer.files?.length) {
              void handleUploadFiles(e.dataTransfer.files);
            }
          }}
        >
          {/* Full-window drag-and-drop frosted overlay */}
          {dragOver && (
            <div className="pointer-events-none absolute inset-0 z-50 flex items-center justify-center bg-claude-100/60 backdrop-blur-md">
              <div className="glass-card flex flex-col items-center gap-3 rounded-3xl border-2 border-dashed border-claude-400 px-12 py-10">
                <UploadCloud className="h-10 w-10 text-claude-500" />
                <div className="text-base font-semibold text-stone-800">松开即可挂载课程资料</div>
                <div className="text-xs text-stone-500">支持 PPTX · PDF · DOCX · CSV · XLSX · 源码</div>
              </div>
            </div>
          )}

          {/* Toast Notification */}
          {toast && (
            <div className="glass-card fixed top-16 left-1/2 z-50 -translate-x-1/2 rounded-full border-claude-200 px-4 py-2 text-xs font-medium text-claude-800 shadow-lg">
              {toast}
            </div>
          )}

          {/* Left Sidebar */}
          <Sidebar
            user={user}
            desktopMode={Boolean(health?.desktop_mode)}
            modelSettings={modelSettings}
            availableModels={availableModels}
            cliQuotas={cliQuotas}
            loadingCliQuotas={loadingCliQuotas}
            onRefreshCliQuotas={(force) => void refreshCliQuotas(force)}
            onOpenCliQuota={() => {
              setSettingsInitialTab("cli");
              setShowSettings(true);
            }}
            sessions={sessions}
            activeSessionId={activeSessionId}
            creatingSession={creatingSession}
            files={files}
            uploading={uploading}
            onNewSession={(sc) => void createAndOpenSession(sc)}
            onSelectSession={(sid) => void loadSessionDetail(sid)}
            onRenameSession={(sid, title) => handleRenameSession(sid, title)}
            onDeleteSession={(sid) => void handleDeleteSession(sid)}
            onUploadFiles={(fl) => void handleUploadFiles(fl)}
            onOpenSettings={() => {
              setSettingsInitialTab(undefined);
              setShowSettings(true);
            }}
            onOpenProfile={() => {
              setSettingsInitialTab("profile");
              setShowSettings(true);
            }}
            academicMajor={academicProfile?.major || ""}
          />

      {/* In-App Model & API Settings + Academic Profile Modal */}
      <SettingsModal
        open={showSettings}
        initialSettings={modelSettings}
        initialTab={settingsInitialTab}
        cliQuotas={cliQuotas}
        loadingCliQuotas={loadingCliQuotas}
        onRefreshCliQuotas={refreshCliQuotas}
        onProfileUpdated={(prof) => setAcademicProfile(prof)}
        onNotify={(msg) => notify(msg)}
        onClose={() => {
          setShowSettings(false);
          setSettingsInitialTab(undefined);
        }}
        onSaved={(next) => {
          setModelSettings(next);
          if (next.has_effective_backend ?? next.has_effective_api_key) {
            void refreshAvailableModels(true);
          } else {
            setAvailableModels(null);
          }
          if (
            next.cli_backends_enabled &&
            (next.llm_provider === "codex_cli" ||
              next.llm_provider === "antigravity_cli" ||
              next.llm_provider === "doubao_cli") &&
            !cliQuotas
          ) {
            void refreshCliQuotas(false);
          }
          if (next.llm_provider === "codex_cli") {
            notify("已切换为本地 Codex CLI 模式，可以开始写作");
          } else if (next.llm_provider === "antigravity_cli") {
            notify("已切换为本地 Antigravity CLI 模式，可以开始写作");
          } else if (next.llm_provider === "doubao_cli") {
            notify("已切换为本地豆包 CLI 模式，可以开始写作");
          } else if (next.has_effective_backend ?? next.has_effective_api_key) {
            notify(`已保存模型配置（${next.llm_model}），可以开始正式写作`);
          } else {
            notify("模型配置已更新");
          }
        }}
      />

      {/* Center Workspace */}
      <main id="cpw-workspace-main" className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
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

        {/* Minimalist Top Bar */}
        <header
          className={`pywebview-drag-region relative z-20 flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-stone-200/80 bg-white/55 py-2 pl-5 backdrop-blur-md ${
            desktopWin.frameless ? (inspectorVisible ? "pr-[148px] xl:pr-5" : "pr-[148px]") : "pr-5"
          }`}
          onDoubleClick={(e) => {
            if (desktopWin.frameless && e.target === e.currentTarget) void desktopWin.toggleMaximize();
          }}
        >
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-sm font-semibold text-stone-800">
              {hasActiveSession
                ? sessionState?.project_meta.title ||
                  sessionState?.project_meta.course_name ||
                  "新课程写作任务"
                : "课程写作工作台"}
            </h2>
            {hasActiveSession && sessionState?.scenario && (
              <span className="shrink-0 whitespace-nowrap rounded-full bg-claude-100/80 px-2.5 py-0.5 text-[11px] font-medium text-claude-700">
                {SCENARIO_LABELS[sessionState.scenario]}
              </span>
            )}
            {hasActiveSession && sessionState?.project_meta.discipline && (
              <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-stone-100 px-2.5 py-0.5 text-[11px] font-medium text-stone-700 ring-1 ring-stone-200/90">
                <GraduationCap className="h-3 w-3 text-claude-600" />
                {DISCIPLINE_LABELS[sessionState.project_meta.discipline]}
              </span>
            )}
          </div>

          {hasActiveSession && (
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={() => setShowInspector((v) => !v)}
                className="shrink-0 rounded-xl p-2 text-stone-500 transition hover:bg-white/80 hover:text-claude-700"
                title="显示 / 隐藏右侧「写作进度与生成文件」面板"
              >
                {showInspector ? (
                  <PanelRightClose className="h-4 w-4" />
                ) : (
                  <PanelRightOpen className="h-4 w-4" />
                )}
              </button>
            </div>
          )}
        </header>

        {/* Compact 6-Stage Academic Workflow Progress Rail */}
        {hasActiveSession && (messages.length > 0 || sessionState?.scenario) && (() => {
          const activeIdx = WORKFLOW_STAGES.findIndex((s) => s.key === (sessionState?.stage || "intake"));
          const activeSpecialists = (sessionState?.loaded_skills || []).filter(
            (sk): sk is SpecialistSkillType => sk in SPECIALIST_SKILL_LABELS
          );
          return (
            <div className="flex shrink-0 items-center justify-between gap-3 overflow-x-auto border-b border-stone-200/70 bg-white/40 px-5 py-1.5 backdrop-blur-sm">
              <div className="flex items-center gap-1 text-[11px]">
                {WORKFLOW_STAGES.map((st, idx) => {
                  const done = activeIdx > idx;
                  const current = activeIdx === idx;
                  return (
                    <div key={st.key} className="flex items-center gap-1">
                      <span
                        className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 font-medium transition ${
                          current
                            ? "brand-gradient-bg text-white shadow-2xs"
                            : done
                              ? "bg-claude-50/90 text-claude-600"
                              : "text-stone-400"
                        }`}
                      >
                        {done && <Check className="h-2.5 w-2.5 text-teal-500" />}
                        {st.label}
                      </span>
                      {idx < WORKFLOW_STAGES.length - 1 && (
                        <span className="text-[10px] text-claude-200">→</span>
                      )}
                    </div>
                  );
                })}
              </div>

              {activeSpecialists.length > 0 && (
                <div className="hidden shrink-0 items-center gap-1.5 lg:flex">
                  {activeSpecialists.map((sk) => (
                    <span
                      key={sk}
                      className="whitespace-nowrap rounded-full bg-claude-50/85 px-2 py-0.5 text-[10px] font-medium text-claude-600 ring-1 ring-claude-200/70"
                    >
                      {SPECIALIST_SKILL_LABELS[sk]}
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })()}

        {/* Step-by-Step Pop-up Onboarding Tabs (only shown after user creates/selects a task) */}
        {sessionBootstrapped &&
          hasActiveSession &&
          Boolean(sessionState) &&
          messages.length === 0 &&
          !sessionState?.project_meta.onboarding_completed &&
          !onboardedSessionIds.has(activeSessionId) && (
            <SessionOnboardingModal
              step={onboardingStep}
              discipline={sessionState?.project_meta.discipline ?? pendingDiscipline}
              scenario={sessionState?.scenario ?? pendingScenario}
              selectedTaskTitle={selectedTaskTitle}
              files={files}
              uploading={uploading}
              textbookTitle={textbookTitle}
              textbookPublisher={textbookPublisher}
              searchingTextbooks={searchingTextbooks}
              textbookSearched={textbookSearched}
              textbookResults={textbookResults}
              importingTextbookId={importingTextbookId}
              importedTextbookIds={importedTextbookIds}
              assignmentBrief={sessionState?.assignment_brief}
              rubricItems={sessionState?.rubric_items}
              parsingBrief={parsingBrief}
              prefilledFromProfile={Boolean(
                academicProfile?.preferred_discipline &&
                  !sessionState?.project_meta.discipline_confirmed &&
                  sessionState?.project_meta.discipline === academicProfile.preferred_discipline
              )}
              onStepChange={(nextStep) => setOnboardingStep(nextStep)}
              onSelectDiscipline={(disc) => void handleOnboardingSelectDiscipline(disc)}
              onSelectStarterCard={handleSelectStarterCard}
              onTriggerFileUpload={() => composerFileRef.current?.click()}
              onUploadAndParseBrief={(opts) => void handleUploadAndParseBrief(opts)}
              onTextbookTitleChange={setTextbookTitle}
              onTextbookPublisherChange={setTextbookPublisher}
              onSearchTextbooks={() => void handleSearchTextbooks()}
              onImportTextbook={(book) => void handleImportTextbook(book)}
              onAttachUnfoundTextbook={() => {
                syncTextbookNoteIntoComposer(textbookTitle, textbookPublisher);
                void handleCompleteOnboarding();
                notify("已将教材书名与出版社带入对话输入框，进入对话窗后发送即可由 Agent 检索对齐");
              }}
              onComplete={() => void handleCompleteOnboarding()}
            />
          )}

        {!hasActiveSession ? (
          <div
            data-testid="empty-no-task-prompt"
            className="flex flex-1 flex-col items-center justify-center px-6 py-14 text-center"
          >
            {sessionBootstrapped ? (
              <div className="glass-card flex max-w-md flex-col items-center rounded-3xl border border-stone-200/85 px-8 py-10 shadow-sm">
                <div className="brand-gradient-bg mb-4 flex h-12 w-12 items-center justify-center rounded-2xl text-white shadow-sm shadow-claude-300/45">
                  <GraduationCap className="h-6 w-6" />
                </div>
                <h3 className="text-base font-semibold tracking-tight text-stone-900">
                  尚未新建课程写作任务
                </h3>
                <p className="mt-2 text-xs leading-relaxed text-stone-500">
                  请先新建一个课程写作任务；新建后将自动弹出科目选择、写作类型与课程资料选项卡。
                </p>
                <button
                  type="button"
                  data-testid="empty-create-task-btn"
                  disabled={creatingSession}
                  onClick={() => void createAndOpenSession()}
                  className="brand-gradient-bg mt-6 inline-flex items-center justify-center gap-1.5 rounded-xl px-5 py-2.5 text-xs font-semibold text-white shadow-sm shadow-claude-300/45 transition hover:opacity-95 disabled:opacity-50"
                >
                  {creatingSession ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Plus className="h-4 w-4" />
                  )}
                  新建课程写作任务
                </button>
              </div>
            ) : (
              <Loader2 className="h-5 w-5 animate-spin text-claude-400" />
            )}
          </div>
        ) : (
          <>
        {/* Scrollable Message Stream (Clean Chat Window — Previous 3 Onboarding Tabs Never Reappear Here) */}
        <div className="flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto flex min-h-full max-w-[780px] flex-col">
            {messages.length === 0 ? (
              <div
                data-testid="clean-chat-window-ready"
                className="my-auto flex flex-col items-center justify-center py-14 text-center"
              >
                <div className="brand-gradient-bg mb-3.5 flex h-11 w-11 items-center justify-center rounded-2xl text-white shadow-sm shadow-claude-300/45">
                  <Sparkles className="h-5 w-5" />
                </div>
                <h3 className="text-base font-semibold tracking-tight text-stone-800">
                  课程写作对话窗已就绪
                </h3>
                <p className="mt-1.5 max-w-md text-xs leading-relaxed text-stone-500">
                  在下方输入框补充课程名称、具体题目或字数要求并按 Enter 发送即可开始协作；如需补传课件、电子教材或{getScenarioTemplateLabel(sessionState?.scenario)}，随时拖入窗口或点击左下角回形针。
                </p>

                {modelSettings && !(modelSettings.has_effective_backend ?? modelSettings.has_effective_api_key) && (
                  <div className="mt-5">
                    <button
                      type="button"
                      onClick={() => setShowSettings(true)}
                      className="inline-flex items-center gap-2 rounded-full border border-claude-200/90 bg-white/90 px-4 py-2 text-xs font-medium text-claude-700 shadow-2xs transition hover:border-claude-300 hover:bg-claude-50/60"
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5 text-claude-500" />
                      {health?.cli_backends_enabled
                        ? "首次发消息前请配置大模型 API Key，或连接本机 Codex / Antigravity 官方 CLI"
                        : "首次发消息前请先配置你的大模型 API Key（支持 DeepSeek / 通义千问 / Kimi / OpenAI）"}
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-6">
                {messages.map((m, msgIdx) =>
                  m.role === "user" ? (
                    <div key={m.id} className="flex justify-end">
                      <div className="max-w-[82%] rounded-2xl rounded-br-md border border-stone-200/90 bg-[#f0eee6] px-4 py-3 text-sm leading-relaxed text-stone-900 shadow-2xs">
                        {m.content}
                      </div>
                    </div>
                  ) : (
                    <div key={m.id} className="space-y-1.5">
                      <div className="flex items-center gap-2 text-[11px] font-medium text-claude-500">
                        <span className="brand-gradient-bg inline-block h-2 w-2 rounded-full" />
                        <span>Course Paper Writer</span>
                        {m.streaming && (
                          <Loader2 className="h-3 w-3 animate-spin text-claude-400" />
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
                          <MarkdownView
                            content={m.content}
                            sessionId={activeSessionId}
                            isStreaming={Boolean(m.streaming)}
                            visualPickerDisabled={streaming}
                            visualPickerCollapsed={messages.slice(msgIdx + 1).some((next) => next.role === "user")}
                            onVisualPick={(text) => {
                              void sendMessage(text);
                            }}
                          />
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
        <div className="relative z-20 shrink-0 px-6 pb-3.5 pt-2">
          <CheckpointResumeBar
            run={resumableRun}
            pendingApprovalCount={pendingApprovalCount}
            onResume={async (runId) => {
              if (!activeSessionId) return;
              try {
                await api.resumeRun(activeSessionId, runId);
                setResumableRun(null);
                setPendingApprovalCount(0);
                void sendMessage("请基于上次断点继续执行未完成的步骤。");
              } catch {
                void sendMessage("请继续执行上次未完成的步骤。");
              }
            }}
          />
          <div className="mx-auto max-w-[780px]">
            {files.length > 0 && (
              <div className="mb-2 flex flex-wrap items-center gap-1.5 px-1">
                <span className="text-[10px] text-stone-400">快速引用：</span>
                {files.slice(0, 6).map((f) => (
                  <button
                    key={f.name}
                    type="button"
                    onClick={() => setInput((prev) => `${prev}${prev ? " " : ""}@${f.name} `)}
                    className="rounded-full border border-claude-200/70 bg-white/80 px-2.5 py-0.5 text-[11px] text-claude-700 transition hover:bg-claude-50"
                  >
                    @{f.name}
                  </button>
                ))}
              </div>
            )}

            <div className="glass-card rounded-2xl transition focus-within:border-claude-400/70 focus-within:ring-2 focus-within:ring-claude-200/60">
              <div className="px-3.5 pt-2.5 pb-1">
                <textarea
                  ref={composerTextareaRef}
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void sendMessage();
                    }
                  }}
                  placeholder="输入课程题目、教材书名+出版社或修改需求…（支持拖入课件/教材/要求模板）"
                  className="max-h-40 min-h-[36px] w-full resize-none bg-transparent py-1 text-sm leading-relaxed text-stone-800 placeholder:text-stone-400 focus:outline-none"
                />
              </div>

              {/* Codex-style bottom composer toolbar: attach + model selector on left, effort + send on right */}
              <div className="flex items-center justify-between gap-2 px-2 pb-2 pt-0.5">
                <div className="flex min-w-0 items-center gap-1">
                  <button
                    type="button"
                    title="上传课程课件、电子版教材或结课论文/课设/实验报告要求模板"
                    onClick={() => composerFileRef.current?.click()}
                    className="shrink-0 rounded-xl p-2 text-stone-400 transition hover:bg-stone-100/90 hover:text-claude-600"
                  >
                    <Paperclip className="h-4 w-4" />
                  </button>

                  {modelSettings &&
                    (modelSettings.has_effective_backend ?? modelSettings.has_effective_api_key) && (
                      <ComposerModelPicker
                        modelSettings={modelSettings}
                        modelsData={availableModels}
                        loading={loadingModels}
                        switching={switchingModel}
                        disabled={streaming}
                        onOpen={() => {
                          if (
                            !availableModels ||
                            availableModels.provider !== (modelSettings.llm_provider || "api")
                          ) {
                            void refreshAvailableModels(false);
                          }
                        }}
                        onRefresh={() => void refreshAvailableModels(true)}
                        onSelectModel={(mid) => void handleQuickSwitchModel(mid)}
                        onOpenSettings={() => {
                          setSettingsInitialTab(
                            modelSettings.llm_provider === "codex_cli" ||
                              modelSettings.llm_provider === "antigravity_cli" ||
                              modelSettings.llm_provider === "doubao_cli"
                              ? "cli"
                              : "api"
                          );
                          setShowSettings(true);
                        }}
                      />
                    )}
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  {modelSettings?.llm_provider !== "codex_cli" &&
                    modelSettings?.llm_provider !== "antigravity_cli" &&
                    modelSettings?.llm_provider !== "doubao_cli" &&
                    (modelSettings?.has_effective_backend ?? modelSettings?.has_effective_api_key) && (
                      <ReasoningEffortSlider
                        value={reasoningEffort}
                        disabled={streaming}
                        onChange={(v) => {
                          setReasoningEffort(v);
                          storeEffort(v);
                        }}
                      />
                    )}

                  {streaming ? (
                    <button
                      type="button"
                      onClick={() => abortRef.current?.abort()}
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-rose-500 text-white shadow-sm transition hover:bg-rose-600"
                      title="停止生成"
                    >
                      <Square className="h-3.5 w-3.5 fill-current" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={!input.trim()}
                      onClick={() => void sendMessage()}
                      className="brand-gradient-bg flex h-8 w-8 shrink-0 items-center justify-center rounded-xl text-white shadow-sm shadow-claude-300/50 transition hover:opacity-95 disabled:opacity-35"
                      title="发送"
                    >
                      <ArrowUp className="h-4 w-4" />
                    </button>
                  )}
                </div>
              </div>
            </div>

            {/* Codex-style Approval Mode Bar below Composer */}
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 px-1 text-[11px]">
              <div
                className="inline-flex items-center gap-1"
                role="radiogroup"
                aria-label="执行审批模式"
              >
                <span className="mr-0.5 inline-flex items-center gap-1 text-stone-400">
                  <ShieldCheck className="h-3.5 w-3.5 text-claude-500/85" />
                </span>
                {(
                  [
                    { mode: "strict", label: "逐步确认", hint: "每阶段操作前均暂停确认" },
                    { mode: "confirm", label: "平衡审批", hint: "大纲拍板与关键节点暂停确认" },
                    { mode: "auto", label: "自动模式", hint: "全流程自动推进，仅遇阻时暂停" },
                  ] as const
                ).map((item) => {
                  const active = approvalMode === item.mode;
                  return (
                    <button
                      key={item.mode}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      title={item.hint}
                      onClick={() => void handleModeChange(item.mode)}
                      className={`whitespace-nowrap rounded-lg px-2 py-0.5 font-medium transition ${
                        active
                          ? "bg-white/90 text-claude-700 ring-1 ring-claude-200/80 shadow-2xs"
                          : "text-stone-400 hover:bg-stone-100/85 hover:text-stone-700"
                      }`}
                    >
                      {item.label}
                    </button>
                  );
                })}
              </div>

              <span className="hidden truncate text-[10.5px] text-stone-400 sm:inline">
                {approvalMode === "strict"
                  ? "每阶段操作前均暂停确认"
                  : approvalMode === "auto"
                    ? "全流程自动推进，仅遇阻时暂停"
                    : "大纲拍板与关键节点暂停确认"}
              </span>
            </div>
          </div>
        </div>
          </>
        )}
      </main>

      {/* Right Collapsible Inspector (inline 3rd column on xl+, slide-over drawer on compact screens) */}
      {inspectorVisible && (
        <>
          <div
            className="fixed inset-0 z-30 bg-stone-900/15 backdrop-blur-[1px] xl:hidden"
            onClick={() => setShowInspector(false)}
          />
          <div className="fixed right-0 top-0 z-40 h-full shadow-2xl xl:static xl:z-auto xl:shadow-none">
            <InspectorPanel
              state={sessionState}
              artifacts={artifacts}
              onQuickPrompt={(p) => void sendMessage(p)}
              onCitationStyleChange={(style) => void handleCitationStyleChange(style)}
              onUpdateBrief={(payload) => handleUpdateBrief(payload)}
              onParseBriefText={(txt) => handleInspectorParseBriefText(txt)}
              onStateSync={(next) => setSessionState(next)}
              onNotify={(msg) => notify(msg)}
              savingBrief={savingBrief || parsingBrief}
              onClose={() => setShowInspector(false)}
              reserveTitleBar={desktopWin.frameless}
              onToggleMaximize={() => void desktopWin.toggleMaximize()}
            />
          </div>
        </>
      )}
        </div>
      )}

      {showLaunch && (
        <LaunchTransition
          ready={Boolean(user)}
          error={bootError}
          onRetry={() => void bootstrapWorkspace()}
          onExitStart={() => setWorkspaceEntered(true)}
          onComplete={() => setShowLaunch(false)}
        />
      )}
    </div>
  );
}
