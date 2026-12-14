import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  BookOpenText,
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  FileText,
  FlaskConical,
  GraduationCap,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Square,
  UploadCloud,
  X,
} from "lucide-react";
import { api, getStoredToken, setStoredToken, streamChat } from "./api";
import { ApprovalCard } from "./components/ApprovalCard";
import { ComposerModelPicker } from "./components/ComposerModelPicker";
import { ConfirmStepCard } from "./components/ConfirmStepCard";
import { InspectorPanel } from "./components/InspectorPanel";
import { LaunchTransition } from "./components/LaunchTransition";
import { MarkdownView } from "./components/MarkdownView";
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
  ApprovalMode,
  ArtifactItem,
  AuthUser,
  AvailableModelsResponse,
  ChatTurnItem,
  CitationStyleType,
  CLIQuotaInfo,
  DisciplineType,
  HealthInfo,
  ModelSettingsInfo,
  ScenarioType,
  SessionListItem,
  SessionState,
  SpecialistSkillType,
  ToolTraceItem,
  UploadedFileItem,
} from "./types";
import {
  CITATION_STYLE_LABELS,
  DISCIPLINE_LABELS,
  DISCIPLINE_OPTIONS,
  SCENARIO_LABELS,
  SPECIALIST_SKILL_LABELS,
  TOOL_LABELS,
  WORKFLOW_STAGES,
} from "./types";

function getScenarioTemplateLabel(scenario?: ScenarioType | null): string {
  switch (scenario) {
    case "term_paper":
      return "结课论文要求模板";
    case "course_design":
      return "课程设计要求模板";
    case "lab_report":
      return "实验报告要求模板";
    case "polish_and_defense":
      return "论文 / 课设 / 实验报告要求模板";
    default:
      return "结课论文 / 课设 / 实验报告要求模板";
  }
}

interface StarterCardSpec {
  id: string;
  scenario: ScenarioType;
  title: string;
  desc: string;
  prompt: string;
  icon: typeof BookOpenText;
  accent: string;
}

