import { useMemo, useState } from "react";
import { Check, CheckCircle2, Layers, Palette, Send, Sparkles, Wand2 } from "lucide-react";

export interface PalettePreset {
  id: string;
  label: string;
  colors: string[];
  description: string;
  badge?: string;
}

export interface StyleOption {
  id: string;
  label: string;
  description: string;
  tag?: string;
  recommended?: boolean;
}

export interface ChartTypeOption {
  id: string;
  label: string;
  description: string;
  tag?: string;
  recommended?: boolean;
}

export interface VisualPickerSpec {
  title?: string;
  figure_name?: string;
  summary?: string;
  ai_recommendation?: {
    chart_type?: string;
    style?: string;
    palette?: string;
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
  },
  okabe_ito: {
    id: "okabe_ito",
    label: "Okabe-Ito 色盲经典",
    colors: ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"],
    description: "国际顶刊公认色盲安全色板，多组数据对比辨识度最高",
    badge: "色盲安全",
  },
  nature_npg: {
    id: "nature_npg",
    label: "Nature NPG 顶刊冷暖",
    colors: ["#E64B35", "#4DBBD5", "#00A087", "#3C5488", "#F39B7F", "#8491B4"],
    description: "冷暖对比克制且具视觉焦点，适合实验对照、消融与生医/理工图表",
    badge: "顶刊冷暖",
  },
  muted_morandi: {
    id: "muted_morandi",
    label: "低饱和莫兰迪",
    colors: ["#4E79A7", "#F28E2B", "#59A14F", "#B07AA1", "#76B7B2", "#E15759"],
    description: "柔和沉稳耐看，适合经管社科、多系列趋势图与长篇课程论文",
    badge: "柔和耐看",
  },
  science_aaas: {
    id: "science_aaas",
    label: "Science AAAS 沉稳",
    colors: ["#3B4992", "#EE0000", "#008B45", "#631879", "#008280", "#BB0021"],
    description: "庄重经典科研配色，对比鲜明，适合正式答辩与硬核性能基准",
    badge: "经典沉稳",
  },
  grayscale_print: {
    id: "grayscale_print",
    label: "黑白打印高对比",
    colors: ["#111111", "#525252", "#878787", "#BDBDBD", "#333333", "#737373"],
    description: "纯灰度高对比与线型双编码，纸质黑白打印零失真",
    badge: "黑白打印",
  },
};

export const DEFAULT_STYLE_OPTIONS: StyleOption[] = [
  {
    id: "course",
    label: "课程论文清爽风",
    tag: "course",
    description: "无衬线清晰排版、适中字号与留白，Word 嵌入与屏幕阅读皆宜",
  },
  {
    id: "zh_core",
    label: "中文核心期刊风",
    tag: "zh_core",
    description: "宋体正文 + Times New Roman 数字混排，严谨克制的传统学术质感",
  },
  {
    id: "ieee",
    label: "IEEE 工程框线风",
    tag: "ieee",
    description: "紧凑严谨、细实线框与精确刻度，适合系统架构与性能压测图",
  },
  {
    id: "nature",
    label: "Nature 顶刊极简风",
    tag: "nature",
    description: "去冗余网格、轻量刻度线与高信息密度，突出主结论对比",
  },
  {
    id: "pastel_airy",
    label: "现代柔彩汇报风",
    tag: "pastel-airy",
    description: "浅底卡片容器与轻盈层次，适合概念框架图与课堂答辩 PPT",
  },
];

