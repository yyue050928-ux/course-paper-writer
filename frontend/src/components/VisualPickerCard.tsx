import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  Check,
  CheckCircle2,
  Expand,
  Layers,
  Palette,
  Send,
  Sparkles,
  Wand2,
  X,
} from "lucide-react";

export interface PalettePreset {
  id: string;
  label: string;
  colors: string[];
  description: string;
  badge?: string;
  category?: "journal" | "diagram";
}

export interface StyleOption {
  id: string;
  label: string;
  description: string;
  tag?: string;
  category?: "diagram" | "journal";
  preview?: string;
  recommended?: boolean;
}

export interface ChartTypeOption {
  id: string;
  label: string;
  description: string;
  tag?: string;
  category?: "data" | "diagram";
  preview?: string;
  recommended?: boolean;
}

export interface VisualPickerSpec {
  title?: string;
  figure_name?: string;
  figure_label?: string;
  summary?: string;
  ai_recommendation?: {
    chart_type?: string;
    chart_type_id?: string;
    style?: string;
    style_id?: string;
    palette?: string;
    palette_id?: string;
    reason?: string;
  };
  chart_types?: ChartTypeOption[];
  styles?: StyleOption[];
  palettes?: Array<{
    id: string;
    label?: string;
    colors?: string[];
    description?: string;
    recommended?: boolean;
  }>;
  allow_custom_input?: boolean;
}

export const ACADEMIC_PALETTE_PRESETS: Record<string, PalettePreset> = {
  academic_blue_violet: {
    id: "academic_blue_violet",
    label: "冰川蓝紫清雅",
    colors: ["#3B82F6", "#7C3AED", "#EC4899", "#0EA5E9", "#14B8A6", "#6366F1"],
    description: "现代学术清爽色调，适合概念架构、时间线与计算机/工科报告",
    badge: "现代清爽",
    category: "diagram",
  },
  okabe_ito: {
    id: "okabe_ito",
    label: "Okabe-Ito 色盲经典",
    colors: ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"],
    description: "国际顶刊公认色盲安全色板，多组数据对比辨识度最高",
    badge: "色盲安全",
    category: "journal",
  },
  nature_npg: {
    id: "nature_npg",
    label: "Nature NPG 顶刊冷暖",
    colors: ["#E64B35", "#4DBBD5", "#00A087", "#3C5488", "#F39B7F", "#8491B4"],
    description: "冷暖对比克制且具视觉焦点，适合实验对照、消融与生医/理工图表",
    badge: "顶刊冷暖",
    category: "journal",
  },
  muted_morandi: {
    id: "muted_morandi",
    label: "低饱和莫兰迪",
    colors: ["#4E79A7", "#F28E2B", "#59A14F", "#B07AA1", "#76B7B2", "#E15759"],
    description: "柔和沉稳耐看，适合经管社科、多系列趋势图与长篇课程论文",
    badge: "柔和耐看",
    category: "journal",
  },
  science_aaas: {
    id: "science_aaas",
    label: "Science AAAS 沉稳",
    colors: ["#3B4992", "#EE0000", "#008B45", "#631879", "#008280", "#BB0021"],
    description: "庄重经典科研配色，对比鲜明，适合正式答辩与硬核性能基准",
    badge: "经典沉稳",
    category: "journal",
  },
  grayscale_print: {
    id: "grayscale_print",
    label: "黑白打印高对比",
    colors: ["#111111", "#525252", "#878787", "#BDBDBD", "#333333", "#737373"],
    description: "纯灰度高对比与线型双编码，纸质黑白打印零失真",
    badge: "黑白打印",
    category: "journal",
  },
  p2_cool_research: {
    id: "p2_cool_research",
    label: "P2 柔彩清研",
    colors: ["#B3E5FC", "#C5CAE9", "#B2DFDB", "#D1C4E9", "#1565C0", "#3949AB"],
    description: "清透冷色柔彩卡片系，适合现代柔彩空气风、Token 流与系统机制图",
    badge: "柔彩空气",
    category: "diagram",
  },
  p1_warm_ml: {
    id: "p1_warm_ml",
    label: "P1 柔彩暖学",
    colors: ["#FFD0D0", "#BBDEFB", "#FFF3C4", "#E1BEE7", "#C8E6C9", "#A93636"],
    description: "温和活泼的教学/演示配色，适合课程汇报 PPT 与概念拆解示意图",
    badge: "温和汇报",
    category: "diagram",
  },
  i1_illustrated_zones: {
    id: "i1_illustrated_zones",
    label: "I1 语义分区色系",
    colors: ["#EDF4FB", "#F3FBF0", "#FBE3D6", "#F5ECF5", "#DBF3FE", "#FBF1D1"],
    description: "顶会多模块浅底深框语义色区，输入/骨干/核心/评估角色一目了然",
    badge: "语义分区",
    category: "diagram",
  },
  blue_monochrome: {
    id: "blue_monochrome",
    label: "极简深蓝单色",
    colors: ["#1B3A5C", "#2E6B9E", "#42A5F5", "#5BA0D0", "#90CAF9", "#8EAEC4"],
    description: "单色相明度层级递进，适合模块细节解剖与极简科技感框图",
    badge: "单色层级",
    category: "diagram",
  },
  purple_green: {
    id: "purple_green",
    label: "紫绿消融对比",
    colors: ["#6A1B9A", "#2E7D32", "#AB47BC", "#66BB6A", "#7B1FA2", "#4A148C"],
    description: "高辨识双主色体系，适合 Baseline vs Ours 与双分支消融对照",
    badge: "消融对照",
    category: "journal",
  },
  teal_amber: {
    id: "teal_amber",
    label: "顶会青琥珀",
    colors: ["#00897B", "#FFB300", "#26A69A", "#37474F", "#607D8B", "#ECEFF1"],
    description: "ICLR / NeurIPS 现代极客质感，琥珀色聚焦核心创新亮点",
    badge: "顶会质感",
    category: "diagram",
  },
  navy_coral: {
    id: "navy_coral",
    label: "期刊藏蓝珊瑚",
    colors: ["#1A3A5C", "#E05A47", "#5B7890", "#D97757", "#334155", "#F5ECD7"],
    description: "沉稳藏蓝配暖珊瑚强调，兼顾传统学术庄重与主结论突出",
    badge: "稳重聚焦",
    category: "journal",
  },
  forest_gold: {
    id: "forest_gold",
    label: "自然森绿鎏金",
    colors: ["#2E7D32", "#C49A00", "#4E8D36", "#6D8B6F", "#33691E", "#F9F6EE"],
    description: "自然科学与生态/农林/材料方向常用克制配色，金色作关键高亮",
    badge: "自然学科",
    category: "journal",
  },
};

