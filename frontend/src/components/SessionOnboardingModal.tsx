import { useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpenText,
  Check,
  ChevronDown,
  ChevronUp,
  Compass,
  Cpu,
  Download,
  ExternalLink,
  FileText,
  FlaskConical,
  GraduationCap,
  HeartPulse,
  Landmark,
  Loader2,
  Paperclip,
  Search,
  Sparkles,
  Target,
  UploadCloud,
  Wand2,
} from "lucide-react";
import type {
  AssignmentBrief,
  DisciplineType,
  RubricItem,
  ScenarioType,
  TextbookCandidate,
  UploadedFileItem,
} from "../types";
import {
  DISCIPLINE_LABELS,
  SCENARIO_LABELS,
} from "../types";

export type OnboardingStep = 1 | 2 | 3;

export interface StarterCardSpec {
  id: string;
  scenario: ScenarioType;
  title: string;
  desc: string;
  prompt: string;
  icon: typeof BookOpenText;
  accent: string;
}

export function getScenarioTemplateLabel(scenario?: ScenarioType | null): string {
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

export function getStarterCards(discipline: DisciplineType): StarterCardSpec[] {
  if (discipline === "humanities") {
    return [
      {
        id: "humanities_term_paper",
        scenario: "term_paper",
        title: "文史哲法专题结课论文",
        desc: "一手文本/史料精读卡 · 区分原述与分析 · 学术史脉络与严谨思辨论证",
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
        id: "humanities_case_design",
        scenario: "course_design",
        title: "田野调研 / 法案案例研习报告",
        desc: "一手访谈或判例要件拆解 · 规范概念关系图 · 正反学说交锋与边界检视",
        prompt: "我想撰写一份人文法政课程调研/案例研习报告，课程名称、案例材料与作业要求是：",
        icon: Compass,
        accent: "from-teal-600/15 to-emerald-500/10 text-teal-800 ring-teal-200/80",
      },
      {
        id: "humanities_polish",
        scenario: "polish_and_defense",
        title: "反防御精修与课堂汇报 PPT",
        desc: "去空心抒情与 AI 套话 · 12 轴一致性对账 · 直出可编辑 16:9 答辩 PPT",
        prompt: "我想对文史哲法课程论文初稿进行润色精修并规划课堂展示 PPT，课程与具体修改要求是：",
        icon: Sparkles,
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
        accent: "from-teal-600/15 to-emerald-500/10 text-teal-800 ring-teal-200/80",
      },
      {
        id: "econ_polish",
        scenario: "polish_and_defense",
        title: "初稿去 AI 味精修与答辩 PPT",
        desc: "消除口号式对策与心虚套话 · 四轮盲审对账 · 生成可编辑汇报 PPT",
        prompt: "我想对经管社科课程论文/报告初稿进行深度润色并生成课堂汇报 PPT，具体要求是：",
        icon: Sparkles,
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
        title: "理科专题论文与理论综述",
        desc: "机理推导与符号表锁定 · 多面板证据链出图 · 灰度验证与 LaTeX 规范预检",
        prompt: "我想撰写一篇理科课程结课论文，课程名称、题目与核心理论要求是：",
        icon: BookOpenText,
        accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
      },
      {
        id: "science_course_design",
        scenario: "course_design",
        title: "数值仿真与数学建模设计",
        desc: "12 类问题拆解 · 精确/启发式多模型决策矩阵 · 灵敏度检验与四轮终审",
        prompt: "我正在做理科数值仿真/数学建模大作业（请加载 math_modeling），题目、约束条件与求解要求是：",
        icon: Cpu,
        accent: "from-teal-600/15 to-emerald-500/10 text-teal-800 ring-teal-200/80",
      },
      {
        id: "science_polish",
        scenario: "polish_and_defense",
        title: "符号图表终审与答辩 PPT",
        desc: "有效数字与量纲一致性核查 · 反防御精修 · 生成可编辑答辩 PPT",
        prompt: "我想对理科论文/实验报告初稿做终审润色并生成答辩 PPT，具体要求是：",
        icon: Sparkles,
        accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
      },
    ];
  }
  if (discipline === "engineering") {
    return [
      {
        id: "eng_course_design",
        scenario: "course_design",
        title: "系统 / 硬件课程设计报告",
        desc: "源码/SQL/电路语义锚定 · 多方案技术选型表 · 学术架构图与需求↔测试闭环",
        prompt: "我想撰写一份工科课程设计报告，课程名称、设计题目与技术/方案要求是：",
        icon: Cpu,
        accent: "from-teal-600/15 to-emerald-500/10 text-teal-800 ring-teal-200/80",
      },
      {
        id: "eng_lab_report",
        scenario: "lab_report",
        title: "工科实验报告与性能评测",
        desc: "实测数据剖析与基准对比图 · 消融/压测曲线 · 真实排错复盘与误差归因",
        prompt: "我想撰写一份工科实验报告，实验名称、原始测试数据（或已上传文件）与分析要求是：",
        icon: FlaskConical,
        accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
      },
      {
        id: "eng_term_paper",
        scenario: "term_paper",
        title: "工科课程结课论文 / 技术综述",
        desc: "前沿文献精读与字段交叉核验 · 算法/架构演进对比 · 反防御主线分章撰写",
        prompt: "我想撰写一篇工科课程结课论文，课程名称、选题方向与字数要求是：",
        icon: BookOpenText,
        accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
      },
      {
        id: "eng_polish",
        scenario: "polish_and_defense",
        title: "初稿精修终审与答辩 PPT",
        desc: "剔除水词与虚假脑补指标 · 12 轴一致性对账 · 生成可编辑 16:9 答辩 PPT",
        prompt: "我想对工科课设/论文初稿进行审校精修并生成答辩汇报 PPT，具体要求是：",
        icon: Sparkles,
        accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
      },
    ];
  }
  return [
    {
      id: "default_term_paper",
      scenario: "term_paper",
      title: "课程结课论文",
      desc: "学科分流适配 · 文献精读与字段交叉核验 · 反防御主线分章撰写与四轮终审",
      prompt: "我想撰写一篇课程结课论文，课程名称、选题方向与字数要求是：",
      icon: BookOpenText,
      accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
    },
    {
      id: "default_lab_report",
      scenario: "lab_report",
      title: "实验报告与数据分析",
      desc: "先剖析数据与样本量 n · 拦截错误图型 · Python 统计/误差实算与多面板出图",
      prompt: "我想撰写一份实验报告，实验名称、原始数据（或已上传文件）与分析要求是：",
      icon: FlaskConical,
      accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
    },
    {
      id: "default_course_design",
      scenario: "course_design",
      title: "课程设计 / 综合大作业",
      desc: "方案选型对比 · 概念框架与系统示意图 · 证据链与需求↔验证逐条闭环",
      prompt: "我想撰写一份课程设计/综合大作业报告，课程名称、题目与具体要求是：",
      icon: Cpu,
      accent: "from-teal-600/15 to-emerald-500/10 text-teal-800 ring-teal-200/80",
    },
    {
      id: "default_polish",
      scenario: "polish_and_defense",
      title: "初稿润色终审与答辩 PPT",
      desc: "反防御去 AI 味精修 · 四轮盲审门禁核查 · 一键生成可编辑答辩汇报 PPT",
      prompt: "我想对课程论文/报告初稿进行润色终审并生成答辩 PPT，具体要求是：",
      icon: Sparkles,
      accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
    },
  ];
}

export const ALL_STARTER_PROMPTS = new Set<string>(
  (["", "engineering", "science", "econ_mgmt", "humanities", "medical_interdisciplinary"] as DisciplineType[]).flatMap(
    (d) => getStarterCards(d).map((c) => c.prompt)
  )
);

const DISCIPLINE_POPUP_CARDS: ReadonlyArray<{
  key: Exclude<DisciplineType, "">;
  label: string;
  majors: string;
  paradigm: string;
  icon: typeof Cpu;
  accent: string;
}> = [
  {
    key: "engineering",
    label: "工科",
    majors: "计算机 · 电子信息 · 机械 · 自动化 · 土木化工",
    paradigm: "架构/时序示意图 · 技术选型对比 · 性能压测与需求闭环",
    icon: Cpu,
    accent: "from-claude-500/15 to-amber-500/10 text-claude-700 ring-claude-200/80",
  },
  {
    key: "science",
    label: "理科",
    majors: "数学 · 物理 · 化学 · 生物 · 统计学 · 地球科学",
    paradigm: "公式推导与量纲锁定 · A/B 类不确定度 · 多面板科研图",
    icon: FlaskConical,
    accent: "from-amber-600/15 to-orange-500/10 text-amber-800 ring-amber-200/80",
  },
  {
    key: "econ_mgmt",
    label: "经管社科",
    majors: "经济 · 金融 · 管理 · 会计 · 社会学 · 心理学",
    paradigm: "理论模型假设 · 三线回归/稳健性表 · 严守相关与因果边界",
    icon: Landmark,
    accent: "from-teal-600/15 to-emerald-500/10 text-teal-800 ring-teal-200/80",
  },
  {
    key: "humanities",
    label: "文史哲法",
    majors: "文学 · 历史 · 哲学 · 法学 · 思政 · 新闻与艺术",
    paradigm: "一手史料/法条细读 · 学术史流派交锋 · 严禁硬凑无关统计图",
    icon: BookOpenText,
    accent: "from-claude-500/15 to-orange-500/10 text-claude-700 ring-claude-200/80",
  },
  {
    key: "medical_interdisciplinary",
    label: "医农交叉 / 通识",
    majors: "医学 · 农学 · 生命交叉 · 公共卫生 · 大学通识课",
    paradigm: "跨学科术语锁定 · 样本伦理与数据边界 · 多维综合证据链",
    icon: HeartPulse,
    accent: "from-rose-500/15 to-amber-500/10 text-rose-700 ring-rose-200/80",
  },
];

interface SessionOnboardingModalProps {
  step: OnboardingStep;
  discipline: DisciplineType;
  scenario: ScenarioType | null;
  selectedTaskTitle: string;
  files: UploadedFileItem[];
  uploading: boolean;
  textbookTitle: string;
  textbookPublisher: string;
  searchingTextbooks: boolean;
  textbookSearched: boolean;
  textbookResults: TextbookCandidate[];
  importingTextbookId: string;
  importedTextbookIds: string[];
  assignmentBrief?: AssignmentBrief | null;
  rubricItems?: RubricItem[];
  parsingBrief?: boolean;
  prefilledFromProfile?: boolean;
  onStepChange: (step: OnboardingStep) => void;
  onSelectDiscipline: (discipline: DisciplineType) => void;
  onSelectStarterCard: (card: StarterCardSpec) => void;
  onTriggerFileUpload: () => void;
  onUploadAndParseBrief?: (opts: {
    files?: File[];
    rawText?: string;
    useExistingFiles?: boolean;
  }) => void;
  onTextbookTitleChange: (val: string) => void;
  onTextbookPublisherChange: (val: string) => void;
  onSearchTextbooks: () => void;
  onImportTextbook: (book: TextbookCandidate) => void;
  onAttachUnfoundTextbook: () => void;
  onComplete: () => void;
}

export function SessionOnboardingModal({
  step,
  discipline,
  scenario,
  selectedTaskTitle,
  files,
  uploading,
  textbookTitle,
  textbookPublisher,
  searchingTextbooks,
  textbookSearched,
  textbookResults,
  importingTextbookId,
  importedTextbookIds,
  assignmentBrief,
  rubricItems = [],
  parsingBrief = false,
  prefilledFromProfile = false,
  onStepChange,
  onSelectDiscipline,
  onSelectStarterCard,
  onTriggerFileUpload,
  onUploadAndParseBrief,
  onTextbookTitleChange,
  onTextbookPublisherChange,
  onSearchTextbooks,
  onImportTextbook,
  onAttachUnfoundTextbook,
  onComplete,
}: SessionOnboardingModalProps) {
  const textbookTitleInputRef = useRef<HTMLInputElement | null>(null);
  const briefFileInputRef = useRef<HTMLInputElement | null>(null);
  const [fastLaneOpen, setFastLaneOpen] = useState(false);
  const [briefFiles, setBriefFiles] = useState<File[]>([]);
  const [briefRawText, setBriefRawText] = useState("");

  const hasParsedContract =
    rubricItems.length > 0 ||
    Boolean(
      assignmentBrief &&
        (assignmentBrief.task_summary ||
          assignmentBrief.deadline ||
          assignmentBrief.format_constraints.min_words ||
          assignmentBrief.format_constraints.max_words ||
          assignmentBrief.format_constraints.min_references)
    );

  const disciplineBadge = discipline ? DISCIPLINE_LABELS[discipline] : "通用学科";
  const effectiveTaskTitle =
    selectedTaskTitle || (scenario ? SCENARIO_LABELS[scenario] : "课程写作任务");
  const templateLabel = getScenarioTemplateLabel(scenario);

  const focusTextbookFinder = () => {
    textbookTitleInputRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    textbookTitleInputRef.current?.focus();
  };

  return (
    <div
      data-testid="session-onboarding-modal"
      className="cpw-popup-backdrop absolute inset-0 z-30 flex items-center justify-center overflow-y-auto bg-stone-900/22 p-4 backdrop-blur-[4px] sm:p-6"
    >
      <div
        key={`onboarding-step-${step}`}
        data-testid={`onboarding-step-${step}`}
        className="cpw-popup-card glass-card relative my-auto flex max-h-full w-full max-w-[720px] flex-col overflow-hidden rounded-3xl border border-claude-200/90 bg-white/95 shadow-2xl"
      >
        {/* Top Step Progress Tab Strip */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-stone-200/80 bg-gradient-to-r from-claude-50/80 via-white/90 to-amber-50/55 px-5 py-3.5">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <button
              type="button"
              onClick={() => onStepChange(1)}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 font-semibold transition ${
                step === 1
                  ? "brand-gradient-bg text-white shadow-xs"
                  : "bg-claude-100/75 text-claude-800 hover:bg-claude-100"
              }`}
            >
              {step > 1 ? <Check className="h-3 w-3 text-teal-600" /> : <span>1</span>}
              <span>{step > 1 ? `科目：${disciplineBadge}` : "选择科目"}</span>
            </button>

            <span className="text-xs text-stone-300">→</span>

            <button
              type="button"
              disabled={step < 2}
              onClick={() => {
                if (step >= 2) onStepChange(2);
              }}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 font-semibold transition ${
                step === 2
                  ? "brand-gradient-bg text-white shadow-xs"
                  : step > 2
                    ? "bg-claude-100/75 text-claude-800 hover:bg-claude-100"
                    : "bg-stone-100 text-stone-400"
              }`}
            >
              {step > 2 ? <Check className="h-3 w-3 text-teal-600" /> : <span>2</span>}
              <span>{step > 2 ? `任务：${effectiveTaskTitle}` : "要做什么"}</span>
            </button>

            <span className="text-xs text-stone-300">→</span>

            <span
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 font-semibold transition ${
                step === 3
                  ? "brand-gradient-bg text-white shadow-xs"
                  : "bg-stone-100 text-stone-400"
              }`}
            >
              <span>3</span>
              <span>填写课程资料</span>
            </span>
          </div>

          <span className="text-[11px] font-medium text-stone-400">
            步骤 {step} / 3
          </span>
        </div>

        {/* Step 1: Select Subject / Discipline */}
        {step === 1 && (
          <div className="overflow-y-auto p-5 sm:p-6">
            <div className="mb-4">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-claude-50 px-2.5 py-0.5 text-[11px] font-medium text-claude-700 ring-1 ring-claude-200/80">
                <GraduationCap className="h-3.5 w-3.5 text-claude-500" />
                学科分流先行
              </div>
              <h3 className="mt-2 text-lg font-bold tracking-tight text-stone-900">
                第一步：选择你的课程所属科目
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-stone-500">
                点击科目后将自动弹出该学科对应的写作任务选项卡，并为你匹配专属论证结构、图表规范与终审门禁。
              </p>
            </div>

            {/* Optional Fast-Lane: Parse Assignment Brief Document / Screenshot / Text */}
            {onUploadAndParseBrief && (
              <div
                data-testid="brief-fast-lane"
                className="mb-4 overflow-hidden rounded-2xl border border-claude-200/90 bg-gradient-to-r from-claude-50/70 via-amber-50/45 to-white"
              >
                <input
                  ref={briefFileInputRef}
                  type="file"
                  multiple
                  accept=".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg,.webp,.bmp"
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.length) {
                      setBriefFiles(Array.from(e.target.files));
                      e.target.value = "";
                    }
                  }}
                />
                <button
                  type="button"
                  onClick={() => setFastLaneOpen((v) => !v)}
                  className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left transition hover:bg-claude-50/60"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="brand-gradient-bg inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-white shadow-2xs">
                      <Wand2 className="h-3.5 w-3.5" />
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-stone-800">
                        <span>手头有任务书、评分标准或群通知截图？一键解析预填</span>
                        <span className="rounded-full bg-amber-100/90 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
                          省时快车道
                        </span>
                      </div>
                      <p className="truncate text-[11px] text-stone-500">
                        自动识别学科、写作类型、字数/文献要求与评分标准（支持 PDF / Word / 截图 / 文本）
                      </p>
                    </div>
                  </div>
                  {fastLaneOpen ? (
                    <ChevronUp className="h-4 w-4 shrink-0 text-stone-400" />
                  ) : (
                    <ChevronDown className="h-4 w-4 shrink-0 text-stone-400" />
                  )}
                </button>

                {fastLaneOpen && (
                  <div className="space-y-2.5 border-t border-claude-200/60 bg-white/85 px-3.5 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={parsingBrief}
                        onClick={() => briefFileInputRef.current?.click()}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-claude-200 bg-claude-50/65 px-3 py-1.5 text-xs font-medium text-claude-700 transition hover:bg-claude-100/75 disabled:opacity-50"
                      >
                        <Paperclip className="h-3.5 w-3.5" />
                        选择任务书文档或要求截图
                      </button>
                      {briefFiles.length > 0 ? (
                        <div className="flex flex-wrap items-center gap-1 text-[11px] text-emerald-700">
                          {briefFiles.map((bf) => (
                            <span
                              key={bf.name}
                              className="max-w-[180px] truncate rounded-md bg-emerald-50 px-2 py-0.5 font-medium ring-1 ring-emerald-200/80"
                            >
                              {bf.name}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-[11px] text-stone-400">
                          支持 PDF · DOCX · PPTX · PNG/JPG 截图
                        </span>
                      )}
                    </div>

                    <textarea
                      rows={3}
                      value={briefRawText}
                      onChange={(e) => setBriefRawText(e.target.value)}
                      placeholder="也可直接在此粘贴老师在微信群/教务系统发布的课程作业要求、字数规定与评分细则…"
                      className="w-full resize-none rounded-xl border border-stone-200/90 bg-white px-3 py-2 text-xs leading-relaxed text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
                    />

                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] text-stone-400">
                        提取结果可在右侧「作业要求与评分点」中随时核对或修改
                      </span>
                      <button
                        type="button"
                        disabled={parsingBrief || (briefFiles.length === 0 && !briefRawText.trim())}
                        onClick={() =>
                          onUploadAndParseBrief({
                            files: briefFiles,
                            rawText: briefRawText.trim(),
                          })
                        }
                        className="brand-gradient-bg inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-semibold text-white shadow-2xs transition hover:opacity-95 disabled:opacity-45"
                      >
                        {parsingBrief ? (
                          <>
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            正在提取作业要求…
                          </>
                        ) : (
                          <>
                            <Wand2 className="h-3.5 w-3.5" />
                            一键解析并自动填写
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {prefilledFromProfile && discipline && (
              <div
                data-testid="onboarding-profile-prefill-banner"
                className="mb-3 flex items-center justify-between gap-2 rounded-2xl border border-teal-200/80 bg-teal-50/75 px-3.5 py-2 text-xs text-teal-800"
              >
                <span>
                  已根据「我的写作档案」为你预选 <strong>{DISCIPLINE_LABELS[discipline]}</strong>，直接点击高亮卡片即可确认进入下一步，或随时改选其他学科。
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {DISCIPLINE_POPUP_CARDS.map((item) => {
                const Icon = item.icon;
                const active = discipline === item.key;
                return (
                  <button
                    key={item.key}
                    type="button"
                    data-testid={`discipline-card-${item.key}`}
                    onClick={() => onSelectDiscipline(item.key)}
                    className={`group flex items-start gap-3 rounded-2xl border p-3.5 text-left transition hover:-translate-y-0.5 hover:shadow-md ${
                      active
                        ? "border-claude-400 bg-claude-50/55 ring-2 ring-claude-300/60"
                        : "border-stone-200/85 bg-white hover:border-claude-300"
                    }`}
                  >
                    <div
                      className={`mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br ring-1 ${item.accent}`}
                    >
                      <Icon className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-bold text-stone-800 group-hover:text-claude-700">
                          {item.label}
                        </span>
                        <ArrowRight className="h-3.5 w-3.5 shrink-0 text-stone-300 transition group-hover:translate-x-0.5 group-hover:text-claude-500" />
                      </div>
                      <div className="mt-0.5 text-[11px] font-medium text-stone-500">
                        {item.majors}
                      </div>
                      <div className="mt-1 text-[11px] leading-relaxed text-stone-400">
                        {item.paradigm}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="mt-4 flex items-center justify-between gap-2 border-t border-stone-200/70 pt-3.5">
              <span className="text-[11px] text-stone-400">
                跨专业或不确定学科归属？可暂不指定，开写前由 Agent 自动识别确认。
              </span>
              <button
                type="button"
                data-testid="skip-discipline-btn"
                onClick={() => onSelectDiscipline("")}
                className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-xl border border-stone-200/90 bg-stone-50/80 px-3 py-1.5 text-xs font-medium text-stone-600 transition hover:border-claude-300 hover:bg-white hover:text-claude-700"
              >
                暂不指定科目，下一步
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

        {/* Step 2: Select What To Do */}
        {step === 2 && (
          <div className="overflow-y-auto p-5 sm:p-6">
            <div className="mb-4">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-claude-50 px-2.5 py-0.5 text-[11px] font-medium text-claude-700 ring-1 ring-claude-200/80">
                <Sparkles className="h-3.5 w-3.5 text-claude-500" />
                当前科目：{disciplineBadge}
              </div>
              <h3 className="mt-2 text-lg font-bold tracking-tight text-stone-900">
                第二步：选择本次课程要做什么
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-stone-500">
                点击下方任务卡片后将立即弹出课程资料准备选项卡，并自动加载对应学术写作流程。
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {getStarterCards(discipline).map((card) => {
                const Icon = card.icon;
                const active = selectedTaskTitle === card.title;
                return (
                  <button
                    key={card.id}
                    type="button"
                    data-testid={`task-card-${card.id}`}
                    onClick={() => onSelectStarterCard(card)}
                    className={`group flex flex-col items-start rounded-2xl border p-4 text-left transition hover:-translate-y-0.5 hover:shadow-md ${
                      active
                        ? "border-claude-400 bg-claude-50/55 ring-2 ring-claude-300/60"
                        : "border-stone-200/85 bg-white hover:border-claude-300"
                    }`}
                  >
                    <div className="mb-2.5 flex w-full items-center justify-between gap-2">
                      <div
                        className={`inline-flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br ring-1 ${card.accent}`}
                      >
                        <Icon className="h-4 w-4" />
                      </div>
                      <ArrowRight className="h-3.5 w-3.5 text-stone-300 transition group-hover:translate-x-0.5 group-hover:text-claude-500" />
                    </div>
                    <div className="text-sm font-bold text-stone-800 group-hover:text-claude-700">
                      {card.title}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-stone-500">{card.desc}</p>
                  </button>
                );
              })}
            </div>

            <div className="mt-4 flex items-center justify-between border-t border-stone-200/70 pt-3.5">
              <button
                type="button"
                onClick={() => onStepChange(1)}
                className="inline-flex items-center gap-1.5 rounded-xl px-2.5 py-1.5 text-xs font-medium text-stone-500 transition hover:bg-stone-100 hover:text-stone-800"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                返回重选科目
              </button>
              <span className="text-[11px] text-stone-400">点击任意一项即可进入下一步</span>
            </div>
          </div>
        )}

        {/* Step 3: Upload / Search Course Materials */}
        {step === 3 && (
          <div data-testid="material-upload-guide" className="flex min-h-0 flex-1 flex-col">
            <div className="min-h-0 flex-1 overflow-y-auto p-5 pb-3 sm:p-6 sm:pb-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="inline-flex items-center gap-1.5 rounded-full bg-claude-50 px-2.5 py-0.5 text-[11px] font-medium text-claude-700 ring-1 ring-claude-200/80">
                  <UploadCloud className="h-3.5 w-3.5 text-claude-500" />
                  {disciplineBadge} · {effectiveTaskTitle}
                </div>
                <h3 className="mt-2 text-lg font-bold tracking-tight text-stone-900">
                  第三步：填写或上传课程参考资料
                </h3>
                <p className="mt-0.5 text-xs leading-relaxed text-stone-500">
                  上传课件与要求模板，或填写教材「书名 + 出版社」联网查找导入电子教材；完成后即可进入纯净对话窗。
                </p>
              </div>

              <button
                type="button"
                disabled={uploading}
                onClick={onTriggerFileUpload}
                className="brand-gradient-bg inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:opacity-95 disabled:opacity-50"
              >
                <Paperclip className="h-3.5 w-3.5" />
                {uploading ? "正在上传…" : "上传本地文件"}
              </button>
            </div>

            {/* 3 Material Category Cards */}
            <div className="mt-3.5 grid grid-cols-1 gap-2 lg:grid-cols-3">
              <button
                type="button"
                onClick={onTriggerFileUpload}
                className="group rounded-xl border border-stone-200/85 bg-stone-50/55 px-3 py-2.5 text-left transition hover:border-claude-300 hover:bg-white"
              >
                <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-stone-800">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5 shrink-0 text-claude-500" />
                    <span className="truncate">1. 课程课件</span>
                  </span>
                  <span className="shrink-0 whitespace-nowrap text-[10px] font-normal text-claude-600">
                    上传
                  </span>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
                  授课 PPT / PDF 讲义，对齐课程核心概念与术语口径。
                </p>
              </button>

              <button
                type="button"
                onClick={focusTextbookFinder}
                className="group rounded-xl border border-amber-200/90 bg-amber-50/35 px-3 py-2.5 text-left transition hover:border-amber-400 hover:bg-white"
              >
                <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-stone-800">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <BookOpenText className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                    <span className="truncate">2. 电子版教材</span>
                  </span>
                  <span className="shrink-0 whitespace-nowrap text-[10px] font-normal text-amber-700">
                    搜书/上传
                  </span>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
                  可传本地教材 PDF，或在下方填书名+出版社联网查找导入。
                </p>
              </button>

              <button
                type="button"
                onClick={onTriggerFileUpload}
                className="group rounded-xl border border-stone-200/85 bg-stone-50/55 px-3 py-2.5 text-left transition hover:border-claude-300 hover:bg-white"
              >
                <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-stone-800">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <GraduationCap className="h-3.5 w-3.5 shrink-0 text-claude-600" />
                    <span className="truncate">3. {templateLabel}</span>
                  </span>
                  <span className="shrink-0 whitespace-nowrap text-[10px] font-normal text-claude-600">
                    上传
                  </span>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-stone-500">
                  任务书、评分细则（Rubric）或学院 Word / LaTeX 模板。
                </p>
              </button>
            </div>

            {/* Online Textbook E-Book Finder */}
            <div
              data-testid="textbook-ebook-finder"
              className="mt-3 overflow-hidden rounded-2xl border border-amber-200/85 bg-gradient-to-br from-amber-50/40 via-white to-claude-50/30 p-3.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold text-stone-800">
                  <Search className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                  <span>在线查找并导入电子教材（填写书名 + 出版社）</span>
                </div>
                <span className="text-[10px] text-stone-400">
                  支持中国大陆与外文教材（微信读书 / 豆瓣读书 / OpenAlex OA / CrossRef）
                </span>
              </div>

              <div className="mt-2 grid grid-cols-1 gap-2 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)_auto]">
                <input
                  ref={textbookTitleInputRef}
                  type="text"
                  value={textbookTitle}
                  onChange={(e) => onTextbookTitleChange(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      onSearchTextbooks();
                    }
                  }}
                  placeholder="教材书名（如：计算机网络 第8版 / 高等数学）"
                  aria-label="教材书名"
                  className="min-w-0 w-full rounded-lg border border-stone-200/90 bg-white px-3 py-1.5 text-xs text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
                />
                <input
                  type="text"
                  value={textbookPublisher}
                  onChange={(e) => onTextbookPublisherChange(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      onSearchTextbooks();
                    }
                  }}
                  placeholder="出版社（如：电子工业出版社 / 高等教育出版社）"
                  aria-label="教材出版社"
                  className="min-w-0 w-full rounded-lg border border-stone-200/90 bg-white px-3 py-1.5 text-xs text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
                />
                <button
                  type="button"
                  disabled={searchingTextbooks}
                  onClick={onSearchTextbooks}
                  className="inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg bg-stone-900 px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-claude-700 disabled:opacity-55"
                >
                  {searchingTextbooks ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      正在搜书…
                    </>
                  ) : (
                    <>
                      <Search className="h-3.5 w-3.5" />
                      查找电子书籍
                    </>
                  )}
                </button>
              </div>

              {textbookResults.length > 0 && (
                <div className="mt-2.5 max-h-40 space-y-1.5 overflow-y-auto pr-1">
                  {textbookResults.map((book) => {
                    const isImported = importedTextbookIds.includes(book.id);
                    const isImporting = importingTextbookId === book.id;
                    const previewHref = book.pdf_url || book.reader_url;
                    return (
                      <div
                        key={book.id}
                        className={`flex flex-col justify-between gap-2 rounded-xl border px-3 py-2 sm:flex-row sm:items-center ${
                          isImported
                            ? "border-emerald-300/85 bg-emerald-50/55"
                            : "border-stone-200/85 bg-white/90 hover:border-claude-200"
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="truncate text-xs font-semibold text-stone-800">
                              《{book.title}》
                            </span>
                            {book.ebook_status === "oa_pdf" ? (
                              <span className="whitespace-nowrap rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-medium text-emerald-800">
                                含开放电子书 PDF
                              </span>
                            ) : book.ebook_status === "online_reader" ? (
                              <span className="whitespace-nowrap rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-800">
                                含在线电子书
                              </span>
                            ) : (
                              <span className="whitespace-nowrap rounded-full bg-stone-200/80 px-2 py-0.5 text-[10px] font-medium text-stone-600">
                                权威书目与提纲
                              </span>
                            )}
                            {book.toc && (
                              <span className="whitespace-nowrap rounded-full bg-teal-50 px-2 py-0.5 text-[10px] font-medium text-teal-700 ring-1 ring-teal-200/80">
                                含全书章节目录
                              </span>
                            )}
                            {book.source && (
                              <span className="whitespace-nowrap text-[10px] text-stone-400">
                                {book.source}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-stone-500">
                            {book.authors.length > 0 && (
                              <span>作者：{book.authors.slice(0, 3).join("、")}</span>
                            )}
                            {book.publisher && <span>出版社：{book.publisher}</span>}
                            {book.year && <span>{book.year} 年</span>}
                            {book.isbn && <span>ISBN {book.isbn}</span>}
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          {previewHref && (
                            <a
                              href={previewHref}
                              target="_blank"
                              rel="noreferrer"
                              title="在新标签页查看在线电子书或书目源页面"
                              className="inline-flex items-center gap-1 whitespace-nowrap rounded-lg border border-stone-200 bg-white px-2 py-1 text-[11px] text-stone-600 transition hover:border-claude-300 hover:text-claude-700"
                            >
                              <ExternalLink className="h-3 w-3" />
                              在线查看
                            </a>
                          )}
                          <button
                            type="button"
                            disabled={isImported || Boolean(importingTextbookId)}
                            onClick={() => onImportTextbook(book)}
                            className={`inline-flex items-center gap-1 whitespace-nowrap rounded-lg px-2.5 py-1 text-[11px] font-medium transition ${
                              isImported
                                ? "bg-emerald-600 text-white"
                                : "brand-gradient-bg text-white shadow-2xs hover:opacity-95 disabled:opacity-50"
                            }`}
                          >
                            {isImporting ? (
                              <>
                                <Loader2 className="h-3 w-3 animate-spin" />
                                导入中…
                              </>
                            ) : isImported ? (
                              <>
                                <Check className="h-3 w-3" />
                                已导入资料库
                              </>
                            ) : (
                              <>
                                <Download className="h-3 w-3" />
                                导入教材
                              </>
                            )}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {textbookSearched && textbookResults.length === 0 && !searchingTextbooks && (
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-stone-200/80 bg-stone-50/70 px-3 py-2 text-[11px] text-stone-600">
                  <span>公开电子书库暂未命中同名书籍（可能为校内自编讲义）。</span>
                  <button
                    type="button"
                    onClick={onAttachUnfoundTextbook}
                    className="font-medium text-claude-700 underline hover:text-claude-800"
                  >
                    将书名+出版社带入对话交由 Agent 核验
                  </button>
                </div>
              )}
            </div>

            {/* Uploaded / Imported Files Readiness Strip */}
            {files.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200/90 bg-emerald-50/65 px-3 py-2 text-[11px] text-emerald-800">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Check className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  <span className="font-semibold">已就绪 {files.length} 份资料：</span>
                  {files.slice(0, 5).map((f) => (
                    <span
                      key={f.name}
                      className="max-w-[180px] truncate rounded-md bg-white/90 px-2 py-0.5 text-[10.5px] font-medium text-stone-700 ring-1 ring-emerald-200/80"
                    >
                      {f.name}
                    </span>
                  ))}
                  {files.length > 5 && (
                    <span className="text-[10.5px] text-emerald-700">等 {files.length} 份</span>
                  )}
                </div>

                {onUploadAndParseBrief && (
                  <button
                    type="button"
                    disabled={parsingBrief}
                    onClick={() => onUploadAndParseBrief({ useExistingFiles: true })}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-white px-2.5 py-1 text-[11px] font-semibold text-claude-700 ring-1 ring-claude-200/90 transition hover:bg-claude-50 disabled:opacity-50"
                  >
                    {parsingBrief ? (
                      <>
                        <Loader2 className="h-3 w-3 animate-spin" />
                        解析中…
                      </>
                    ) : (
                      <>
                        <Wand2 className="h-3 w-3 text-claude-500" />
                        {hasParsedContract ? "重新提取作业要求" : "从已传资料提取作业要求"}
                      </>
                    )}
                  </button>
                )}
              </div>
            )}

            {/* Extracted Assignment Brief & Rubric Contract Preview */}
            {hasParsedContract && (
              <div
                data-testid="onboarding-brief-summary"
                className="mt-3 rounded-2xl border border-claude-200/85 bg-claude-50/45 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <div className="flex items-center gap-1.5 font-semibold text-stone-800">
                    <Target className="h-3.5 w-3.5 text-claude-600" />
                    <span>已提取作业要求与评分点</span>
                  </div>
                  <span className="text-[10.5px] text-stone-400">
                    进入对话后可在右侧栏随时修改
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                  {(assignmentBrief?.format_constraints.min_words ||
                    assignmentBrief?.format_constraints.max_words) && (
                    <span className="rounded-full bg-white px-2.5 py-0.5 font-medium text-stone-700 ring-1 ring-stone-200/90">
                      字数：
                      {assignmentBrief.format_constraints.min_words &&
                      assignmentBrief.format_constraints.max_words
                        ? `${assignmentBrief.format_constraints.min_words}–${assignmentBrief.format_constraints.max_words} 字`
                        : assignmentBrief.format_constraints.min_words
                          ? `≥${assignmentBrief.format_constraints.min_words} 字`
                          : `≤${assignmentBrief.format_constraints.max_words} 字`}
                    </span>
                  )}
                  {assignmentBrief?.format_constraints.min_references && (
                    <span className="rounded-full bg-white px-2.5 py-0.5 font-medium text-stone-700 ring-1 ring-stone-200/90">
                      参考文献 ≥{assignmentBrief.format_constraints.min_references} 篇
                    </span>
                  )}
                  {assignmentBrief?.deadline && (
                    <span className="rounded-full bg-amber-50 px-2.5 py-0.5 font-medium text-amber-800 ring-1 ring-amber-200/80">
                      截止：{assignmentBrief.deadline}
                    </span>
                  )}
                </div>

                {rubricItems.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {rubricItems.slice(0, 6).map((r, idx) => (
                      <span
                        key={`${r.rubric_id || idx}_${r.criterion}`}
                        className="inline-flex items-center gap-1 rounded-lg bg-white/90 px-2 py-1 text-[11px] text-stone-700 ring-1 ring-claude-200/75"
                      >
                        <span className="font-mono text-[10px] font-semibold text-claude-600">
                          {r.rubric_id || `R${idx + 1}`}
                        </span>
                        <span className="max-w-[180px] truncate">{r.criterion}</span>
                        {r.weight && (
                          <span className="text-[10px] font-semibold text-amber-700">{r.weight}</span>
                        )}
                      </span>
                    ))}
                    {rubricItems.length > 6 && (
                      <span className="self-center text-[10.5px] text-stone-500">
                        等共 {rubricItems.length} 项评分点
                      </span>
                    )}
                  </div>
                )}
              </div>
            )}

            </div>

            {/* Step 3 Sticky Footer: Enter Chat Window */}
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-stone-200/80 bg-white/95 px-5 py-3.5 sm:px-6">
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => onStepChange(2)}
                  className="inline-flex items-center gap-1.5 rounded-xl px-2.5 py-1.5 text-xs font-medium text-stone-500 transition hover:bg-stone-100 hover:text-stone-800"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  上一步
                </button>
                <span className="hidden text-[11px] text-stone-400 sm:inline">
                  支持拖拽文件入窗；进入对话后也可在左下角回形针随时补传
                </span>
              </div>

              <button
                type="button"
                data-testid="onboarding-enter-chat"
                onClick={onComplete}
                className="brand-gradient-bg inline-flex items-center gap-1.5 whitespace-nowrap rounded-xl px-4 py-2 text-xs font-semibold text-white shadow-sm shadow-claude-300/50 transition hover:opacity-95"
              >
                <span>
                  {files.length > 0 ? "资料准备完成，进入对话窗" : "进入对话窗"}
                </span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