export function detectPalettePresetFromText(text: string): PalettePreset | null {
  const lower = text.toLowerCase();
  const matchers: Array<[string, RegExp]> = [
    ["academic_blue_violet", /academic_blue_violet|冰川蓝紫|学术蓝紫|蓝紫/i],
    ["okabe_ito", /okabe_ito|okabe-ito|色盲经典|色盲安全/i],
    ["nature_npg", /nature_npg|nature\s*npg|顶刊冷暖/i],
    ["muted_morandi", /muted_morandi|莫兰迪|低饱和灰蓝|低饱和/i],
    ["science_aaas", /science_aaas|science\s*aaas/i],
    ["grayscale_print", /grayscale_print|黑白打印|黑白线框|灰度/i],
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
  disabled?: boolean;
  initiallyCollapsed?: boolean;
  onConfirm?: (promptText: string) => void;
}

type TabKey = "chart_type" | "style" | "palette";

export function VisualPickerCard({
  spec,
  disabled = false,
  initiallyCollapsed = false,
  onConfirm,
}: Props) {
  const chartTypes = useMemo<ChartTypeOption[]>(() => {
    const list = Array.isArray(spec.chart_types)
      ? spec.chart_types.filter((x) => x && typeof x.id === "string" && x.id.trim())
      : [];
    return list;
  }, [spec.chart_types]);

  const styles = useMemo<StyleOption[]>(() => {
    const list = Array.isArray(spec.styles)
      ? spec.styles.filter((x) => x && typeof x.id === "string" && x.id.trim())
      : [];
    return list.length > 0 ? list : DEFAULT_STYLE_OPTIONS;
  }, [spec.styles]);

  const palettes = useMemo<Array<PalettePreset & { recommended?: boolean }>>(() => {
    const rawList = Array.isArray(spec.palettes)
      ? spec.palettes.filter((x) => x && typeof x.id === "string" && x.id.trim())
      : [];
    if (rawList.length === 0) {
      return Object.values(ACADEMIC_PALETTE_PRESETS);
    }
    return rawList.map((item) => {
      const preset = ACADEMIC_PALETTE_PRESETS[item.id];
      return {
        id: item.id,
        label: item.label || preset?.label || item.id,
        colors:
          Array.isArray(item.colors) && item.colors.length >= 2
            ? item.colors
            : preset?.colors || ACADEMIC_PALETTE_PRESETS.okabe_ito.colors,
        description: item.description || preset?.description || "学术可视化配色方案",
        badge: preset?.badge,
        recommended: item.recommended,
      };
    });
  }, [spec.palettes]);

  const recChartId = useMemo(() => {
    if (chartTypes.length === 0) return "";
    const rec = spec.ai_recommendation?.chart_type;
    if (rec && chartTypes.some((c) => c.id === rec)) return rec;
    const marked = chartTypes.find((c) => c.recommended);
    return marked?.id || chartTypes[0].id;
  }, [chartTypes, spec.ai_recommendation]);

  const recStyleId = useMemo(() => {
    const rec = spec.ai_recommendation?.style;
    if (rec && styles.some((s) => s.id === rec)) return rec;
    const marked = styles.find((s) => s.recommended);
    return marked?.id || styles[0].id;
  }, [styles, spec.ai_recommendation]);

  const recPaletteId = useMemo(() => {
    const rec = spec.ai_recommendation?.palette;
    if (rec && palettes.some((p) => p.id === rec)) return rec;
    const marked = palettes.find((p) => p.recommended);
    return marked?.id || palettes[0].id;
  }, [palettes, spec.ai_recommendation]);

  const [activeTab, setActiveTab] = useState<TabKey>(chartTypes.length > 0 ? "style" : "style");
  const [selectedChartId, setSelectedChartId] = useState<string>(recChartId);
  const [selectedStyleId, setSelectedStyleId] = useState<string>(recStyleId);
  const [selectedPaletteId, setSelectedPaletteId] = useState<string>(recPaletteId);
  const [customNote, setCustomNote] = useState("");
  const [submittedSummary, setSubmittedSummary] = useState<string>("");
  const [collapsedHistory, setCollapsedHistory] = useState<boolean>(initiallyCollapsed);

  const currentChart = chartTypes.find((c) => c.id === selectedChartId) || chartTypes[0];
  const currentStyle = styles.find((s) => s.id === selectedStyleId) || styles[0];
  const currentPalette = palettes.find((p) => p.id === selectedPaletteId) || palettes[0];

  const recChartObj = chartTypes.find((c) => c.id === recChartId);
  const recStyleObj = styles.find((s) => s.id === recStyleId);
  const recPaletteObj = palettes.find((p) => p.id === recPaletteId);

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
    const figLabel = spec.figure_name ? `【${spec.figure_name}】` : "";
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
    const text = buildReplyText(cObj, sObj, pObj, useRecommended ? "" : customNote);
    const shortLabel = [cObj?.label, sObj.label, pObj.label].filter(Boolean).join(" · ");
    setSubmittedSummary(shortLabel);
    onConfirm(text);
  };

  const tabs: Array<{ key: TabKey; label: string; valueHint: string; icon: typeof Palette }> = [
    ...(chartTypes.length > 0
      ? [
          {
            key: "chart_type" as TabKey,
            label: "图的类型",
            valueHint: currentChart?.label || "",
            icon: Layers,
          },
        ]
      : []),
    {
      key: "style",
      label: "视觉风格",
      valueHint: currentStyle.label,
      icon: Wand2,
    },
    {
      key: "palette",
      label: "颜色搭配",
      valueHint: currentPalette.label,
      icon: Palette,
    },
  ];

  if (submittedSummary || collapsedHistory) {
    return (
      <div className="my-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-claude-200/80 bg-claude-50/75 px-4 py-2.5 text-xs text-claude-800">
        <div className="flex flex-wrap items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-claude-500" />
          <span className="font-semibold">
            {submittedSummary
              ? `已选定${spec.figure_name ? ` ${spec.figure_name}` : "绘图方案"}：`
              : `${spec.figure_name ? `${spec.figure_name} ` : ""}风格与配色选项卡（已响应）`}
          </span>
          {submittedSummary && <span>{submittedSummary}</span>}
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
          onClick={() => {
            setSubmittedSummary("");
            setCollapsedHistory(false);
          }}
          className="rounded-lg border border-claude-200 bg-white/90 px-2.5 py-1 text-[11px] font-medium text-claude-700 transition hover:bg-white"
        >
          {submittedSummary ? "重新调整" : "展开重选风格/配色"}
        </button>
      </div>
    );
  }

  return (
    <div className="not-prose my-4 overflow-hidden rounded-2xl border border-claude-200/90 bg-gradient-to-br from-white via-[#fcfbf8] to-claude-50/50 shadow-sm">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-200/80 bg-white/80 px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="brand-gradient-bg inline-flex h-6 w-6 items-center justify-center rounded-lg text-white shadow-xs">
            <Palette className="h-3.5 w-3.5" />
          </span>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[13px] font-semibold text-stone-900">
                {spec.title || "绘图风格与颜色搭配选择"}
              </span>
              {spec.figure_name && (
                <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[11px] font-medium text-stone-600">
                  {spec.figure_name}
                </span>
              )}
            </div>
            {spec.summary && (
              <p className="mt-0.5 text-[11.5px] leading-snug text-stone-500">{spec.summary}</p>
            )}
          </div>
        </div>
        <span className="rounded-full bg-claude-100/90 px-2.5 py-0.5 text-[11px] font-medium text-claude-700">
          自由搭配 · 绘前确认
        </span>
      </div>

      {/* AI Smart Recommendation Banner */}
      <div className="border-b border-claude-200/60 bg-gradient-to-r from-claude-50/90 via-amber-50/45 to-white px-4 py-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1.5">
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
            <p className="text-[12px] leading-relaxed text-stone-600">
              {spec.ai_recommendation?.reason ||
                "结合当前学科属性、图表承载信息量与 Word/打印双场景可读性，优先推荐该组合以兼顾学术专业度与视觉层次。"}
            </p>
          </div>

          {onConfirm && (
            <button
              type="button"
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

      {/* Interactive Tabs */}
      <div className="px-4 pt-3">
        <div
          role="tablist"
          aria-label="绘图配置选项卡"
          className="inline-flex w-full flex-wrap gap-1.5 rounded-xl bg-stone-100/90 p-1"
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
                className={`flex min-w-[110px] flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  active
                    ? "bg-white text-stone-900 shadow-xs ring-1 ring-stone-200/80"
                    : "text-stone-600 hover:bg-white/50 hover:text-stone-900"
                }`}
              >
                <Icon className={`h-3.5 w-3.5 ${active ? "text-claude-600" : "text-stone-400"}`} />
                <span>{tab.label}</span>
                {tab.key === "palette" ? (
                  <span className="ml-0.5 inline-flex items-center gap-0.5">
                    {currentPalette.colors.slice(0, 3).map((hex) => (
                      <span
                        key={hex}
                        className="inline-block h-2 w-2 rounded-full ring-1 ring-black/10"
                        style={{ backgroundColor: hex }}
                      />
                    ))}
                  </span>
                ) : (
                  <span className="max-w-[84px] truncate rounded bg-stone-100 px-1.5 py-0.5 text-[10px] text-stone-500">
                    {tab.valueHint}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {/* Tab Panel: Chart Type */}
        {activeTab === "chart_type" && chartTypes.length > 0 && (
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {chartTypes.map((ct) => {
              const selected = ct.id === selectedChartId;
              const isRec = ct.id === recChartId;
              return (
                <button
                  key={ct.id}
                  type="button"
                  onClick={() => setSelectedChartId(ct.id)}
                  className={`flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition ${
                    selected
                      ? "border-claude-500 bg-claude-50/70 ring-1 ring-claude-400/50"
                      : "border-stone-200/90 bg-white hover:border-claude-300 hover:bg-stone-50/70"
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-semibold text-stone-900">{ct.label}</span>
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
                  <p className="text-[11.5px] leading-relaxed text-stone-500">{ct.description}</p>
                </button>
              );
            })}
          </div>
        )}

        {/* Tab Panel: Visual Style */}
        {activeTab === "style" && (
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {styles.map((st) => {
              const selected = st.id === selectedStyleId;
              const isRec = st.id === recStyleId;
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => setSelectedStyleId(st.id)}
                  className={`flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition ${
                    selected
                      ? "border-claude-500 bg-claude-50/70 ring-1 ring-claude-400/50"
                      : "border-stone-200/90 bg-white hover:border-claude-300 hover:bg-stone-50/70"
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-semibold text-stone-900">{st.label}</span>
                      {st.tag && (
                        <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] text-stone-500">
                          {st.tag}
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
                  <p className="text-[11.5px] leading-relaxed text-stone-500">{st.description}</p>
                </button>
              );
            })}
          </div>
        )}

        {/* Tab Panel: Color Palette */}
        {activeTab === "palette" && (
          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {palettes.map((pal) => {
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
        )}

        {/* Optional Custom Input */}
        {spec.allow_custom_input !== false && (
          <div className="mt-3">
            <input
              type="text"
              value={customNote}
              onChange={(e) => setCustomNote(e.target.value)}
              placeholder="可选：补充细节要求（如指定主色号 #2B5B84、双栏尺寸、改为纵向排版等）…"
              className="w-full rounded-xl border border-stone-200/90 bg-white px-3 py-2 text-xs text-stone-800 outline-none transition placeholder:text-stone-400 focus:border-claude-500"
            />
          </div>
        )}
      </div>

      {/* Live Selection Footer */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-stone-200/80 bg-white/85 px-4 py-2.5">
        <div className="flex min-w-0 flex-wrap items-center gap-2 text-[11.5px] text-stone-600">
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

        {onConfirm && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => handleApplyAndSend(false)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-stone-900 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-stone-800 disabled:opacity-45"
          >
            <Send className="h-3.5 w-3.5" />
            <span>确认所选方案并绘图</span>
          </button>
        )}
      </div>
    </div>
  );
}