export const DEFAULT_STYLE_OPTIONS: StyleOption[] = [
  // 示意图 / 框架视觉风格（源自 fig-draw 完整 6 大风格目录）
  {
    id: "pastel_airy",
    label: "现代柔彩空气风",
    tag: "pastel-airy-ui",
    category: "diagram",
    preview: "/visual-previews/styles/pastel_airy.webp",
    description: "白底柔彩卡片、轻阴影与充裕留白，适合机制框架图、流程图与答辩 PPT",
  },
  {
    id: "modern_technical",
    label: "现代前沿技术框线风",
    tag: "classic-technical",
    category: "diagram",
    preview: "/visual-previews/styles/modern_technical.webp",
    description: "彩色张量条、注意力矩阵与正交细线，适合顶会网络拓扑与精确架构图",
  },
  {
    id: "illustrated_modular",
    label: "编辑手绘模块风",
    tag: "illustrated-modular",
    category: "diagram",
    preview: "/visual-previews/styles/illustrated_modular.webp",
    description: "非对称柔彩区、无边框微场景与深靛蓝墨线，适合智能体与科研叙事全景图",
  },
  {
    id: "semantic_zones",
    label: "有色语义分区图示风",
    tag: "semantic-zones",
    category: "diagram",
    preview: "/visual-previews/styles/semantic_zones.webp",
    description: "浅色柔彩填底搭配同色深描边，清晰划分多阶段语义子模块",
  },
  {
    id: "contrast_ablation",
    label: "对比消融实验风",
    tag: "contrast-ablation",
    category: "diagram",
    preview: "/visual-previews/styles/contrast_ablation.webp",
    description: "左右分栏结构化对照，突出 Baseline 与本文方法的关键差异曲线",
  },
  {
    id: "dual_fidelity_loop",
    label: "双保真度引导闭环风",
    tag: "dual-fidelity-loop",
    category: "diagram",
    preview: "/visual-previews/styles/dual_fidelity_loop.webp",
    description: "上下双容器冷暖配对与判定闭环，适合迭代优化、门禁审核与反馈控制图",
  },
  // 科研数据 / 期刊排版风格（源自 scipilot-figure-skill 完整 6 大期刊规范）
  {
    id: "course",
    label: "课程论文清爽风",
    tag: "course",
    category: "journal",
    preview: "/visual-previews/styles/course.webp",
    description: "无衬线清晰中文排版、适中字号与轻网格，Word 嵌入与屏幕阅读皆宜",
  },
  {
    id: "zh_core",
    label: "中文核心期刊风",
    tag: "zh_core",
    category: "journal",
    preview: "/visual-previews/styles/zh_core.webp",
    description: "宋体中文 + Times New Roman 数字混排，四边细框严谨传统学术质感",
  },
  {
    id: "nature",
    label: "Nature 顶刊极简风",
    tag: "nature",
    category: "journal",
    preview: "/visual-previews/styles/nature.webp",
    description: "去顶右轴框与冗余网格、细线轻刻度、小写加粗 a/b 子图标，突出主结论",
  },
  {
    id: "science",
    label: "Science 顶刊紧凑风",
    tag: "science",
    category: "journal",
    preview: "/visual-previews/styles/science.webp",
    description: "紧凑高信息密度构图、大写加粗 A/B 子图标，适合高密度实验结果拼版",
  },
  {
    id: "ieee",
    label: "IEEE 工程框线风",
    tag: "ieee",
    category: "journal",
    preview: "/visual-previews/styles/ieee.webp",
    description: "Times 衬线字体、四边闭合实线框与线型/标记冗余编码，黑白打印清晰",
  },
  {
    id: "elsevier",
    label: "Elsevier 期刊标准风",
    tag: "elsevier",
    category: "journal",
    preview: "/visual-previews/styles/elsevier.webp",
    description: "90/190mm 标准栏宽、(A)/(B) 标注与柔和网格，适合理工与生医实证报告",
  },
];

export const DEFAULT_CHART_TYPE_OPTIONS: ChartTypeOption[] = [
  // 科研定量数据图（10 大 Nature Chart Atlas 标准图谱）
  {
    id: "bar_chart",
    label: "柱状图 / 分组误差柱",
    tag: "Bar",
    category: "data",
    preview: "/visual-previews/charts/bar_chart.webp",
    description: "组间指标均值对比（支持误差棒、显著性星号与原始散点叠加）",
  },
  {
    id: "line_trend",
    label: "折线趋势图 / 置信带",
    tag: "Line",
    category: "data",
    preview: "/visual-previews/charts/line_trend.webp",
    description: "随时间、训练步数或参数变化的连续趋势，附阴影误差带/CI 区间",
  },
  {
    id: "distribution",
    label: "分布图（箱线 / 小提琴 / 散点）",
    tag: "Dist",
    category: "data",
    preview: "/visual-previews/charts/distribution.webp",
    description: "完整显露组内中位数、四分位、离群值与小样本原始观测点",
  },
  {
    id: "scatter_bubble",
    label: "散点图 / 回归与气泡图",
    tag: "Scatter",
    category: "data",
    preview: "/visual-previews/charts/scatter_bubble.webp",
    description: "展示两连续变量相关性、线性/非线性拟合曲线或聚类分布",
  },
  {
    id: "heatmap",
    label: "热力图 / 相关性矩阵",
    tag: "Heatmap",
    category: "data",
    preview: "/visual-previews/charts/heatmap.webp",
    description: "二维数值矩阵、相关系数、消融超参网格或混淆矩阵可视化",
  },
  {
    id: "forest_interval",
    label: "森林图 / 效应量区间图",
    tag: "Forest",
    category: "data",
    preview: "/visual-previews/charts/forest_interval.webp",
    description: "多组点估计与 95% 置信区间对照，直观呈现效应量与统计显著性",
  },
  {
    id: "area_stacked",
    label: "堆叠面积 / 构成演变图",
    tag: "Area",
    category: "data",
    preview: "/visual-previews/charts/area_stacked.webp",
    description: "各组成占比随阶段或总量的动态变化（优于易失真的饼图）",
  },
  {
    id: "radar_polar",
    label: "雷达图 / 极坐标多维对比",
    tag: "Radar",
    category: "data",
    preview: "/visual-previews/charts/radar_polar.webp",
    description: "多方法在 5–8 个基准指标上的综合能力轮廓对比",
  },
  {
    id: "network_matrix",
    label: "网络拓扑 / 邻接矩阵图",
    tag: "Network",
    category: "data",
    preview: "/visual-previews/charts/network_matrix.webp",
    description: "节点关联结构、相互作用强度、模块社区或迁移流向展示",
  },
  {
    id: "image_plate",
    label: "多图实验对比拼接板",
    tag: "Plate",
    category: "data",
    preview: "/visual-previews/charts/image_plate.webp",
    description: "多组定性实验结果、显微/视觉样本与定量面板的规范对齐拼图",
  },
  // 架构与概念示意图（6 大高分学术示意图）
  {
    id: "timeline_evolution",
    label: "横向演进时间线",
    tag: "Timeline",
    category: "diagram",
    preview: "/visual-previews/charts/timeline_evolution.webp",
    description: "清晰呈现技术范式、学术史、制度或算法阶段演进脉络",
  },
  {
    id: "layered_architecture",
    label: "分层系统架构 / 张量拓扑图",
    tag: "Arch",
    category: "diagram",
    preview: "/visual-previews/styles/modern_technical.webp",
    description: "工程分层解耦、模块数据流/控制流或神经网络精确张量结构",
  },
  {
    id: "pipeline_flow",
    label: "方法 Pipeline / 机制流程图",
    tag: "Pipeline",
    category: "diagram",
    preview: "/visual-previews/styles/pastel_airy.webp",
    description: "端到端研究路线、算法处理流水线或柔彩汇报概念框架",
  },
  {
    id: "agent_loop",
    label: "闭环反馈 / 智能体交互图",
    tag: "Loop",
    category: "diagram",
    preview: "/visual-previews/styles/dual_fidelity_loop.webp",
    description: "推理-执行-观测循环、双保真优化或控制反馈闭环机制",
  },
  {
    id: "ablation_compare",
    label: "双分支对比 / 消融框架图",
    tag: "Compare",
    category: "diagram",
    preview: "/visual-previews/styles/contrast_ablation.webp",
    description: "传统基线与本文改进方案的机理对照或左右消融对比",
  },
  {
    id: "semantic_framework",
    label: "有色语义分区概念图",
    tag: "Concept",
    category: "diagram",
    preview: "/visual-previews/styles/semantic_zones.webp",
    description: "理论假设路径、中介/调节模型或经管社科多维框架分区展示",
  },
];

const STYLE_ALIAS_MAP: Record<string, string> = {
  "pastel-airy": "pastel_airy",
  "pastel-airy-ui": "pastel_airy",
  "pastel_airy_ui": "pastel_airy",
  "classic-technical": "modern_technical",
  "classic_technical": "modern_technical",
  "modern-technical": "modern_technical",
  "illustrated-modular": "illustrated_modular",
  "semantic-zones": "semantic_zones",
  "paired_semantic_zones": "semantic_zones",
  "contrast-ablation": "contrast_ablation",
  "dual-fidelity-loop": "dual_fidelity_loop",
  "zh-core": "zh_core",
  "general": "course",
};

const CHART_ALIAS_MAP: Record<string, string> = {
  timeline_svg: "timeline_evolution",
  timeline: "timeline_evolution",
  layered_arch_svg: "layered_architecture",
  architecture: "layered_architecture",
  layered_arch: "layered_architecture",
  architecture_pipeline: "layered_architecture",
  system_architecture: "layered_architecture",
  model_architecture: "layered_architecture",
  arch_pipeline: "layered_architecture",
  method_architecture: "layered_architecture",
  mermaid_flow: "pipeline_flow",
  flowchart: "pipeline_flow",
  pipeline: "pipeline_flow",
  workflow: "pipeline_flow",
  framework: "concept_framework",
  box_stripplot: "distribution",
  boxplot: "distribution",
  violin: "distribution",
  stripplot: "distribution",
  dot_plot: "distribution",
  bar: "bar_chart",
  grouped_bar: "bar_chart",
  line: "line_trend",
  line_ci: "line_trend",
  scatter: "scatter_bubble",
  scatter_reg: "scatter_bubble",
  corr_heatmap: "heatmap",
  radar: "radar_polar",
  forest: "forest_interval",
  stacked_area: "area_stacked",
  network: "network_matrix",
};