function getStarterCards(discipline: DisciplineType): StarterCardSpec[] {
  if (discipline === "humanities") {
    return [
      {
        id: "humanities_term_paper",
        scenario: "term_paper",
        title: "文史哲法专题论文",
        desc: "一手文本/史料精读卡 · 区分原述与分析 · 学术史脉络图与严谨思辨论证",
        prompt: "我想撰写一篇文史哲法课程专题论文，课程名称、选题方向与字数要求是：",
        icon: BookOpenText,
        accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
      },
      {
        id: "humanities_lit_review",
        scenario: "term_paper",
        title: "文献综述与学术史脉络",
        desc: "多篇论文精读拆解 · 按流派构建对比表 · 引文多源核验与术语账本锁定",
        prompt: "我想围绕课程议题撰写文献综述（请加载 literature_card），课程、议题与参考资料范围是：",
        icon: FlaskConical,
        accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
      },
      {
        id: "humanities_polish",
        scenario: "polish_and_defense",
        title: "反防御精修与课堂汇报 PPT",
        desc: "去空心抒情与 AI 套话 · 12 轴一致性对账 · 直出可编辑 16:9 答辩 PPT",
        prompt: "我想对文史哲法课程论文初稿进行润色精修并规划课堂展示 PPT，课程与具体修改要求是：",
        icon: Cpu,
        accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
      },
    ];
  }
  if (discipline === "econ_mgmt") {
    return [
      {
        id: "econ_term_paper",
        scenario: "term_paper",
        title: "经管实证 / 案例结课论文",
        desc: "课件理论锚定 · 三线回归表与稳健性检验 · 严守相关性与因果边界",
        prompt: "我想撰写一篇经管社科课程结课论文，课程名称、研究议题与实证/案例方向是：",
        icon: BookOpenText,
        accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
      },
      {
        id: "econ_data_report",
        scenario: "lab_report",
        title: "计量 / 问卷数据分析报告",
        desc: "先剖析样本量与缺失值 · 拦截误导图型 · Python 统计检验与规范可视化",
        prompt: "我有一份经管社科课程的实证/调研数据需要分析（请加载 data_viz_advisor），课程、数据情况与分析目标是：",
        icon: FlaskConical,
        accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
      },
      {
        id: "econ_course_design",
        scenario: "course_design",
        title: "商业建模 / 运筹评价课设",
        desc: "AHP/TOPSIS/博弈/优化多模型对比 · 灵敏度检验与可落地管理对策",
        prompt: "我正在做经管类综合评价/运筹决策课程设计（请加载 math_modeling），题目与具体要求是：",
        icon: Cpu,
        accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
      },
    ];
  }
  if (discipline === "science") {
    return [
      {
        id: "science_lab_report",
        scenario: "lab_report",
        title: "理化生实验与不确定度分析",
        desc: "先剖析数据与独立样本 n · Python A/B 类不确定度实算 · 方向性物理误差归因",
        prompt: "我想撰写一份理科实验报告（需数据处理与不确定度/误差分析），实验名称、原始数据与具体要求是：",
        icon: FlaskConical,
        accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
      },
      {
        id: "science_term_paper",
        scenario: "term_paper",
        title: "理科专题论文与数学建模",
        desc: "机理推导与符号表锁定 · 多面板证据链出图 · 灰度验证与 LaTeX 规范预检",
        prompt: "我想撰写一篇理科课程论文/数学建模报告，课程名称、题目与核心要求是：",
        icon: BookOpenText,
        accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
      },
      {
        id: "science_course_design",
        scenario: "course_design",
        title: "数值仿真与算法建模设计",
        desc: "12 类问题拆解 · 精确/启发式多模型决策矩阵 · 灵敏度检验与四轮终审",
        prompt: "我正在做理科数值仿真/数学建模大作业（请加载 math_modeling），题目、约束条件与求解要求是：",
        icon: Cpu,
        accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
      },
    ];
  }
  return [
    {
      id: "default_term_paper",
      scenario: "term_paper",
      title: "课程结课论文",
      desc: "学科分流先行 · 文献精读与字段交叉核验 · 反防御主线分章撰写与四轮终审",
      prompt: "我想撰写一篇课程结课论文，课程名称、选题方向与字数要求是：",
      icon: BookOpenText,
      accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
    },
    {
      id: "default_lab_report",
      scenario: "lab_report",
      title: "实验报告与误差分析",
      desc: "先剖析数据与样本量 n · 拦截错误图型 · Python 不确定度实算与多面板出图",
      prompt: "我想撰写一份实验报告，实验名称、原始数据（或已上传文件）与分析要求是：",
      icon: FlaskConical,
      accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
    },
    {
      id: "default_course_design",
      scenario: "course_design",
      title: "课程设计报告",
      desc: "源码/SQL 语义锚定 · 多方案选型对比 · 学术架构示意图与需求↔测试闭环",
      prompt: "我想撰写一份课程设计报告，课程名称、设计题目与技术/方案要求是：",
      icon: Cpu,
      accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
    },
  ];
}

const ALL_STARTER_PROMPTS = new Set<string>(
  (["", "humanities", "econ_mgmt", "science"] as DisciplineType[]).flatMap((d) =>
    getStarterCards(d).map((c) => c.prompt)
  )
);

