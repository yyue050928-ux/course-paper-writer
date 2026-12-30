import { useCallback, useEffect, useRef, useState } from "react";
import {
  BookMarked,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  PlugZap,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Terminal,
  Trash2,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type {
  AcademicProfile,
  CLIProviderStatus,
  CLIQuotaInfo,
  LLMProviderType,
  ModelSettingsInfo,
} from "../types";
import { AcademicProfilePane } from "./AcademicProfilePane";
import { CLIQuotaOverview, type CLITarget } from "./CLIQuotaOverview";
import { MCPSettingsPane } from "./MCPSettingsPane";

interface Props {
  open: boolean;
  initialSettings: ModelSettingsInfo | null;
  initialTab?: "api" | "cli" | "profile" | "mcp";
  cliQuotas?: Record<CLITarget, CLIQuotaInfo> | null;
  loadingCliQuotas?: boolean;
  onRefreshCliQuotas?: (forceRefresh?: boolean) => Promise<void> | void;
  onProfileUpdated?: (profile: AcademicProfile) => void;
  onNotify?: (msg: string) => void;
  onClose: () => void;
  onSaved: (next: ModelSettingsInfo) => void;
}

const PROVIDER_PRESETS = [
  {
    id: "deepseek",
    label: "DeepSeek",
    baseUrl: "https://api.deepseek.com/v1",
    model: "deepseek-chat",
  },
  {
    id: "qwen",
    label: "通义千问 Qwen",
    baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    model: "qwen-plus",
  },
  {
    id: "kimi",
    label: "Kimi",
    baseUrl: "https://api.moonshot.cn/v1",
    model: "moonshot-v1-32k",
  },
  {
    id: "glm",
    label: "智谱 GLM",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4",
    model: "glm-4-plus",
  },
  {
    id: "siliconflow",
    label: "硅基流动",
    baseUrl: "https://api.siliconflow.cn/v1",
    model: "deepseek-ai/DeepSeek-V3",
  },
  {
    id: "openai",
    label: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
  },
] as const;

const PRESET_URLS = new Set<string>(PROVIDER_PRESETS.map((p) => p.baseUrl));

export function SettingsModal({
  open,
  initialSettings,
  initialTab,
  cliQuotas: externalCliQuotas,
  loadingCliQuotas: externalLoadingCliQuotas,
  onRefreshCliQuotas,
  onProfileUpdated,
  onNotify,
  onClose,
  onSaved,
}: Props) {
  const [modalSection, setModalSection] = useState<"model" | "profile" | "mcp">("model");
  const [backendTab, setBackendTab] = useState<"api" | "cli">("api");
  const [cliProvider, setCliProvider] = useState<CLITarget>("codex_cli");
  const [cliModel, setCliModel] = useState("");
  const [cliStatuses, setCliStatuses] = useState<Record<CLITarget, CLIProviderStatus> | null>(null);
  const [loadingCliStatus, setLoadingCliStatus] = useState(false);
  const [localCliQuotas, setLocalCliQuotas] = useState<Record<CLITarget, CLIQuotaInfo> | null>(null);
  const [localLoadingCliQuotas, setLocalLoadingCliQuotas] = useState(false);

  const [customMode, setCustomMode] = useState(false);
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com/v1");
  const [model, setModel] = useState("deepseek-chat");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [clearLlmKey, setClearLlmKey] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [temperature, setTemperature] = useState(0.3);

  const [showAdvanced, setShowAdvanced] = useState(false);
  const [webProvider, setWebProvider] = useState<"" | "tavily" | "bocha">("");
  const [webKeyInput, setWebKeyInput] = useState("");
  const [clearWebKey, setClearWebKey] = useState(false);
  const [contactEmail, setContactEmail] = useState("");

  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [error, setError] = useState("");

  const baseUrlRef = useRef<HTMLInputElement | null>(null);
  const cliBackendsEnabled = Boolean(initialSettings?.cli_backends_enabled);
  const cliQuotas = externalCliQuotas !== undefined ? externalCliQuotas : localCliQuotas;
  const loadingCliQuotas =
    externalLoadingCliQuotas !== undefined ? externalLoadingCliQuotas : localLoadingCliQuotas;

  const refreshCliStatus = useCallback(async () => {
    if (!cliBackendsEnabled) return;
    setLoadingCliStatus(true);
    try {
      const res = await api.getCliStatus();
      setCliStatuses(res.providers);
    } catch {
      // Keep UI usable even if status probe fails transiently
    } finally {
      setLoadingCliStatus(false);
    }
  }, [cliBackendsEnabled]);

  const refreshCliQuotas = useCallback(
    async (forceRefresh = false) => {
      if (!cliBackendsEnabled) return;
      if (onRefreshCliQuotas) {
        await onRefreshCliQuotas(forceRefresh);
        return;
      }
      setLocalLoadingCliQuotas(true);
      try {
        const res = await api.getCliQuota(forceRefresh);
        setLocalCliQuotas(res.providers);
      } catch {
        // Keep modal usable even if quota fetch fails transiently
      } finally {
        setLocalLoadingCliQuotas(false);
      }
    },
    [cliBackendsEnabled, onRefreshCliQuotas]
  );

  useEffect(() => {
    if (!open) return;
    setModalSection(initialTab === "profile" ? "profile" : initialTab === "mcp" ? "mcp" : "model");
    if (!initialSettings) return;
    const initProvider = initialSettings.llm_provider || "api";
    if (
      initialSettings.cli_backends_enabled &&
      (initialTab === "cli" ||
        initProvider === "codex_cli" ||
        initProvider === "antigravity_cli" ||
        initProvider === "doubao_cli")
    ) {
      setBackendTab(initialTab === "api" ? "api" : "cli");
      if (
        initProvider === "codex_cli" ||
        initProvider === "antigravity_cli" ||
        initProvider === "doubao_cli"
      ) {
        setCliProvider(initProvider);
      }
    } else {
      setBackendTab("api");
    }
    setCliModel(initialSettings.cli_model || "");

    const initUrl = initialSettings.llm_base_url || "https://api.deepseek.com/v1";
    setBaseUrl(initUrl);
    setCustomMode(!PRESET_URLS.has(initUrl.trim()));
    setModel(initialSettings.llm_model || "deepseek-chat");
    setTemperature(initialSettings.llm_temperature ?? 0.3);
    setApiKeyInput("");
    setClearLlmKey(false);
    setShowKey(false);
    setWebProvider(initialSettings.web_search_provider || "");
    setWebKeyInput("");
    setClearWebKey(false);
    setContactEmail(initialSettings.academic_contact_email || "");
    setTestResult(null);
    setError("");
  }, [open, initialSettings, initialTab]);

  useEffect(() => {
    if (open && cliBackendsEnabled && backendTab === "cli" && !cliStatuses && !loadingCliStatus) {
      void refreshCliStatus();
    }
  }, [open, cliBackendsEnabled, backendTab, cliStatuses, loadingCliStatus, refreshCliStatus]);

  useEffect(() => {
    if (open && cliBackendsEnabled && backendTab === "cli" && !cliQuotas && !loadingCliQuotas) {
      void refreshCliQuotas(false);
    }
  }, [open, cliBackendsEnabled, backendTab, cliQuotas, loadingCliQuotas, refreshCliQuotas]);

  if (!open) return null;

  const hasSavedKey = Boolean(initialSettings?.has_user_api_key && !clearLlmKey);
  const isCustomSelected = customMode || !PRESET_URLS.has(baseUrl.trim());
  const activeProvider: LLMProviderType =
    cliBackendsEnabled && backendTab === "cli" ? cliProvider : "api";
  const selectedCliStatus = cliStatuses ? cliStatuses[cliProvider] : null;

  const handleSelectCustom = () => {
    setCustomMode(true);
    setTestResult(null);
    if (PRESET_URLS.has(baseUrl.trim())) {
      setBaseUrl("");
      setModel("");
    }
    setTimeout(() => baseUrlRef.current?.focus(), 0);
  };

  const handleTest = async () => {
    setError("");
    setTestResult(null);
    setTesting(true);
    try {
      const res =
        activeProvider === "api"
          ? await api.testSettings({
              llm_provider: "api",
              llm_api_key: apiKeyInput.trim() || undefined,
              llm_base_url: baseUrl.trim(),
              llm_model: model.trim(),
            })
          : await api.testSettings({
              llm_provider: activeProvider,
              cli_model: cliModel.trim(),
            });
      setTestResult(res);
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : "测试请求失败",
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSaving(true);
    try {
      const payload =
        activeProvider === "api"
          ? {
              llm_provider: "api" as const,
              llm_base_url: baseUrl.trim(),
              llm_model: model.trim(),
              llm_temperature: temperature,
              llm_api_key: apiKeyInput.trim() || undefined,
              clear_llm_api_key: clearLlmKey,
              web_search_provider: webProvider,
              web_search_api_key: webKeyInput.trim() || undefined,
              clear_web_search_api_key: clearWebKey,
              academic_contact_email: contactEmail.trim(),
            }
          : {
              llm_provider: activeProvider,
              cli_model: cliModel.trim(),
              web_search_provider: webProvider,
              web_search_api_key: webKeyInput.trim() || undefined,
              clear_web_search_api_key: clearWebKey,
              academic_contact_email: contactEmail.trim(),
            };
      const updated = await api.saveSettings(payload);
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const renderCliBadge = (st: CLIProviderStatus | undefined) => {
    if (!st) {
      return (
        <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium text-stone-500">
          {loadingCliStatus ? "检测中…" : "待检测"}
        </span>
      );
    }
    if (st.ready) {
      return (
        <span className="rounded-full bg-teal-50 px-2 py-0.5 text-[10px] font-medium text-teal-700 ring-1 ring-teal-200/80">
          已就绪
        </span>
      );
    }
    if (st.installed) {
      return (
        <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-amber-200/80">
          未登录
        </span>
      );
    }
    return (
      <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] font-medium text-stone-500">
        未安装
      </span>
    );
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-stone-900/25 p-4 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="glass-card relative max-h-[90vh] w-full max-w-[620px] overflow-y-auto rounded-3xl p-6 shadow-2xl shadow-claude-900/10">
        {/* Header */}
        <div className="mb-3.5 flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="brand-gradient-bg flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl text-white shadow-sm shadow-claude-300/60">
              {modalSection === "profile" ? (
                <BookMarked className="h-5 w-5" />
              ) : activeProvider === "api" ? (
                <KeyRound className="h-5 w-5" />
              ) : (
                <Terminal className="h-5 w-5" />
              )}
            </div>
            <div>
              <h2 className="text-base font-bold tracking-tight text-stone-900">
                {modalSection === "profile"
                  ? "我的写作档案与避坑提醒"
                  : cliBackendsEnabled
                    ? "大模型连接方式设置"
                    : "大模型与 API Key 设置"}
              </h2>
              <p className="mt-0.5 text-xs text-stone-500">
                {modalSection === "profile"
                  ? "保存专业、常用学科与排版偏好，透明管理跨课程作业的历史易错点提醒"
                  : cliBackendsEnabled
                    ? "支持标准 OpenAI 协议 API Key，或直接调用本机已登录的官方 CLI"
                    : "支持自定义填写任意 OpenAI 协议接口、第三方中转站或本地模型密钥"}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl p-1.5 text-stone-400 transition hover:bg-claude-50 hover:text-stone-700"
            title="关闭"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Top-level Modal Section Switcher: Model Connection vs Academic Profile vs MCP */}
        <div className="mb-4 grid grid-cols-3 gap-1.5 rounded-2xl bg-stone-100/90 p-1 ring-1 ring-stone-200/80">
          <button
            type="button"
            data-testid="settings-model-tab-btn"
            onClick={() => setModalSection("model")}
            className={`flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-semibold transition ${
              modalSection === "model"
                ? "bg-white text-claude-700 shadow-xs ring-1 ring-claude-200/80"
                : "text-stone-600 hover:text-stone-900"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            大模型连接
          </button>
          <button
            type="button"
            data-testid="settings-profile-tab-btn"
            onClick={() => setModalSection("profile")}
            className={`flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-semibold transition ${
              modalSection === "profile"
                ? "bg-white text-claude-700 shadow-xs ring-1 ring-claude-200/80"
                : "text-stone-600 hover:text-stone-900"
            }`}
          >
            <BookMarked className="h-3.5 w-3.5" />
            写作档案
          </button>
          <button
            type="button"
            data-testid="settings-mcp-tab-btn"
            onClick={() => setModalSection("mcp")}
            className={`flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-semibold transition ${
              modalSection === "mcp"
                ? "bg-white text-claude-700 shadow-xs ring-1 ring-claude-200/80"
                : "text-stone-600 hover:text-stone-900"
            }`}
          >
            <PlugZap className="h-3.5 w-3.5" />
            MCP 扩展
          </button>
        </div>

        {modalSection === "profile" ? (
          <AcademicProfilePane onProfileUpdated={onProfileUpdated} onNotify={onNotify} />
        ) : modalSection === "mcp" ? (
          <MCPSettingsPane />
        ) : (
          <>

        {/* Desktop-only Mode Switcher: API Key vs Official Local CLI */}
        {cliBackendsEnabled && (
          <div className="mb-4 grid grid-cols-2 gap-1.5 rounded-2xl bg-stone-100/85 p-1 ring-1 ring-stone-200/80">
            <button
              type="button"
              onClick={() => {
                setBackendTab("api");
                setTestResult(null);
                setError("");
              }}
              className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold transition ${
                backendTab === "api"
                  ? "bg-white text-claude-700 shadow-2xs ring-1 ring-claude-200/60"
                  : "text-stone-500 hover:text-stone-800"
              }`}
            >
              <KeyRound className="h-3.5 w-3.5" />
              API Key 模式
            </button>
            <button
              type="button"
              onClick={() => {
                setBackendTab("cli");
                setTestResult(null);
                setError("");
              }}
              className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-semibold transition ${
                backendTab === "cli"
                  ? "bg-white text-claude-700 shadow-2xs ring-1 ring-claude-200/60"
                  : "text-stone-500 hover:text-stone-800"
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              本地官方 CLI
              <span className="rounded-full bg-claude-50 px-1.5 py-0.5 text-[10px] font-medium text-claude-600">
                桌面版
              </span>
            </button>
          </div>
        )}

        <form onSubmit={handleSave} className="space-y-4">
          {activeProvider === "api" ? (
            <>
              {/* Provider Presets + Explicit Custom Mode */}
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold text-stone-600">
                  <Sparkles className="h-3.5 w-3.5 text-claude-500" />
                  选择服务商预设或自定义接口
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {PROVIDER_PRESETS.map((preset) => {
                    const selected = !customMode && baseUrl.trim() === preset.baseUrl;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        onClick={() => {
                          setCustomMode(false);
                          setBaseUrl(preset.baseUrl);
                          setModel(preset.model);
                          setTestResult(null);
                        }}
                        className={`rounded-xl px-2.5 py-1.5 text-xs font-medium transition ${
                          selected
                            ? "bg-claude-50 text-claude-700 ring-1 ring-claude-300"
                            : "border border-stone-200/80 bg-white/80 text-stone-600 hover:border-claude-200 hover:text-claude-700"
                        }`}
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                  <button
                    type="button"
                    onClick={handleSelectCustom}
                    className={`inline-flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-medium transition ${
                      isCustomSelected
                        ? "bg-claude-50 text-claude-700 ring-1 ring-claude-300"
                        : "border border-dashed border-claude-200 bg-white/80 text-claude-600 hover:border-claude-300 hover:bg-claude-50/50"
                    }`}
                  >
                    <Wrench className="h-3 w-3" />
                    自定义接口
                  </button>
                </div>
                {isCustomSelected && (
                  <div className="mt-2 rounded-xl border border-amber-200/70 bg-amber-50/60 px-3 py-1.5 text-[11px] text-amber-900">
                    可填写任意 OpenAI 兼容中转站、校内大模型网关或本地 Ollama（如{" "}
                    <span className="font-mono">http://localhost:11434/v1</span>，Key 填{" "}
                    <span className="font-mono">ollama</span>）。
                  </div>
                )}
              </div>

              {/* Primary Custom API Key Input */}
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <label className="text-xs font-semibold text-stone-800">自定义 API Key</label>
                  {apiKeyInput.trim() ? (
                    <span className="rounded-full bg-claude-50 px-2 py-0.5 text-[11px] font-medium text-claude-700 ring-1 ring-claude-200/80">
                      待保存新密钥
                    </span>
                  ) : hasSavedKey ? (
                    <div className="flex items-center gap-2 text-[11px]">
                      <span className="rounded-full bg-teal-50 px-2 py-0.5 font-mono text-teal-700 ring-1 ring-teal-200/70">
                        已保存 {initialSettings?.llm_api_key_masked}
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setClearLlmKey(true);
                          setApiKeyInput("");
                        }}
                        className="inline-flex items-center gap-0.5 text-stone-400 transition hover:text-rose-500"
                        title="清除已保存的 API Key"
                      >
                        <Trash2 className="h-3 w-3" />
                        清除
                      </button>
                    </div>
                  ) : initialSettings?.has_server_api_key ? (
                    <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[11px] text-stone-600">
                      已继承环境默认 Key
                    </span>
                  ) : (
                    <span className="text-[11px] text-claude-600">尚未配置，请填写下方 API Key</span>
                  )}
                </div>
                <div className="relative">
                  <input
                    type={showKey ? "text" : "password"}
                    value={apiKeyInput}
                    onChange={(e) => {
                      setApiKeyInput(e.target.value);
                      if (e.target.value.trim()) setClearLlmKey(false);
                    }}
                    placeholder={
                      hasSavedKey
                        ? "留空则保留已存密钥；直接粘贴新 API Key 即可覆盖"
                        : "粘贴你的 API Key（如 sk-...，支持任意兼容平台密钥）"
                    }
                    className="w-full rounded-xl border border-claude-300/80 bg-white py-2.5 pr-10 pl-3.5 text-xs font-mono text-stone-800 outline-none transition focus:border-claude-500 focus:ring-2 focus:ring-claude-200/70"
                  />
                  <button
                    type="button"
                    onClick={() => setShowKey((v) => !v)}
                    className="absolute top-1/2 right-2.5 -translate-y-1/2 text-stone-400 hover:text-claude-600"
                    title={showKey ? "隐藏密钥" : "显示密钥"}
                  >
                    {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              {/* Base URL */}
              <div>
                <label className="mb-1 block text-xs font-medium text-stone-700">API Base URL</label>
                <input
                  ref={baseUrlRef}
                  required
                  type="url"
                  value={baseUrl}
                  onChange={(e) => {
                    const next = e.target.value;
                    setBaseUrl(next);
                    setCustomMode(!PRESET_URLS.has(next.trim()));
                  }}
                  placeholder="https://api.deepseek.com/v1 或自定义中转地址"
                  className="w-full rounded-xl border border-claude-200/80 bg-white/90 px-3.5 py-2 text-xs font-mono text-stone-800 outline-none transition focus:border-claude-400 focus:ring-2 focus:ring-claude-200/60"
                />
              </div>

              {/* Model + Temperature */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-xs font-medium text-stone-700">模型名称（可自由修改）</label>
                  <input
                    required
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                    placeholder="如 deepseek-chat / qwen-plus / gpt-4o / claude-sonnet-4"
                    className="w-full rounded-xl border border-claude-200/80 bg-white/90 px-3.5 py-2 text-xs font-mono text-stone-800 outline-none transition focus:border-claude-400 focus:ring-2 focus:ring-claude-200/60"
                  />
                </div>
                <div>
                  <div className="mb-1 flex items-center justify-between text-xs font-medium text-stone-700">
                    <span>严谨度</span>
                    <span className="font-mono text-claude-600">{temperature.toFixed(1)}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.1}
                    value={temperature}
                    onChange={(e) => setTemperature(parseFloat(e.target.value))}
                    className="mt-2 w-full accent-claude-500"
                  />
                </div>
              </div>
            </>
          ) : (
            /* Local Official CLI Panel (Desktop Only) */
            <div className="space-y-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-stone-800">选择本机已安装的官方 CLI</span>
                <button
                  type="button"
                  disabled={loadingCliStatus}
                  onClick={() => void refreshCliStatus()}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-claude-600 transition hover:bg-claude-50 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3 w-3 ${loadingCliStatus ? "animate-spin" : ""}`} />
                  {loadingCliStatus ? "检测中…" : "重新检测"}
                </button>
              </div>

              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                {(
                  [
                    {
                      id: "codex_cli" as const,
                      title: "OpenAI Codex CLI",
                      cmd: "codex",
                      desc: "调用官方 codex exec + 沙箱 + MCP 桥接",
                    },
                    {
                      id: "antigravity_cli" as const,
                      title: "Google Antigravity CLI",
                      cmd: "agy",
                      desc: "调用官方 agy stream-json + 沙箱 + MCP 桥接",
                    },
                    {
                      id: "doubao_cli" as const,
                      title: "豆包 CLI",
                      cmd: "doubao",
                      desc: "调用官方 doubao CLI，复用豆包客户端账号额度",
                    },
                  ] as const
                ).map((item) => {
                  const active = cliProvider === item.id;
                  const st = cliStatuses?.[item.id];
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setCliProvider(item.id);
                        setCliModel("");
                        setTestResult(null);
                      }}
                      className={`flex flex-col items-start rounded-2xl border p-3 text-left transition ${
                        active
                          ? "border-claude-400 bg-claude-50/70 ring-1 ring-claude-300/80"
                          : "border-stone-200/85 bg-white/80 hover:border-claude-200 hover:bg-white"
                      }`}
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <span className="text-xs font-bold text-stone-900">{item.title}</span>
                        {renderCliBadge(st)}
                      </div>
                      <div className="mt-1 font-mono text-[10px] text-stone-500">
                        {st?.version || item.cmd}
                      </div>
                      <div className="mt-1.5 text-[11px] leading-snug text-stone-600">
                        {st?.status_detail || item.desc}
                      </div>
                      {cliQuotas?.[item.id]?.available && cliQuotas[item.id].summary && (
                        <div className="mt-1.5 w-full truncate rounded-lg bg-white/80 px-2 py-0.5 font-mono text-[10px] text-claude-700 ring-1 ring-stone-200/70">
                          余量：{cliQuotas[item.id].summary}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>

              {/* Official CLI Quota Remaining Overview */}
              <CLIQuotaOverview
                quotas={cliQuotas}
                loading={loadingCliQuotas}
                selectedProvider={cliProvider}
                onSelectProvider={(p) => {
                  setCliProvider(p);
                  setCliModel("");
                  setTestResult(null);
                }}
                onRefresh={() => void refreshCliQuotas(true)}
              />

              {/* Install / Login Guidance when selected CLI is not ready */}
              {selectedCliStatus && !selectedCliStatus.ready && (
                <div className="rounded-xl border border-amber-200/80 bg-amber-50/75 px-3.5 py-2.5 text-[11px] leading-relaxed text-amber-950">
                  <div className="font-semibold">
                    {selectedCliStatus.installed ? "请先在终端完成官方登录" : "请先在本机安装官方 CLI"}
                  </div>
                  {!selectedCliStatus.installed && selectedCliStatus.install_hint && (
                    <div className="mt-1">
                      安装命令：<code className="rounded bg-white/90 px-1.5 py-0.5 font-mono">{selectedCliStatus.install_hint}</code>
                    </div>
                  )}
                  {selectedCliStatus.login_hint && (
                    <div className="mt-1">
                      登录命令：<code className="rounded bg-white/90 px-1.5 py-0.5 font-mono">{selectedCliStatus.login_hint}</code>
                      （登录完成后点击上方「重新检测」）
                    </div>
                  )}
                </div>
              )}

              {/* Optional CLI Model Override */}
              <div>
                <label className="mb-1 block text-xs font-medium text-stone-700">
                  指定模型（选填，留空则沿用官方 CLI 默认模型）
                </label>
                {selectedCliStatus && selectedCliStatus.models.length > 0 ? (
                  <select
                    value={cliModel}
                    onChange={(e) => {
                      setCliModel(e.target.value);
                      setTestResult(null);
                    }}
                    className="w-full rounded-xl border border-claude-200/80 bg-white px-3 py-2 text-xs text-stone-800 outline-none focus:border-claude-400 focus:ring-2 focus:ring-claude-200/60"
                  >
                    <option value="">
                      默认（沿用{" "}
                      {cliProvider === "codex_cli"
                        ? "codex"
                        : cliProvider === "doubao_cli"
                          ? "doubao"
                          : "agy"}{" "}
                      当前模型）
                    </option>
                    {cliModel &&
                      !selectedCliStatus.models.some((m) => m.id === cliModel) && (
                        <option value={cliModel}>{cliModel} (自定义)</option>
                      )}
                    {selectedCliStatus.models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.label !== m.id ? `${m.label} (${m.id})` : m.id}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    value={cliModel}
                    onChange={(e) => {
                      setCliModel(e.target.value);
                      setTestResult(null);
                    }}
                    placeholder={
                      cliProvider === "codex_cli"
                        ? "留空使用本机 codex 默认模型（如 gpt-5.4 / o3）"
                        : cliProvider === "doubao_cli"
                          ? "留空使用本机 doubao 默认模型（可先点「重新检测」加载列表）"
                          : "留空使用本机 agy 默认模型（可先点「重新检测」加载列表）"
                    }
                    className="w-full rounded-xl border border-claude-200/80 bg-white/90 px-3.5 py-2 text-xs font-mono text-stone-800 outline-none transition focus:border-claude-400 focus:ring-2 focus:ring-claude-200/60"
                  />
                )}
              </div>

              {/* Anti-ban & Sandbox Compliance Callout */}
              <div className="flex items-start gap-2 rounded-xl border border-teal-200/75 bg-teal-50/60 px-3 py-2.5 text-[11px] leading-relaxed text-teal-900">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600" />
                <span>
                  <strong>合规与低风险护栏：</strong>
                  仅在本地桌面端单人交互运行，直接调用您本机未修改的官方 CLI 二进制；
                  <strong>不读取、不中转、不伪造任何账号凭证</strong>。本项目的文献检索、引文核验、数据剖析与
                  Word/PPT 导出均通过标准本地 MCP 挂载，工作目录锁定在当前会话隔离沙箱内。
                </span>
              </div>
            </div>
          )}

          {/* Collapsible Advanced Settings */}
          <div className="rounded-2xl border border-stone-200/85 bg-white/60 px-3.5 py-2.5">
            <button
              type="button"
              onClick={() => setShowAdvanced((v) => !v)}
              className="flex w-full items-center justify-between text-xs font-medium text-stone-600"
            >
              <span>进阶选配：联网检索（Tavily / Bocha）与学术检索邮箱</span>
              {showAdvanced ? (
                <ChevronDown className="h-4 w-4 text-stone-400" />
              ) : (
                <ChevronRight className="h-4 w-4 text-stone-400" />
              )}
            </button>

            {showAdvanced && (
              <div className="mt-3 space-y-3 border-t border-stone-200/80 pt-3">
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-stone-600">
                      联网引擎
                    </label>
                    <select
                      value={webProvider}
                      onChange={(e) => setWebProvider(e.target.value as "" | "tavily" | "bocha")}
                      className="w-full rounded-xl border border-claude-200/80 bg-white px-2.5 py-2 text-xs text-stone-700 outline-none focus:border-claude-400"
                    >
                      <option value="">暂不启用</option>
                      <option value="tavily">Tavily</option>
                      <option value="bocha">博查 Bocha</option>
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <div className="mb-1 flex items-center justify-between">
                      <label className="text-[11px] font-medium text-stone-600">联网检索 API Key</label>
                      {initialSettings?.has_web_search_key && !clearWebKey && (
                        <button
                          type="button"
                          onClick={() => {
                            setClearWebKey(true);
                            setWebKeyInput("");
                          }}
                          className="text-[10px] text-stone-400 hover:text-rose-500"
                        >
                          清除已存 Key
                        </button>
                      )}
                    </div>
                    <input
                      type="password"
                      value={webKeyInput}
                      onChange={(e) => {
                        setWebKeyInput(e.target.value);
                        if (e.target.value.trim()) setClearWebKey(false);
                      }}
                      placeholder={
                        initialSettings?.has_web_search_key && !clearWebKey
                          ? `已保存 ${initialSettings.web_search_api_key_masked}`
                          : "可选，用于检索最新技术文档与国家标准"
                      }
                      className="w-full rounded-xl border border-claude-200/80 bg-white px-3 py-2 text-xs font-mono text-stone-800 outline-none focus:border-claude-400"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-medium text-stone-600">
                    学术文献高速通道邮箱（OpenAlex / CrossRef Polite Pool，选填）
                  </label>
                  <input
                    type="email"
                    value={contactEmail}
                    onChange={(e) => setContactEmail(e.target.value)}
                    placeholder="student@university.edu.cn"
                    className="w-full rounded-xl border border-claude-200/80 bg-white px-3 py-2 text-xs text-stone-800 outline-none focus:border-claude-400"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Privacy Notice (API mode) */}
          {activeProvider === "api" && (
            <div className="flex items-start gap-2 rounded-xl bg-stone-100/75 px-3 py-2 text-[11px] leading-relaxed text-claude-700/90">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-claude-500" />
              <span>
                你的 API Key 仅存储在本地数据库（或当前账号独立配置）中，接口不会明文回传，保存后即可连接对应大模型开始写作。
              </span>
            </div>
          )}

          {/* Test Result Banner */}
          {testResult && (
            <div
              className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
                testResult.ok
                  ? "border-teal-200 bg-teal-50/90 text-teal-800"
                  : "border-rose-200 bg-rose-50/90 text-rose-700"
              }`}
            >
              {testResult.ok ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-teal-500" />
              ) : (
                <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />
              )}
              <span className="break-all">{testResult.message}</span>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-600">
              {error}
            </div>
          )}

          {/* Footer Actions */}
          <div className="flex items-center justify-between gap-2 pt-1">
            <button
              type="button"
              disabled={testing || saving}
              onClick={() => void handleTest()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-claude-200 bg-white/90 px-3.5 py-2 text-xs font-semibold text-claude-700 transition hover:border-claude-300 hover:bg-claude-50 disabled:opacity-50"
            >
              {testing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <PlugZap className="h-3.5 w-3.5 text-claude-500" />
              )}
              {testing ? "检测中…" : activeProvider === "api" ? "测试连通性" : "检测 CLI 状态"}
            </button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl px-3.5 py-2 text-xs font-medium text-stone-500 transition hover:bg-stone-100 hover:text-stone-800"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={saving}
                className="brand-gradient-bg inline-flex items-center gap-1.5 rounded-xl px-5 py-2 text-xs font-semibold text-white shadow-sm shadow-claude-300/50 transition hover:opacity-95 disabled:opacity-50"
              >
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                保存配置
              </button>
            </div>
          </div>
        </form>
          </>
        )}
      </div>
    </div>
  );
}