function canonicalStyleId(rawId: string): string {
  const cleaned = rawId.trim().toLowerCase();
  return STYLE_ALIAS_MAP[cleaned] || rawId.trim();
}

function canonicalChartId(rawId: string): string {
  const cleaned = rawId.trim().toLowerCase();
  return CHART_ALIAS_MAP[cleaned] || rawId.trim();
}

function resolveStylePreview(id: string, label = "", description = ""): string {
  const canon = canonicalStyleId(id);
  const direct = DEFAULT_STYLE_OPTIONS.find((s) => s.id === canon);
  if (direct?.preview) return direct.preview;
  const text = `${id} ${label} ${description}`.toLowerCase();
  if (/柔彩|空气|pastel|airy|汇报|ppt/.test(text)) return "/visual-previews/styles/pastel_airy.webp";
  if (/手绘|插画|illustrated|modular/.test(text)) return "/visual-previews/styles/illustrated_modular.webp";
  if (/分区|语义|semantic|zone/.test(text)) return "/visual-previews/styles/semantic_zones.webp";
  if (/消融|对比|ablation|contrast/.test(text)) return "/visual-previews/styles/contrast_ablation.webp";
  if (/闭环|循环|loop|fidelity|agent/.test(text)) return "/visual-previews/styles/dual_fidelity_loop.webp";
  if (/张量|框线|technical|拓扑/.test(text)) return "/visual-previews/styles/modern_technical.webp";
  if (/中文核心|宋体|zh_core|core/.test(text)) return "/visual-previews/styles/zh_core.webp";
  if (/ieee|工程/.test(text)) return "/visual-previews/styles/ieee.webp";
  if (/science/.test(text)) return "/visual-previews/styles/science.webp";
  if (/elsevier|cell/.test(text)) return "/visual-previews/styles/elsevier.webp";
  if (/nature|顶刊|极简/.test(text)) return "/visual-previews/styles/nature.webp";
  return "/visual-previews/styles/course.webp";
}

function resolveChartPreview(id: string, label = "", description = ""): string {
  const canon = canonicalChartId(id);
  const direct = DEFAULT_CHART_TYPE_OPTIONS.find((c) => c.id === canon);
  if (direct?.preview) return direct.preview;
  const text = `${id} ${label} ${description}`.toLowerCase();
  if (/时间线|演进|脉络|timeline|evolution/.test(text)) return "/visual-previews/charts/timeline_evolution.webp";
  if (/闭环|循环|agent|智能体|反馈|loop|state/.test(text)) return "/visual-previews/styles/dual_fidelity_loop.webp";
  if (/消融|双分支|baseline|对照|ablation|compare/.test(text)) return "/visual-previews/styles/contrast_ablation.webp";
  if (/语义|概念|理论|框架|中介|调节|分区|concept|framework/.test(text)) return "/visual-previews/styles/semantic_zones.webp";
  if (/架构|分层|拓扑|张量|框图|模块|arch|er图|时序|sequence/.test(text)) return "/visual-previews/styles/modern_technical.webp";
  if (/流程|pipeline|mermaid|路线|机制/.test(text)) return "/visual-previews/styles/pastel_airy.webp";
  if (/热力|矩阵|相关|混淆|heatmap|corr|matrix/.test(text)) return "/visual-previews/charts/heatmap.webp";
  if (/箱线|小提琴|分布|蜂巢|strip|dot|violin|box|kde|直方|hist/.test(text)) return "/visual-previews/charts/distribution.webp";
  if (/散点|回归|气泡|聚类|pca|umap|scatter|bubble|volcano/.test(text)) return "/visual-previews/charts/scatter_bubble.webp";
  if (/雷达|极坐标|radar|polar/.test(text)) return "/visual-previews/charts/radar_polar.webp";
  if (/森林|效应|置信区间|forest|interval|errorbar/.test(text)) return "/visual-previews/charts/forest_interval.webp";
  if (/面积|堆叠|构成|占比|area|stacked/.test(text)) return "/visual-previews/charts/area_stacked.webp";
  if (/网络|图谱|邻接|桑基|network|graph/.test(text)) return "/visual-previews/charts/network_matrix.webp";
  if (/拼图|拼版|定性|显微|plate|grid|image/.test(text)) return "/visual-previews/charts/image_plate.webp";
  if (/折线|曲线|趋势|roc|pr|收敛|line|trend|curve/.test(text)) return "/visual-previews/charts/line_trend.webp";
  return "/visual-previews/charts/bar_chart.webp";
}

function inferChartCategory(id: string, label = "", description = ""): "data" | "diagram" {
  const canon = canonicalChartId(id);
  const direct = DEFAULT_CHART_TYPE_OPTIONS.find((c) => c.id === canon);
  if (direct?.category) return direct.category;
  const text = `${id} ${label} ${description}`.toLowerCase();
  if (/时间线|演进|架构|分层|流程|pipeline|mermaid|框图|概念|框架|闭环|agent|时序|er|状态机|svg|schematic|diagram/.test(text)) {
    return "diagram";
  }
  return "data";
}

export function detectPalettePresetFromText(text: string): PalettePreset | null {
  const lower = text.toLowerCase();
  const matchers: Array<[string, RegExp]> = [
    ["academic_blue_violet", /academic_blue_violet|冰川蓝紫|学术蓝紫|蓝紫/i],
    ["okabe_ito", /okabe_ito|okabe-ito|色盲经典|色盲安全/i],
    ["nature_npg", /nature_npg|nature\s*npg|顶刊冷暖/i],
    ["muted_morandi", /muted_morandi|莫兰迪|低饱和灰蓝|低饱和/i],
    ["science_aaas", /science_aaas|science\s*aaas/i],
    ["grayscale_print", /grayscale_print|黑白打印|黑白线框|灰度/i],
    ["p2_cool_research", /p2_cool_research|柔彩清研|p2\s*cool/i],
    ["p1_warm_ml", /p1_warm_ml|柔彩暖学|p1\s*warm/i],
    ["i1_illustrated_zones", /i1_illustrated_zones|语义分区色系|i1\s*illustrated/i],
    ["blue_monochrome", /blue_monochrome|深蓝单色/i],
    ["purple_green", /purple_green|紫绿消融/i],
    ["teal_amber", /teal_amber|青琥珀/i],
    ["navy_coral", /navy_coral|藏蓝珊瑚/i],
    ["forest_gold", /forest_gold|森绿鎏金/i],
  ];
  for (const [key, re] of matchers) {
    if (re.test(lower) || re.test(text)) {
      return ACADEMIC_PALETTE_PRESETS[key];
    }
  }
  return null;
}

export function parseVisualPickerSpec(raw: string): VisualPickerSpec | null {
  try {
    const cleaned = raw.trim();
    if (!cleaned.startsWith("{")) return null;
    const obj = JSON.parse(cleaned);
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) return null;
    return obj as VisualPickerSpec;
  } catch {
    return null;
  }
}

interface Props {
  spec: VisualPickerSpec;
  sessionId?: string | null;
  isStreaming?: boolean;
  autoPopup?: boolean;
  disabled?: boolean;
  initiallyCollapsed?: boolean;
  onConfirm?: (promptText: string) => void;
}

interface StoredVisualPick {
  chartId: string;
  styleId: string;
  paletteId: string;
  customNote: string;
  summary: string;
}

const VISUAL_PICKS_STORAGE_KEY = "cpw_visual_picks_v1";

function loadStoredVisualPick(storageId: string): StoredVisualPick | null {
  if (!storageId || typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(VISUAL_PICKS_STORAGE_KEY);
    if (!raw) return null;
    const map = JSON.parse(raw) as Record<string, StoredVisualPick>;
    return map?.[storageId] || null;
  } catch {
    return null;
  }
}