const SPECIALIST_QUICK_ACTIONS: ReadonlyArray<{ label: string; prompt: string }> = [
  {
    label: "文献精读卡",
    prompt: "请加载 literature_card，对我上传的参考论文建立严格溯源的文献精读卡（含痛点、方法拆解、证据链矩阵与[分析]批判审视）。",
  },
  {
    label: "数据剖析 & 多面板绘图",
    prompt: "请加载 data_viz_advisor，先剖析我上传的实验数据表（样本量 n、分布与异常值），再推荐最合适的图型并用 Python 绘制带对齐标签和灰度检查的科研图。",
  },
  {
    label: "学术架构 / 机理示意图",
    prompt: "请加载 diagram_architect，基于我的源码/方法说明设计一张清晰克制的系统架构图或概念框架图（剔除无关工程脚手架，输出 Mermaid 或高清 SVG）。",
  },
  {
    label: "数学建模选型",
    prompt: "请加载 math_modeling，帮我拆解这道课程建模题的数学本质，并给出至少 2 个候选模型对比矩阵与适用边界：",
  },
  {
    label: "引文多源核验",
    prompt: "请加载 citation_verifier 并调用 verify_references，逐条核验以下参考文献的 DOI、作者顺序、年份与卷期页码：",
  },
  {
    label: "反防御去 AI 味",
    prompt: "请加载 anti_defensive_polish，按五层诊断重构以下初稿的主文叙事与讨论情态词，消除心虚表达与 AI 套话（不改真实数据）：",
  },
  {
    label: "盲审终审 & 答辩 PPT",
    prompt: "请加载 rubric_peer_review 与 polish_and_defense，执行四轮门禁与 12 轴一致性终审，并用 export_defense_pptx 生成可编辑答辩 PPT 与高频 Q&A。",
  },
];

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
  const [settingsInitialTab, setSettingsInitialTab] = useState<"api" | "cli" | undefined>(undefined);
  const [cliQuotas, setCliQuotas] = useState<
    Record<"codex_cli" | "antigravity_cli" | "doubao_cli", CLIQuotaInfo> | null
  >(null);
  const [loadingCliQuotas, setLoadingCliQuotas] = useState(false);
  const autoQuotaFetchedRef = useRef(false);
  const [showDisciplineMenu, setShowDisciplineMenu] = useState(false);
  const desktopWin = useDesktopWindow();
  const [reasoningEffort, setReasoningEffort] = useState<ReasoningEffort>(loadStoredEffort);
  const reasoningEffortRef = useRef<ReasoningEffort>(reasoningEffort);
  reasoningEffortRef.current = reasoningEffort;
  const [showInspector, setShowInspector] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1180 : true
  );

  const [input, setInput] = useState("");
  const [selectedStarterId, setSelectedStarterId] = useState("");
  const [selectedQuickActionLabel, setSelectedQuickActionLabel] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [toast, setToast] = useState("");

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const composerFileRef = useRef<HTMLInputElement | null>(null);
  const composerTextareaRef = useRef<HTMLTextAreaElement | null>(null);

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
    setSelectedStarterId("");
    setSelectedQuickActionLabel("");
  }, []);

  const loadSessionDetail = useCallback(async (sid: string) => {
    const detail = await api.getSession(sid);
    setActiveSessionId(sid);
    setSessionState(detail.state);
    setMessages(detail.messages.map((m) => ({ ...m })));
    setFiles(detail.files);
    setArtifacts(detail.artifacts);
    setApprovalMode(detail.approval_mode);
    setSelectedStarterId("");
    setSelectedQuickActionLabel("");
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
        const [list, settings] = await Promise.all([
          refreshSessions(),
          api.getSettings().catch(() => null),
        ]);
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

  const handleDisciplineChange = async (discipline: DisciplineType) => {
    setShowDisciplineMenu(false);
    setSelectedStarterId("");
    let sid = activeSessionId;
    if (!sid) {
      sid = await createAndOpenSession();
    }
    try {
      const res = await api.setDiscipline(sid, { discipline, confirmed: Boolean(discipline) });
      setSessionState(res.state);
      await refreshSessions();
      if (discipline) {
        notify(`已切换学科大类：${DISCIPLINE_LABELS[discipline]}，将自动适配写作范式与图表规范`);
      } else {
        notify("已重置为未指定学科，Agent 将在开写前主动向你确认");
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : "更新学科大类失败");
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

  const handleSelectStarterCard = async (card: StarterCardSpec) => {
    try {
      if (!activeSessionId) {
        await createAndOpenSession(card.scenario);
      } else {
        const res = await api.setScenario(activeSessionId, card.scenario);
        setSessionState(res.state);
        await refreshSessions();
      }
      setSelectedStarterId(card.id);
      setSelectedQuickActionLabel("");

      const trimmed = input.trim();
      const shouldFillTemplate = !trimmed || ALL_STARTER_PROMPTS.has(trimmed);
      if (shouldFillTemplate) {
        setInput(card.prompt);
        focusComposerEnd(card.prompt);
      } else {
        focusComposerEnd();
      }
      notify(
        `已选择「${card.title}」，建议上传课程课件、电子版教材（或填写书名+出版社）及${getScenarioTemplateLabel(card.scenario)}`
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : "切换写作模块失败");
    }
  };

  const handleCitationStyleChange = async (citationStyle: CitationStyleType) => {
    let sid = activeSessionId;
    if (!sid) {
      sid = await createAndOpenSession();
    }
    try {
      const res = await api.setCitationStyle(sid, citationStyle);
      setSessionState(res.state);
      notify(`已切换参考文献格式：${CITATION_STYLE_LABELS[citationStyle]}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "更新参考文献格式失败");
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
      notify(
        health?.cli_backends_enabled
          ? "请先在「模型设置」中配置 API Key 或切换为本地官方 CLI（Codex / Antigravity）"
          : "请先在「模型设置」中填入大模型 API Key 再开始写作"
      );
      setShowSettings(true);
      return;
    }

    let sid = activeSessionId;
    if (!sid) {
      sid = await createAndOpenSession();
    }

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
          />

      {/* In-App Model & API Settings Modal */}
      <SettingsModal
        open={showSettings}
        initialSettings={modelSettings}
        initialTab={settingsInitialTab}
        cliQuotas={cliQuotas}
        loadingCliQuotas={loadingCliQuotas}
        onRefreshCliQuotas={refreshCliQuotas}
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
      <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Minimalist Top Bar */}
        <header
          className={`pywebview-drag-region relative z-20 flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-stone-200/80 bg-white/55 py-2 pl-5 backdrop-blur-md ${
            desktopWin.frameless ? (showInspector ? "pr-[148px] xl:pr-5" : "pr-[148px]") : "pr-5"
          }`}
          onDoubleClick={(e) => {
            if (desktopWin.frameless && e.target === e.currentTarget) void desktopWin.toggleMaximize();
          }}
        >
          <div className="flex min-w-0 items-center gap-2">
            <h2 className="truncate text-sm font-semibold text-stone-800">
              {sessionState?.project_meta.title ||
                sessionState?.project_meta.course_name ||
                "新课程写作任务"}
            </h2>
            {sessionState?.scenario && (
              <span className="shrink-0 whitespace-nowrap rounded-full bg-claude-100/80 px-2.5 py-0.5 text-[11px] font-medium text-claude-700">
                {SCENARIO_LABELS[sessionState.scenario]}
              </span>
            )}
            <div className="relative shrink-0">
              <button
                type="button"
                onClick={() => setShowDisciplineMenu((v) => !v)}
                className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-medium transition ${
                  sessionState?.project_meta.discipline
                    ? "bg-stone-100 text-stone-700 ring-1 ring-stone-200/90 hover:bg-stone-200/70"
                    : "bg-white/80 text-stone-500 ring-1 ring-claude-200/70 hover:text-claude-700"
                }`}
                title="点击设置或切换当前课程所属学科大类"
              >
                <GraduationCap className="h-3 w-3" />
                {sessionState?.project_meta.discipline
                  ? DISCIPLINE_LABELS[sessionState.project_meta.discipline]
                  : "学科待定"}
                <ChevronDown className="h-2.5 w-2.5 opacity-70" />
              </button>
              {showDisciplineMenu && (
                <div className="glass-card absolute left-0 top-7 z-40 w-56 rounded-2xl border border-claude-200/90 p-1.5 shadow-xl">
                  <div className="px-2.5 py-1 text-[10px] font-medium text-stone-400">选择课程学科大类</div>
                  {DISCIPLINE_OPTIONS.map((opt) => {
                    const active = sessionState?.project_meta.discipline === opt.key;
                    return (
                      <button
                        key={opt.key}
                        type="button"
                        onClick={() => void handleDisciplineChange(opt.key)}
                        className={`flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-left text-xs transition ${
                          active
                            ? "bg-claude-50 font-semibold text-claude-700"
                            : "text-stone-700 hover:bg-stone-50"
                        }`}
                      >
                        <div>
                          <div>{opt.label}</div>
                          <div className="text-[10px] font-normal text-stone-400">{opt.hint}</div>
                        </div>
                        {active && <Check className="h-3.5 w-3.5 text-claude-600" />}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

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
        </header>

        {/* Compact 6-Stage Academic Workflow Progress Rail */}
        {(messages.length > 0 || sessionState?.scenario) && (() => {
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

        {/* Scrollable Message Stream */}
        <div className="flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-[780px]">
            {messages.length === 0 ? (
              <div className="py-10">
                <div className="mb-8 text-center">
                  <div className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-claude-200/80 bg-white/80 px-3.5 py-1 text-[11px] font-medium text-claude-600 shadow-2xs">
                    <Sparkles className="h-3.5 w-3.5 text-claude-500" />
                    学科分流先行 · 文献精读与数据剖析 · 出版级图表与架构图 · 可编辑答辩 PPT
                  </div>
                  <h1 className="text-2xl font-bold tracking-tight text-stone-900">
                    让每一篇
                    <span className="brand-gradient-text mx-1.5">结课论文、实验报告与课程设计</span>
                    更有章法
                  </h1>
                  <p className="mx-auto mt-2.5 max-w-lg text-xs leading-relaxed text-stone-500">
                    先选学科大类与写作任务，再按提示上传课程课件、电子版教材（或填写书名+出版社）及要求模板——从大纲拍板到四轮终审与答辩 PPT 全程可控。
                  </p>
                </div>

                {/* Pre-Creation Discipline Selector */}
                <div className="glass-card mb-5 rounded-2xl p-3.5">
                  <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 px-1">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-stone-700">
                      <GraduationCap className="h-3.5 w-3.5 text-claude-500" />
                      <span>开始创作前：确认你的课程学科大类</span>
                    </div>
                    <span className="text-[11px] text-stone-400">
                      {sessionState?.project_meta.discipline
                        ? `已锁定：${DISCIPLINE_LABELS[sessionState.project_meta.discipline]}（自动定制写作结构、图表与终审标准）`
                        : "不提前选择也可直接发消息，Agent 会在开写前向你提问确认"}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {DISCIPLINE_OPTIONS.map((opt) => {
                      const active = sessionState?.project_meta.discipline === opt.key;
                      return (
                        <button
                          key={opt.key}
                          type="button"
                          onClick={() => void handleDisciplineChange(active ? "" : opt.key)}
                          className={`flex min-w-[126px] flex-1 flex-col items-start rounded-xl px-3 py-2 text-left transition ${
                            active
                              ? "brand-gradient-bg text-white shadow-sm shadow-claude-300/40"
                              : "border border-stone-200/85 bg-white/80 text-stone-700 hover:border-claude-300 hover:bg-claude-50/50"
                          }`}
                        >
                          <div className="flex w-full items-center justify-between gap-1 text-xs font-semibold">
                            <span className="whitespace-nowrap">{opt.label}</span>
                            {active && <Check className="h-3 w-3 shrink-0" />}
                          </div>
                          <span
                            className={`mt-0.5 whitespace-nowrap text-[10px] ${
                              active ? "text-white/85" : "text-stone-400"
                            }`}
                          >
                            {opt.hint}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="grid gap-3.5 sm:grid-cols-3">
                  {getStarterCards(sessionState?.project_meta.discipline || "").map((card) => {
                    const Icon = card.icon;
                    const active = selectedStarterId
                      ? selectedStarterId === card.id
                      : sessionState?.scenario === card.scenario;
                    return (
                      <button
                        key={card.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => void handleSelectStarterCard(card)}
                        className={`glass-card group flex flex-col items-start rounded-2xl p-4 text-left transition hover:-translate-y-0.5 hover:shadow-md ${
                          active
                            ? "border-claude-400/90 bg-claude-50/45 ring-2 ring-claude-300/60"
                            : "hover:border-claude-300/80"
                        }`}
                      >
                        <div className="mb-3 flex w-full items-center justify-between gap-2">
                          <div
                            className={`inline-flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br ring-1 ${card.accent}`}
                          >
                            <Icon className="h-4 w-4" />
                          </div>
                          {active && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-claude-100/90 px-2 py-0.5 text-[10px] font-semibold text-claude-700">
                              <Check className="h-2.5 w-2.5" />
                              已选
                            </span>
                          )}
                        </div>
                        <div className="text-sm font-semibold text-stone-800 group-hover:text-claude-700">
                          {card.title}
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-stone-500">{card.desc}</p>
                      </button>
                    );
                  })}
                </div>

                {(() => {
                  const starterCards = getStarterCards(sessionState?.project_meta.discipline || "");
                  const activeStarter = selectedStarterId
                    ? starterCards.find((c) => c.id === selectedStarterId)
                    : sessionState?.scenario
                      ? starterCards.find((c) => c.scenario === sessionState.scenario)
                      : undefined;
                  const chosenTaskTitle =
                    activeStarter?.title ||
                    selectedQuickActionLabel ||
                    (sessionState?.scenario ? SCENARIO_LABELS[sessionState.scenario] : "");
                  if (!chosenTaskTitle) return null;

                  const templateLabel = getScenarioTemplateLabel(
                    activeStarter?.scenario ?? sessionState?.scenario
                  );
                  const appendTextbookHint = () => {
                    const snippet = "参考教材：《书名》（出版社）";
                    setInput((prev) => {
                      if (prev.includes("参考教材：")) return prev;
                      const next = prev.trim() ? `${prev.trimEnd()}\n${snippet}` : snippet;
                      focusComposerEnd(next);
                      return next;
                    });
                  };

                  return (
                    <div
                      data-testid="material-upload-guide"
                      className="glass-card mt-4 rounded-2xl border-claude-200/90 bg-gradient-to-br from-claude-50/65 via-white/90 to-amber-50/45 p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex h-6 w-6 items-center justify-center rounded-lg bg-claude-100 text-claude-700">
                            <UploadCloud className="h-3.5 w-3.5" />
                          </span>
                          <span className="text-xs font-semibold text-stone-800">
                            已选「{chosenTaskTitle}」· 建议先上传 3 类核心课程资料
                          </span>
                          {files.length > 0 && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700 ring-1 ring-emerald-200/80">
                              <Check className="h-2.5 w-2.5" />
                              已上传 {files.length} 份
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={appendTextbookHint}
                            className="rounded-lg border border-stone-200/90 bg-white/90 px-2.5 py-1 text-[11px] font-medium text-stone-600 transition hover:border-claude-300 hover:text-claude-700"
                          >
                            填写教材书名+出版社
                          </button>
                          <button
                            type="button"
                            disabled={uploading}
                            onClick={() => composerFileRef.current?.click()}
                            className="brand-gradient-bg inline-flex items-center gap-1 rounded-lg px-3 py-1 text-[11px] font-medium text-white shadow-xs transition hover:opacity-95 disabled:opacity-50"
                          >
                            <Paperclip className="h-3 w-3" />
                            {uploading ? "上传中…" : "一键上传资料"}
                          </button>
                        </div>
                      </div>

                      <div className="mt-3 grid gap-2 sm:grid-cols-3">
                        <div className="rounded-xl border border-stone-200/80 bg-white/85 px-3 py-2">
                          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-stone-800">
                            <FileText className="h-3.5 w-3.5 text-claude-500" />
                            <span>1. 课程课件</span>
                          </div>
                          <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
                            老师授课 PPT / PDF 讲义，用于对齐课程核心概念与术语口径。
                          </p>
                        </div>
                        <div className="rounded-xl border border-stone-200/80 bg-white/85 px-3 py-2">
                          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-stone-800">
                            <BookOpenText className="h-3.5 w-3.5 text-amber-600" />
                            <span>2. 电子版教材 / 书名+出版社</span>
                          </div>
                          <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
                            上传电子教材 PDF，或直接在输入框写明教材「书名 + 出版社」。
                          </p>
                        </div>
                        <div className="rounded-xl border border-stone-200/80 bg-white/85 px-3 py-2">
                          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-stone-800">
                            <GraduationCap className="h-3.5 w-3.5 text-claude-600" />
                            <span>3. {templateLabel}</span>
                          </div>
                          <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
                            任务书、评分细则（Rubric）或学院 Word / LaTeX 格式模板。
                          </p>
                        </div>
                      </div>

                      <p className="mt-2.5 text-[11px] text-stone-500">
                        支持直接将文件拖入窗口或点击左下角回形针上传；手头暂缺部分资料也可直接发送，Agent 会按通用学术规范继续并在需要时提醒补齐。
                      </p>
                    </div>
                  );
                })()}

                <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                  {SPECIALIST_QUICK_ACTIONS.map((act) => (
                    <button
                      key={act.label}
                      type="button"
                      onClick={() => {
                        setSelectedStarterId("");
                        setSelectedQuickActionLabel(act.label);
                        setInput(act.prompt);
                        focusComposerEnd(act.prompt);
                      }}
                      className="rounded-full border border-claude-200/80 bg-white/80 px-3.5 py-1.5 text-[11px] font-medium text-stone-600 shadow-2xs transition hover:border-claude-300 hover:bg-stone-100/75 hover:text-claude-700"
                    >
                      {act.label}
                    </button>
                  ))}
                </div>

                {modelSettings && !(modelSettings.has_effective_backend ?? modelSettings.has_effective_api_key) && (
                  <div className="mt-6 text-center">
                    <button
                      type="button"
                      onClick={() => setShowSettings(true)}
                      className="inline-flex items-center gap-2 rounded-full border border-claude-200/90 bg-white/90 px-4 py-2 text-xs font-medium text-claude-700 shadow-2xs transition hover:border-claude-300 hover:bg-claude-50/60"
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5 text-claude-500" />
                      {health?.cli_backends_enabled
                        ? "首次使用请配置大模型 API Key，或直接连接本机 Codex / Antigravity 官方 CLI"
                        : "首次使用请先配置你的大模型 API Key（支持 DeepSeek / 通义千问 / Kimi / OpenAI）"}
                    </button>
                  </div>
                )}

                <div className="mt-7 flex items-center justify-center">
                  <a
                    href="https://github.com/yyue050928-ux"
                    target="_blank"
                    rel="noopener noreferrer"
                    title="访问开源作者 GitHub 主页 (https://github.com/yyue050928-ux)"
                    className="inline-flex items-center gap-1.5 rounded-full border border-claude-200/75 bg-white/75 px-3.5 py-1 text-[11px] text-stone-500 shadow-2xs backdrop-blur-sm transition hover:border-claude-300 hover:bg-stone-100/75 hover:text-claude-700"
                  >
                    <svg viewBox="0 0 16 16" fill="currentColor" className="h-3.5 w-3.5 shrink-0 text-stone-600" aria-hidden="true">
                      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
                    </svg>
                    <span>GitHub 认证作者</span>
                    <span className="font-semibold text-claude-700">@yyue050928-ux</span>
                  </a>
                </div>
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
      </main>

      {/* Right Collapsible Inspector (inline 3rd column on xl+, slide-over drawer on compact screens) */}
      {showInspector && (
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