function saveStoredVisualPick(storageId: string, value: StoredVisualPick): void {
  if (!storageId || typeof window === "undefined") return;
  try {
    const raw = window.localStorage.getItem(VISUAL_PICKS_STORAGE_KEY);
    const map = raw ? (JSON.parse(raw) as Record<string, StoredVisualPick>) : {};
    map[storageId] = value;
    const keys = Object.keys(map);
    if (keys.length > 120) {
      for (const k of keys.slice(0, keys.length - 120)) {
        delete map[k];
      }
    }
    window.localStorage.setItem(VISUAL_PICKS_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

type TabKey = "chart_type" | "style" | "palette";
type StyleFilter = "all" | "diagram" | "journal";
type ChartFilter = "recommended" | "all" | "data" | "diagram";
type PaletteFilter = "all" | "journal" | "diagram";

interface LightboxItem {
  title: string;
  subtitle: string;
  image: string;
  badge?: string;
  onSelect?: () => void;
  selectLabel?: string;
}

export function VisualPickerCard({
  spec,
  sessionId = null,
  isStreaming = false,
  autoPopup = true,
  disabled = false,
  initiallyCollapsed = false,
  onConfirm,
}: Props) {
  const figureTitle = spec.figure_name || spec.figure_label || "";
  const pickStorageId = useMemo(() => {
    const scope = sessionId || "default";
    const keyPart = (figureTitle || spec.title || "figure").trim();
    return `${scope}::${keyPart}`;
  }, [sessionId, figureTitle, spec.title]);
  const initialStoredPick = useMemo(() => loadStoredVisualPick(pickStorageId), [pickStorageId]);

  // Merge AI-supplied chart_types with the full built-in 16-type visual atlas
  const { chartTypes, aiChartIds } = useMemo(() => {
    const rawList = Array.isArray(spec.chart_types)
      ? spec.chart_types.filter((x) => x && typeof x.id === "string" && x.id.trim())
      : [];
    const seen = new Set<string>();
    const aiIds = new Set<string>();
    const merged: ChartTypeOption[] = [];

    for (const item of rawList) {
      const id = item.id.trim();
      const canon = canonicalChartId(id);
      if (seen.has(id) || seen.has(canon)) continue;
      seen.add(id);
      seen.add(canon);
      aiIds.add(id);
      const builtin = DEFAULT_CHART_TYPE_OPTIONS.find((c) => c.id === canon);
      merged.push({
        id,
        label: item.label || builtin?.label || id,
        description: item.description || builtin?.description || "学术图表类型",
        tag: item.tag || builtin?.tag,
        category: item.category || builtin?.category || inferChartCategory(id, item.label, item.description),
        preview: item.preview || resolveChartPreview(id, item.label, item.description),
        recommended: item.recommended,
      });
    }

    for (const builtin of DEFAULT_CHART_TYPE_OPTIONS) {
      if (seen.has(builtin.id)) continue;
      seen.add(builtin.id);
      merged.push(builtin);
    }

    return { chartTypes: merged, aiChartIds: aiIds };
  }, [spec.chart_types]);

  // Merge AI-supplied styles with ALL 12 built-in visual styles (6 fig-draw + 6 journal specs)
  const styles = useMemo<StyleOption[]>(() => {
    const rawList = Array.isArray(spec.styles)
      ? spec.styles.filter((x) => x && typeof x.id === "string" && x.id.trim())
      : [];
    const seen = new Set<string>();
    const merged: StyleOption[] = [];

    for (const item of rawList) {
      const canon = canonicalStyleId(item.id);
      if (seen.has(canon)) continue;
      seen.add(canon);
      const builtin = DEFAULT_STYLE_OPTIONS.find((s) => s.id === canon);
      merged.push({
        id: canon,
        label: item.label || builtin?.label || item.id,
        tag: item.tag || builtin?.tag || canon,
        category: item.category || builtin?.category || "journal",
        preview: item.preview || builtin?.preview || resolveStylePreview(canon, item.label, item.description),
        description: item.description || builtin?.description || "学术视觉排版风格",
        recommended: item.recommended,
      });
    }

    for (const builtin of DEFAULT_STYLE_OPTIONS) {
      if (seen.has(builtin.id)) continue;
      seen.add(builtin.id);
      merged.push(builtin);
    }

    return merged;
  }, [spec.styles]);

  // Merge AI-supplied palettes with ALL 14 built-in academic palettes
  const palettes = useMemo<Array<PalettePreset & { recommended?: boolean }>>(() => {
    const rawList = Array.isArray(spec.palettes)
      ? spec.palettes.filter((x) => x && typeof x.id === "string" && x.id.trim())
      : [];
    const seen = new Set<string>();
    const merged: Array<PalettePreset & { recommended?: boolean }> = [];

    for (const item of rawList) {
      const id = item.id.trim();
      if (seen.has(id)) continue;
      seen.add(id);
      const preset = ACADEMIC_PALETTE_PRESETS[id];
      merged.push({
        id,
        label: item.label || preset?.label || id,
        colors:
          Array.isArray(item.colors) && item.colors.length >= 2
            ? item.colors
            : preset?.colors || ACADEMIC_PALETTE_PRESETS.okabe_ito.colors,
        description: item.description || preset?.description || "学术可视化配色方案",
        badge: preset?.badge,
        category: preset?.category || "journal",
        recommended: item.recommended,
      });
    }

    for (const preset of Object.values(ACADEMIC_PALETTE_PRESETS)) {
      if (seen.has(preset.id)) continue;
      seen.add(preset.id);
      merged.push(preset);
    }

    return merged;
  }, [spec.palettes]);

  const recChartId = useMemo(() => {
    if (chartTypes.length === 0) return "";
    const rawRec = spec.ai_recommendation?.chart_type || spec.ai_recommendation?.chart_type_id;
    if (rawRec) {
      const direct = chartTypes.find((c) => c.id === rawRec);
      if (direct) return direct.id;
      const canon = canonicalChartId(rawRec);
      const byCanon = chartTypes.find((c) => c.id === canon || canonicalChartId(c.id) === canon);
      if (byCanon) return byCanon.id;
    }
    const marked = chartTypes.find((c) => c.recommended);
    return marked?.id || chartTypes[0].id;
  }, [chartTypes, spec.ai_recommendation]);

  const recStyleId = useMemo(() => {
    const rawRec = spec.ai_recommendation?.style || spec.ai_recommendation?.style_id;
    if (rawRec) {
      const canon = canonicalStyleId(rawRec);
      if (styles.some((s) => s.id === canon)) return canon;
      if (styles.some((s) => s.id === rawRec)) return rawRec;
    }
    const marked = styles.find((s) => s.recommended);
    return marked?.id || styles[0].id;
  }, [styles, spec.ai_recommendation]);

  const recPaletteId = useMemo(() => {
    const rawRec = spec.ai_recommendation?.palette || spec.ai_recommendation?.palette_id;
    if (rawRec && palettes.some((p) => p.id === rawRec)) return rawRec;
    const marked = palettes.find((p) => p.recommended);
    return marked?.id || palettes[0].id;
  }, [palettes, spec.ai_recommendation]);

  const [activeTab, setActiveTab] = useState<TabKey>("style");
  const [styleFilter, setStyleFilter] = useState<StyleFilter>("all");
  const [chartFilter, setChartFilter] = useState<ChartFilter>(aiChartIds.size > 0 ? "recommended" : "all");
  const [paletteFilter, setPaletteFilter] = useState<PaletteFilter>("all");
  const [selectedChartId, setSelectedChartId] = useState<string>(() =>
    initialStoredPick?.chartId && chartTypes.some((c) => c.id === initialStoredPick.chartId)
      ? initialStoredPick.chartId
      : recChartId
  );
  const [selectedStyleId, setSelectedStyleId] = useState<string>(() =>
    initialStoredPick?.styleId && styles.some((s) => s.id === initialStoredPick.styleId)
      ? initialStoredPick.styleId
      : recStyleId
  );
  const [selectedPaletteId, setSelectedPaletteId] = useState<string>(() =>
    initialStoredPick?.paletteId && palettes.some((p) => p.id === initialStoredPick.paletteId)
      ? initialStoredPick.paletteId
      : recPaletteId
  );
  const [customNote, setCustomNote] = useState<string>(() => initialStoredPick?.customNote || "");
  const [submittedSummary, setSubmittedSummary] = useState<string>(() => initialStoredPick?.summary || "");
  const [collapsedHistory, setCollapsedHistory] = useState<boolean>(initiallyCollapsed);
  const [lightbox, setLightbox] = useState<LightboxItem | null>(null);

  const hasAutoPoppedRef = useRef<boolean>(false);
  const [popupOpen, setPopupOpen] = useState<boolean>(() => {
    const shouldPop =
      autoPopup &&
      !initiallyCollapsed &&
      !initialStoredPick?.summary &&
      !isStreaming &&
      Boolean(onConfirm);
    if (shouldPop) {
      hasAutoPoppedRef.current = true;
    }
    return shouldPop;
  });
  const [portalTarget, setPortalTarget] = useState<{ el: HTMLElement; scoped: boolean } | null>(null);

  useLayoutEffect(() => {
    if (typeof document === "undefined") return;
    const mainEl = document.getElementById("cpw-workspace-main");
    if (mainEl) {
      setPortalTarget({ el: mainEl, scoped: true });
    } else {
      setPortalTarget({ el: document.body, scoped: false });
    }
  }, []);

  useEffect(() => {
    if (initiallyCollapsed) {
      setCollapsedHistory(true);
      setPopupOpen(false);
    }
  }, [initiallyCollapsed]);

  useEffect(() => {
    if (
      autoPopup &&
      !initiallyCollapsed &&
      !collapsedHistory &&
      !submittedSummary &&
      !isStreaming &&
      Boolean(onConfirm) &&
      !hasAutoPoppedRef.current
    ) {
      hasAutoPoppedRef.current = true;
      setPopupOpen(true);
    }
  }, [autoPopup, initiallyCollapsed, collapsedHistory, submittedSummary, isStreaming, onConfirm]);

  useEffect(() => {
    const urls = new Set<string>();
    for (const c of chartTypes) {
      urls.add(c.preview || resolveChartPreview(c.id, c.label, c.description));
    }
    for (const s of styles) {
      urls.add(s.preview || resolveStylePreview(s.id, s.label, s.description));
    }
    urls.forEach((url) => {
      if (!url) return;
      const img = new window.Image();
      img.decoding = "async";
      img.src = url;
    });
  }, [chartTypes, styles]);

  useEffect(() => {
    if (!lightbox && !popupOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (lightbox) {
        e.stopPropagation();
        setLightbox(null);
        return;
      }
      if (popupOpen) {
        setPopupOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [lightbox, popupOpen]);

  const currentChart = chartTypes.find((c) => c.id === selectedChartId) || chartTypes[0];
  const currentStyle = styles.find((s) => s.id === selectedStyleId) || styles[0];
  const currentPalette = palettes.find((p) => p.id === selectedPaletteId) || palettes[0];

  const recChartObj = chartTypes.find((c) => c.id === recChartId);
  const recStyleObj = styles.find((s) => s.id === recStyleId);
  const recPaletteObj = palettes.find((p) => p.id === recPaletteId);

  const visibleCharts = useMemo(() => {
    if (chartFilter === "recommended" && aiChartIds.size > 0) {
      return chartTypes.filter((c) => aiChartIds.has(c.id) || c.id === selectedChartId);
    }
    if (chartFilter === "data") return chartTypes.filter((c) => c.category === "data");
    if (chartFilter === "diagram") return chartTypes.filter((c) => c.category === "diagram");
    return chartTypes;
  }, [chartTypes, chartFilter, aiChartIds, selectedChartId]);

  const visibleStyles = useMemo(() => {
    if (styleFilter === "diagram") return styles.filter((s) => s.category === "diagram");
    if (styleFilter === "journal") return styles.filter((s) => s.category === "journal");
    return styles;
  }, [styles, styleFilter]);

  const visiblePalettes = useMemo(() => {
    if (paletteFilter === "journal") return palettes.filter((p) => p.category === "journal");
    if (paletteFilter === "diagram") return palettes.filter((p) => p.category === "diagram");
    return palettes;
  }, [palettes, paletteFilter]);

  const isUsingRecommendation =
    (!chartTypes.length || selectedChartId === recChartId) &&
    selectedStyleId === recStyleId &&
    selectedPaletteId === recPaletteId;

  const buildReplyText = (
    chartObj: ChartTypeOption | undefined,
    styleObj: StyleOption,
    paletteObj: PalettePreset,
    note: string
  ) => {
    const figLabel = figureTitle ? `【${figureTitle}】` : "";
    const parts: string[] = [];
    if (chartObj) {
      parts.push(`图型：${chartObj.label} (${chartObj.id})`);
    }
    parts.push(`视觉风格：${styleObj.label} (${styleObj.id})`);
    parts.push(`颜色搭配：${paletteObj.label} (${paletteObj.id})`);
    if (note.trim()) {
      parts.push(`补充要求：${note.trim()}`);
    }
    return `确认${figLabel}绘图方案：${parts.join(" ｜ ")}。请严格按照我选择的图型、风格与配色开始绘制并输出高清文件。`;
  };

  const handleApplyAndSend = (useRecommended = false) => {
    if (disabled || !onConfirm) return;
    const cObj = useRecommended ? recChartObj : currentChart;
    const sObj = useRecommended && recStyleObj ? recStyleObj : currentStyle;
    const pObj = useRecommended && recPaletteObj ? recPaletteObj : currentPalette;
    if (useRecommended) {
      if (recChartId) setSelectedChartId(recChartId);
      setSelectedStyleId(recStyleId);
      setSelectedPaletteId(recPaletteId);
    }
    const effNote = useRecommended ? "" : customNote;
    const text = buildReplyText(cObj, sObj, pObj, effNote);
    const shortLabel = [cObj?.label, sObj.label, pObj.label].filter(Boolean).join(" · ");
    saveStoredVisualPick(pickStorageId, {
      chartId: cObj?.id || "",
      styleId: sObj.id,
      paletteId: pObj.id,
      customNote: effNote,
      summary: shortLabel,
    });
    setSubmittedSummary(shortLabel);
    setCollapsedHistory(false);
    setLightbox(null);
    setPopupOpen(false);
    onConfirm(text);
  };

  const tabs: Array<{ key: TabKey; label: string; count: number; valueHint: string; icon: typeof Palette }> = [
    {
      key: "chart_type",
      label: "图的类型",
      count: chartTypes.length,
      valueHint: currentChart?.label || "",
      icon: Layers,
    },
    {
      key: "style",
      label: "视觉风格",
      count: styles.length,
      valueHint: currentStyle.label,
      icon: Wand2,
    },
    {
      key: "palette",
      label: "颜色搭配",
      count: palettes.length,
      valueHint: currentPalette.label,
      icon: Palette,
    },
  ];

  const dataChartCount = chartTypes.filter((c) => c.category === "data").length;
  const diagramChartCount = chartTypes.filter((c) => c.category === "diagram").length;
  const diagramStyleCount = styles.filter((s) => s.category === "diagram").length;
  const journalStyleCount = styles.filter((s) => s.category === "journal").length;
  const journalPaletteCount = palettes.filter((p) => p.category === "journal").length;
  const diagramPaletteCount = palettes.filter((p) => p.category === "diagram").length;

  const isResolvedView = Boolean(submittedSummary || collapsedHistory);
  const currentSummaryText = [currentChart?.label, currentStyle.label, currentPalette.label]
    .filter(Boolean)
    .join(" · ");

  const inlineConversationCard = isResolvedView ? (
    <div
      data-testid="visual-picker-confirmed-chip"
      className="not-prose my-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-claude-200/80 bg-claude-50/75 px-4 py-2.5 text-xs text-claude-800"
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <CheckCircle2 className="h-4 w-4 shrink-0 text-claude-500" />
        <span className="font-semibold">
          {submittedSummary
            ? `已选定${figureTitle ? ` ${figureTitle}` : "绘图方案"}：`
            : `${figureTitle ? `${figureTitle} ` : ""}绘图风格与配色方案（已确认）`}
        </span>
        {submittedSummary && <span className="leading-snug">{submittedSummary}</span>}
        <span className="inline-flex items-center gap-1 pl-1">
          {currentPalette.colors.slice(0, 5).map((hex) => (
            <span
              key={hex}
              className="inline-block h-2.5 w-2.5 rounded-full ring-1 ring-black/10"
              style={{ backgroundColor: hex }}
            />
          ))}
        </span>
      </div>
      <button
        type="button"
        data-testid="visual-picker-reopen-popup"
        onClick={() => setPopupOpen(true)}
        className="shrink-0 rounded-lg border border-claude-200 bg-white/90 px-2.5 py-1 text-[11px] font-medium text-claude-700 transition hover:bg-white"
      >
        {submittedSummary ? "重新调整" : "弹出重选风格/配色"}
      </button>
    </div>
  ) : (
    <div
      data-testid="visual-picker-pending-bar"
      className="not-prose my-3 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-claude-200/90 bg-gradient-to-r from-claude-50/85 via-white to-amber-50/50 px-4 py-3 shadow-xs"
    >
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <span className="brand-gradient-bg inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl text-white shadow-xs">
          <Palette className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs font-semibold text-stone-900">
              {figureTitle || spec.title || "面临绘图：请选择图型、视觉风格与颜色搭配"}
            </span>
            <span className="rounded-full bg-claude-100/90 px-2 py-0.5 text-[10.5px] font-medium text-claude-700">
              {popupOpen ? "已在弹出选项卡中打开" : "待选择绘图方案"}
            </span>
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] leading-snug text-stone-500">
            <span>当前预选：{currentSummaryText}</span>
            <span className="inline-flex items-center gap-0.5">
              {currentPalette.colors.slice(0, 4).map((hex) => (
                <span
                  key={hex}
                  className="inline-block h-2 w-2 rounded-full ring-1 ring-black/10"
                  style={{ backgroundColor: hex }}
                />
              ))}
            </span>
          </div>
        </div>
      </div>

      <button
        type="button"
        data-testid="visual-picker-open-popup"
        onClick={() => setPopupOpen(true)}
        className="brand-gradient-bg inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:opacity-95"
      >
        <Palette className="h-3.5 w-3.5" />
        <span>{popupOpen ? "查看绘图选项卡" : "弹出绘图选项卡"}</span>
      </button>
    </div>
  );

  const popupModal =
    popupOpen && portalTarget
      ? createPortal(
          <>
            <div
              role="dialog"
              aria-modal="true"
              aria-label={spec.title || "绘图风格与颜色搭配弹出选项卡"}
              data-testid="visual-picker-popup-modal"
              onClick={() => setPopupOpen(false)}
              className={`cpw-popup-backdrop ${
                portalTarget.scoped ? "absolute inset-0 z-30" : "fixed inset-0 z-40"
              } flex items-center justify-center overflow-hidden bg-stone-900/28 p-3 backdrop-blur-[4px] sm:p-5`}
            >
              <div
                onClick={(e) => e.stopPropagation()}
                className="cpw-popup-card glass-card not-prose relative my-auto flex max-h-full w-full max-w-[880px] flex-col overflow-hidden rounded-3xl border border-claude-200/90 bg-white/96 shadow-2xl"
              >
                {/* Fixed Modal Header */}
                <div className="flex shrink-0 flex-wrap items-start justify-between gap-2 border-b border-stone-200/80 bg-gradient-to-r from-claude-50/80 via-white/95 to-amber-50/50 px-5 py-3.5">
                  <div className="flex min-w-0 flex-1 items-start gap-2.5">
                    <span className="brand-gradient-bg mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xl text-white shadow-xs">
                      <Palette className="h-4 w-4" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="text-sm font-semibold leading-snug text-stone-900">
                          {spec.title || "绘图风格与颜色搭配选择"}
                        </span>
                        {figureTitle && (
                          <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-[11px] font-medium text-stone-600 ring-1 ring-stone-200/80">
                            {figureTitle}
                          </span>
                        )}
                        <span className="rounded-full bg-claude-100/90 px-2.5 py-0.5 text-[10.5px] font-medium text-claude-700">
                          选完确定即回到对话绘图
                        </span>
                      </div>
                      {spec.summary && (
                        <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-snug text-stone-500">
                          {spec.summary}
                        </p>
                      )}
                    </div>
                  </div>

                  <button
                    type="button"
                    data-testid="visual-picker-close-popup"
                    onClick={() => setPopupOpen(false)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-xl border border-stone-200/90 bg-white/90 px-2.5 py-1.5 text-[11.5px] font-medium text-stone-600 transition hover:bg-stone-100 hover:text-stone-900"
                    title="暂时收起弹窗查看背后对话上下文"
                  >
                    <X className="h-3.5 w-3.5" />
                    <span>暂回对话</span>
                  </button>
                </div>

                {/* Fixed AI Smart Recommendation Banner */}
                <div className="shrink-0 border-b border-claude-200/60 bg-gradient-to-r from-claude-50/90 via-amber-50/45 to-white px-5 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex min-w-0 flex-1 items-start gap-3">
                      {recStyleObj?.preview && (
                        <button
                          type="button"
                          onClick={() =>
                            setLightbox({
                              title: `AI 推荐风格 · ${recStyleObj.label}`,
                              subtitle: recStyleObj.description,
                              image: recStyleObj.preview!,
                              badge: recStyleObj.tag,
                              onSelect: () => setSelectedStyleId(recStyleObj.id),
                              selectLabel: "选用此视觉风格",
                            })
                          }
                          className="group relative hidden h-13 w-22 shrink-0 overflow-hidden rounded-lg border border-stone-200/90 bg-white shadow-xs sm:block"
                          title="点击放大查看 AI 推荐风格例图"
                        >
                          <img
                            src={recStyleObj.preview}
                            alt={recStyleObj.label}
                            className="h-full w-full object-contain p-0.5 transition duration-200 group-hover:scale-105"
                          />
                          <span className="absolute right-1 bottom-1 inline-flex h-4 w-4 items-center justify-center rounded bg-stone-900/65 text-white opacity-0 transition group-hover:opacity-100">
                            <Expand className="h-2.5 w-2.5" />
                          </span>
                        </button>
                      )}
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="inline-flex items-center gap-1 rounded-full bg-claude-600 px-2 py-0.5 text-[10.5px] font-semibold text-white">
                            <Sparkles className="h-3 w-3" />
                            AI 智能推荐
                          </span>
                          <span className="text-xs font-semibold text-stone-800">
                            {[recChartObj?.label, recStyleObj?.label, recPaletteObj?.label]
                              .filter(Boolean)
                              .join(" + ")}
                          </span>
                          {recPaletteObj && (
                            <span className="inline-flex items-center gap-1 rounded-full border border-stone-200/80 bg-white px-2 py-0.5">
                              {recPaletteObj.colors.slice(0, 5).map((hex) => (
                                <span
                                  key={hex}
                                  className="inline-block h-2.5 w-2.5 rounded-full ring-1 ring-black/10"
                                  style={{ backgroundColor: hex }}
                                />
                              ))}
                            </span>
                          )}
                        </div>
                        <p className="line-clamp-2 text-[11.5px] leading-relaxed text-stone-600">
                          {spec.ai_recommendation?.reason ||
                            "结合当前学科属性、图表承载信息量与 Word/打印双场景可读性，优先推荐该组合以兼顾学术专业度与视觉层次。"}
                        </p>
                      </div>
                    </div>

                    {onConfirm && (
                      <button
                        type="button"
                        data-testid="visual-picker-apply-recommended"
                        disabled={disabled}
                        onClick={() => handleApplyAndSend(true)}
                        className="brand-gradient-bg inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:opacity-95 disabled:opacity-45"
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        <span>一键采用推荐</span>
                      </button>
                    )}
                  </div>
                </div>

                {/* Fixed Interactive Tabs */}
                <div className="shrink-0 border-b border-stone-200/70 bg-white/90 px-5 py-2.5">
                  <div
                    role="tablist"
                    aria-label="绘图配置选项卡"
                    className="grid w-full grid-cols-3 gap-1.5 rounded-xl bg-stone-100/90 p-1"
                  >
                    {tabs.map((tab) => {
                      const Icon = tab.icon;
                      const active = activeTab === tab.key;
                      return (
                        <button
                          key={tab.key}
                          type="button"
                          role="tab"
                          aria-selected={active}
                          onClick={() => setActiveTab(tab.key)}
                          className={`flex min-w-0 flex-col items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium transition ${
                            active
                              ? "bg-white text-stone-900 shadow-xs ring-1 ring-stone-200/80"
                              : "text-stone-600 hover:bg-white/50 hover:text-stone-900"
                          }`}
                        >
                          <span className="flex items-center justify-center gap-1.5 whitespace-nowrap">
                            <Icon
                              className={`h-3.5 w-3.5 shrink-0 ${active ? "text-claude-600" : "text-stone-400"}`}
                            />
                            <span>{tab.label}</span>
                            <span className="rounded-full bg-stone-100 px-1.5 py-0.5 text-[10px] font-semibold leading-none text-stone-500">
                              {tab.count}
                            </span>
                          </span>
                          {tab.key === "palette" ? (
                            <span className="flex max-w-full items-center justify-center gap-1 px-1">
                              <span className="inline-flex shrink-0 items-center gap-0.5">
                                {currentPalette.colors.slice(0, 4).map((hex) => (
                                  <span
                                    key={hex}
                                    className="inline-block h-2 w-2 rounded-full ring-1 ring-black/10"
                                    style={{ backgroundColor: hex }}
                                  />
                                ))}
                              </span>
                              <span className="truncate text-[10.5px] font-normal text-stone-500">
                                {tab.valueHint}
                              </span>
                            </span>
                          ) : (
                            <span className="max-w-full truncate px-1 text-[10.5px] font-normal text-stone-500">
                              {tab.valueHint}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Scrollable Options Body */}
                <div className="min-h-0 flex-1 overflow-y-auto px-5 py-3.5">
                  {/* Tab Panel: Chart Type (with real preview thumbnails + category filter) */}
                  {activeTab === "chart_type" && (
                    <div>
                      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {aiChartIds.size > 0 && (
                            <button
                              type="button"
                              onClick={() => setChartFilter("recommended")}
                              className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                                chartFilter === "recommended"
                                  ? "bg-claude-600 text-white shadow-xs"
                                  : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                              }`}
                            >
                              本图推荐 ({aiChartIds.size})
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => setChartFilter("all")}
                            className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                              chartFilter === "all"
                                ? "bg-stone-900 text-white shadow-xs"
                                : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                            }`}
                          >
                            全部图型 ({chartTypes.length})
                          </button>
                          <button
                            type="button"
                            onClick={() => setChartFilter("data")}
                            className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                              chartFilter === "data"
                                ? "bg-stone-900 text-white shadow-xs"
                                : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                            }`}
                          >
                            科研数据图 ({dataChartCount})
                          </button>
                          <button
                            type="button"
                            onClick={() => setChartFilter("diagram")}
                            className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                              chartFilter === "diagram"
                                ? "bg-stone-900 text-white shadow-xs"
                                : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                            }`}
                          >
                            架构与示意图 ({diagramChartCount})
                          </button>
                        </div>
                        <span className="text-[11px] text-stone-400">点击缩略图右上角可放大查看例图</span>
                      </div>

                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                        {visibleCharts.map((ct) => {
                          const selected = ct.id === selectedChartId;
                          const isRec = ct.id === recChartId;
                          const previewUrl = ct.preview || resolveChartPreview(ct.id, ct.label, ct.description);
                          return (
                            <div
                              key={ct.id}
                              role="button"
                              tabIndex={0}
                              onClick={() => setSelectedChartId(ct.id)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  setSelectedChartId(ct.id);
                                }
                              }}
                              className={`group flex cursor-pointer flex-col overflow-hidden rounded-xl border text-left transition ${
                                selected
                                  ? "border-claude-500 bg-claude-50/65 ring-1 ring-claude-400/50"
                                  : "border-stone-200/90 bg-white hover:border-claude-300 hover:bg-stone-50/50"
                              }`}
                            >
                              {/* Thumbnail Preview */}
                              <div className="relative aspect-[16/10] w-full overflow-hidden border-b border-stone-100 bg-white">
                                <img
                                  src={previewUrl}
                                  alt={ct.label}
                                  decoding="async"
                                  className="h-full w-full object-contain p-1.5 transition duration-200 group-hover:scale-[1.03]"
                                />
                                <div className="absolute top-1.5 left-1.5 flex items-center gap-1">
                                  <span className="rounded bg-white/90 px-1.5 py-0.5 text-[9.5px] font-medium text-stone-600 ring-1 ring-stone-200/80 backdrop-blur-xs">
                                    {ct.category === "diagram" ? "示意图" : "数据图"}
                                  </span>
                                  {isRec && (
                                    <span className="rounded bg-claude-600 px-1.5 py-0.5 text-[9.5px] font-semibold text-white shadow-xs">
                                      AI 推荐
                                    </span>
                                  )}
                                </div>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setLightbox({
                                      title: ct.label,
                                      subtitle: ct.description,
                                      image: previewUrl,
                                      badge: ct.tag || (ct.category === "diagram" ? "架构/示意图" : "科研数据图"),
                                      onSelect: () => setSelectedChartId(ct.id),
                                      selectLabel: "选用此图型",
                                    });
                                  }}
                                  className="absolute top-1.5 right-1.5 inline-flex h-6 w-6 items-center justify-center rounded-lg bg-stone-900/65 text-white opacity-80 backdrop-blur-xs transition hover:bg-stone-900 group-hover:opacity-100"
                                  title="放大查看例图"
                                >
                                  <Expand className="h-3 w-3" />
                                </button>
                              </div>

                              <div className="flex flex-1 flex-col gap-1 p-2.5">
                                <div className="flex w-full items-center justify-between gap-1.5">
                                  <span className="truncate text-xs font-semibold text-stone-900">{ct.label}</span>
                                  <span
                                    className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                                      selected
                                        ? "border-claude-600 bg-claude-600 text-white"
                                        : "border-stone-300 bg-white"
                                    }`}
                                  >
                                    {selected && <Check className="h-2.5 w-2.5" />}
                                  </span>
                                </div>
                                <p className="line-clamp-2 text-[11px] leading-snug text-stone-500">
                                  {ct.description}
                                </p>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Tab Panel: Visual Style (ALL 12 styles with real preview images + category filter) */}
                  {activeTab === "style" && (
                    <div>
                      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setStyleFilter("all")}
                            className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                              styleFilter === "all"
                                ? "bg-stone-900 text-white shadow-xs"
                                : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                            }`}
                          >
                            全部风格 ({styles.length})
                          </button>
                          <button
                            type="button"
                            onClick={() => setStyleFilter("diagram")}
                            className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                              styleFilter === "diagram"
                                ? "bg-stone-900 text-white shadow-xs"
                                : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                            }`}
                          >
                            示意图视觉风 ({diagramStyleCount})
                          </button>
                          <button
                            type="button"
                            onClick={() => setStyleFilter("journal")}
                            className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                              styleFilter === "journal"
                                ? "bg-stone-900 text-white shadow-xs"
                                : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                            }`}
                          >
                            期刊数据排版风 ({journalStyleCount})
                          </button>
                        </div>
                        <span className="text-[11px] text-stone-400">支持点击例图放大查看细节</span>
                      </div>

                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                        {visibleStyles.map((st) => {
                          const selected = st.id === selectedStyleId;
                          const isRec = st.id === recStyleId;
                          const previewUrl = st.preview || resolveStylePreview(st.id, st.label, st.description);
                          return (
                            <div
                              key={st.id}
                              role="button"
                              tabIndex={0}
                              onClick={() => setSelectedStyleId(st.id)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  setSelectedStyleId(st.id);
                                }
                              }}
                              className={`group flex cursor-pointer flex-col overflow-hidden rounded-xl border text-left transition ${
                                selected
                                  ? "border-claude-500 bg-claude-50/65 ring-1 ring-claude-400/50"
                                  : "border-stone-200/90 bg-white hover:border-claude-300 hover:bg-stone-50/50"
                              }`}
                            >
                              {/* Style Example Image */}
                              <div className="relative aspect-[16/10] w-full overflow-hidden border-b border-stone-100 bg-white">
                                <img
                                  src={previewUrl}
                                  alt={st.label}
                                  decoding="async"
                                  className="h-full w-full object-contain p-1.5 transition duration-200 group-hover:scale-[1.03]"
                                />
                                <div className="absolute top-1.5 left-1.5 flex items-center gap-1">
                                  <span className="rounded bg-white/90 px-1.5 py-0.5 text-[9.5px] font-medium text-stone-600 ring-1 ring-stone-200/80 backdrop-blur-xs">
                                    {st.category === "diagram" ? "示意图风" : "期刊风"}
                                  </span>
                                  {isRec && (
                                    <span className="rounded bg-claude-600 px-1.5 py-0.5 text-[9.5px] font-semibold text-white shadow-xs">
                                      AI 推荐
                                    </span>
                                  )}
                                </div>
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setLightbox({
                                      title: st.label,
                                      subtitle: st.description,
                                      image: previewUrl,
                                      badge: st.tag,
                                      onSelect: () => setSelectedStyleId(st.id),
                                      selectLabel: "选用此视觉风格",
                                    });
                                  }}
                                  className="absolute top-1.5 right-1.5 inline-flex h-6 w-6 items-center justify-center rounded-lg bg-stone-900/65 text-white opacity-80 backdrop-blur-xs transition hover:bg-stone-900 group-hover:opacity-100"
                                  title="放大查看风格例图"
                                >
                                  <Expand className="h-3 w-3" />
                                </button>
                              </div>

                              <div className="flex flex-1 flex-col gap-1 p-2.5">
                                <div className="flex w-full items-center justify-between gap-1.5">
                                  <div className="flex min-w-0 flex-wrap items-center gap-1">
                                    <span className="truncate text-xs font-semibold text-stone-900">{st.label}</span>
                                  </div>
                                  <span
                                    className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                                      selected
                                        ? "border-claude-600 bg-claude-600 text-white"
                                        : "border-stone-300 bg-white"
                                    }`}
                                  >
                                    {selected && <Check className="h-2.5 w-2.5" />}
                                  </span>
                                </div>
                                {st.tag && (
                                  <span className="w-fit rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[9.5px] text-stone-500">
                                    {st.tag}
                                  </span>
                                )}
                                <p className="line-clamp-2 text-[11px] leading-snug text-stone-500">
                                  {st.description}
                                </p>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Tab Panel: Color Palette (ALL 14 palettes with filter) */}
                  {activeTab === "palette" && (
                    <div>
                      <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setPaletteFilter("all")}
                          className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                            paletteFilter === "all"
                              ? "bg-stone-900 text-white shadow-xs"
                              : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                          }`}
                        >
                          全部配色 ({palettes.length})
                        </button>
                        <button
                          type="button"
                          onClick={() => setPaletteFilter("journal")}
                          className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                            paletteFilter === "journal"
                              ? "bg-stone-900 text-white shadow-xs"
                              : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                          }`}
                        >
                          顶刊/数据色板 ({journalPaletteCount})
                        </button>
                        <button
                          type="button"
                          onClick={() => setPaletteFilter("diagram")}
                          className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                            paletteFilter === "diagram"
                              ? "bg-stone-900 text-white shadow-xs"
                              : "bg-stone-100 text-stone-600 hover:bg-stone-200/70"
                          }`}
                        >
                          柔彩/语义示意图色板 ({diagramPaletteCount})
                        </button>
                      </div>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {visiblePalettes.map((pal) => {
                          const selected = pal.id === selectedPaletteId;
                          const isRec = pal.id === recPaletteId;
                          return (
                            <button
                              key={pal.id}
                              type="button"
                              onClick={() => setSelectedPaletteId(pal.id)}
                              className={`flex flex-col items-start gap-2 rounded-xl border p-3 text-left transition ${
                                selected
                                  ? "border-claude-500 bg-claude-50/70 ring-1 ring-claude-400/50"
                                  : "border-stone-200/90 bg-white hover:border-claude-300 hover:bg-stone-50/70"
                              }`}
                            >
                              <div className="flex w-full items-center justify-between gap-2">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="text-xs font-semibold text-stone-900">{pal.label}</span>
                                  {pal.badge && (
                                    <span className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] text-stone-500">
                                      {pal.badge}
                                    </span>
                                  )}
                                  {isRec && (
                                    <span className="rounded-full bg-claude-100 px-1.5 py-0.5 text-[10px] font-semibold text-claude-700">
                                      AI 推荐
                                    </span>
                                  )}
                                </div>
                                <span
                                  className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                                    selected
                                      ? "border-claude-600 bg-claude-600 text-white"
                                      : "border-stone-300 bg-white"
                                  }`}
                                >
                                  {selected && <Check className="h-2.5 w-2.5" />}
                                </span>
                              </div>

                              {/* Swatch bar */}
                              <div className="flex h-5 w-full overflow-hidden rounded-lg ring-1 ring-black/10">
                                {pal.colors.slice(0, 6).map((hex) => (
                                  <div
                                    key={hex}
                                    className="h-full flex-1"
                                    style={{ backgroundColor: hex }}
                                    title={hex}
                                  />
                                ))}
                              </div>

                              <p className="text-[11px] leading-snug text-stone-500">{pal.description}</p>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>

                {/* Fixed Modal Footer: Optional Custom Note + Live Summary + Confirm Back to Chat */}
                <div className="shrink-0 space-y-2.5 border-t border-stone-200/80 bg-white/95 px-5 py-3">
                  {spec.allow_custom_input !== false && (
                    <input
                      type="text"
                      value={customNote}
                      onChange={(e) => setCustomNote(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !disabled && onConfirm) {
                          e.preventDefault();
                          handleApplyAndSend(false);
                        }
                      }}
                      placeholder="可选：补充细节要求（如指定主色号 #2B5B84、双栏尺寸、改为纵向排版等）…"
                      className="w-full rounded-xl border border-stone-200/90 bg-stone-50/60 px-3 py-1.5 text-xs text-stone-800 outline-none transition placeholder:text-stone-400 focus:border-claude-500 focus:bg-white"
                    />
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-[11.5px] text-stone-600">
                      <span className="font-medium text-stone-500">当前搭配：</span>
                      {currentChart && (
                        <span className="rounded-md bg-stone-100 px-2 py-0.5 font-medium text-stone-800">
                          {currentChart.label}
                        </span>
                      )}
                      <span className="rounded-md bg-stone-100 px-2 py-0.5 font-medium text-stone-800">
                        {currentStyle.label}
                      </span>
                      <span className="inline-flex items-center gap-1.5 rounded-md bg-stone-100 px-2 py-0.5 font-medium text-stone-800">
                        <span>{currentPalette.label}</span>
                        <span className="inline-flex items-center gap-0.5">
                          {currentPalette.colors.slice(0, 4).map((hex) => (
                            <span
                              key={hex}
                              className="inline-block h-2.5 w-2.5 rounded-full ring-1 ring-black/10"
                              style={{ backgroundColor: hex }}
                            />
                          ))}
                        </span>
                      </span>
                      {isUsingRecommendation && (
                        <span className="text-[11px] font-medium text-claude-600">· 与 AI 推荐一致</span>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setPopupOpen(false)}
                        className="rounded-xl border border-stone-200/90 bg-white px-3 py-2 text-xs font-medium text-stone-600 transition hover:bg-stone-50 hover:text-stone-900"
                      >
                        暂回对话
                      </button>

                      {onConfirm && (
                        <button
                          type="button"
                          data-testid="visual-picker-confirm-submit"
                          disabled={disabled}
                          onClick={() => handleApplyAndSend(false)}
                          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-stone-900 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-stone-800 disabled:opacity-45"
                        >
                          <Send className="h-3.5 w-3.5" />
                          <span>确定方案并回到对话</span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* High-Resolution Preview Lightbox */}
            {lightbox && (
              <div
                role="dialog"
                aria-modal="true"
                onClick={() => setLightbox(null)}
                className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/70 p-4 backdrop-blur-xs"
              >
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-stone-200 bg-white shadow-2xl"
                >
                  <div className="flex items-start justify-between gap-3 border-b border-stone-200 px-4 py-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h4 className="text-sm font-semibold text-stone-900">{lightbox.title}</h4>
                        {lightbox.badge && (
                          <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10.5px] text-stone-600">
                            {lightbox.badge}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-stone-500">{lightbox.subtitle}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setLightbox(null)}
                      className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-stone-500 transition hover:bg-stone-100 hover:text-stone-900"
                      aria-label="关闭例图预览"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                  <div className="flex flex-1 items-center justify-center overflow-auto bg-stone-50 p-4">
                    <img
                      src={lightbox.image}
                      alt={lightbox.title}
                      className="max-h-[68vh] w-auto rounded-lg border border-stone-200/80 bg-white object-contain shadow-xs"
                    />
                  </div>
                  <div className="flex items-center justify-end gap-2 border-t border-stone-200 bg-white px-4 py-2.5">
                    <button
                      type="button"
                      onClick={() => setLightbox(null)}
                      className="rounded-xl border border-stone-200 px-3 py-1.5 text-xs font-medium text-stone-600 transition hover:bg-stone-50"
                    >
                      关闭
                    </button>
                    {lightbox.onSelect && (
                      <button
                        type="button"
                        onClick={() => {
                          lightbox.onSelect?.();
                          setLightbox(null);
                        }}
                        className="brand-gradient-bg rounded-xl px-3.5 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:opacity-95"
                      >
                        {lightbox.selectLabel || "选用该项"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}
          </>,
          portalTarget.el
        )
      : null;

  return (
    <>
      {inlineConversationCard}
      {popupModal}
    </>
  );
}
