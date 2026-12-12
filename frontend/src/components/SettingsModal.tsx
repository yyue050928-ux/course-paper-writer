import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  PlugZap,
  ShieldCheck,
  Sparkles,
  Trash2,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type { ModelSettingsInfo } from "../types";

interface Props {
  open: boolean;
  initialSettings: ModelSettingsInfo | null;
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

export function SettingsModal({ open, initialSettings, onClose, onSaved }: Props) {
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

  useEffect(() => {
    if (!open || !initialSettings) return;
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
  }, [open, initialSettings]);

  if (!open) return null;

  const hasSavedKey = Boolean(initialSettings?.has_user_api_key && !clearLlmKey);
  const isCustomSelected = customMode || !PRESET_URLS.has(baseUrl.trim());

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
      const res = await api.testSettings({
        llm_api_key: apiKeyInput.trim() || undefined,
        llm_base_url: baseUrl.trim(),
        llm_model: model.trim(),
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
      const updated = await api.saveSettings({
        llm_base_url: baseUrl.trim(),
        llm_model: model.trim(),
        llm_temperature: temperature,
        llm_api_key: apiKeyInput.trim() || undefined,
        clear_llm_api_key: clearLlmKey,
        web_search_provider: webProvider,
        web_search_api_key: webKeyInput.trim() || undefined,
        clear_web_search_api_key: clearWebKey,
        academic_contact_email: contactEmail.trim(),
      });
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/25 p-4 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="glass-card relative max-h-[90vh] w-full max-w-[550px] overflow-y-auto rounded-3xl p-6 shadow-2xl shadow-violet-900/10">
        {/* Header */}
        <div className="mb-5 flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="brand-gradient-bg flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl text-white shadow-sm shadow-violet-300/60">
              <KeyRound className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold tracking-tight text-slate-900">大模型与 API Key 设置</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                支持自定义填写任意 OpenAI 协议接口、第三方中转站或本地模型密钥
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl p-1.5 text-slate-400 transition hover:bg-violet-50 hover:text-slate-700"
            title="关闭"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Provider Presets + Explicit Custom Mode */}
        <div className="mb-4">
          <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold text-slate-600">
            <Sparkles className="h-3.5 w-3.5 text-pink-500" />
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
                      ? "bg-gradient-to-r from-blue-50 via-violet-50 to-pink-50 text-violet-700 ring-1 ring-violet-300"
                      : "border border-violet-100 bg-white/80 text-slate-600 hover:border-violet-200 hover:text-violet-700"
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
                  ? "bg-gradient-to-r from-blue-50 via-violet-50 to-pink-50 text-violet-700 ring-1 ring-violet-300"
                  : "border border-dashed border-violet-200 bg-white/80 text-violet-600 hover:border-violet-300 hover:bg-violet-50/50"
              }`}
            >
              <Wrench className="h-3 w-3" />
              自定义接口
            </button>
          </div>
          {isCustomSelected && (
            <div className="mt-2 rounded-xl border border-blue-100 bg-blue-50/50 px-3 py-1.5 text-[11px] text-blue-700">
              可填写任意 OpenAI 兼容中转站、校内大模型网关或本地 Ollama（如{" "}
              <span className="font-mono">http://localhost:11434/v1</span>，Key 填{" "}
              <span className="font-mono">ollama</span>）。
            </div>
          )}
        </div>

        <form onSubmit={handleSave} className="space-y-4">
          {/* Primary Custom API Key Input */}
          <div>
            <div className="mb-1 flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-slate-800">自定义 API Key</label>
              {apiKeyInput.trim() ? (
                <span className="rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700 ring-1 ring-violet-200/80">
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
                    className="inline-flex items-center gap-0.5 text-slate-400 transition hover:text-rose-500"
                    title="清除已保存的 API Key"
                  >
                    <Trash2 className="h-3 w-3" />
                    清除
                  </button>
                </div>
              ) : initialSettings?.has_server_api_key ? (
                <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[11px] text-blue-600">
                  已继承环境默认 Key
                </span>
              ) : (
                <span className="text-[11px] text-pink-600">未配置（当前演示模式）</span>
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
                className="w-full rounded-xl border border-violet-300/80 bg-white py-2.5 pr-10 pl-3.5 text-xs font-mono text-slate-800 outline-none transition focus:border-violet-500 focus:ring-2 focus:ring-violet-200/70"
              />
              <button
                type="button"
                onClick={() => setShowKey((v) => !v)}
                className="absolute top-1/2 right-2.5 -translate-y-1/2 text-slate-400 hover:text-violet-600"
                title={showKey ? "隐藏密钥" : "显示密钥"}
              >
                {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Base URL */}
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">API Base URL</label>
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
              className="w-full rounded-xl border border-violet-200/80 bg-white/90 px-3.5 py-2 text-xs font-mono text-slate-800 outline-none transition focus:border-violet-400 focus:ring-2 focus:ring-violet-200/60"
            />
          </div>

          {/* Model + Temperature */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">模型名称（可自由修改）</label>
              <input
                required
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="如 deepseek-chat / qwen-plus / gpt-4o / claude-sonnet-4"
                className="w-full rounded-xl border border-violet-200/80 bg-white/90 px-3.5 py-2 text-xs font-mono text-slate-800 outline-none transition focus:border-violet-400 focus:ring-2 focus:ring-violet-200/60"
              />
            </div>
            <div>
              <div className="mb-1 flex items-center justify-between text-xs font-medium text-slate-700">
                <span>严谨度</span>
                <span className="font-mono text-violet-600">{temperature.toFixed(1)}</span>
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.1}
                value={temperature}
                onChange={(e) => setTemperature(parseFloat(e.target.value))}
                className="mt-2 w-full accent-violet-500"
              />
            </div>
          </div>

          {/* Collapsible Advanced Settings */}
          <div className="rounded-2xl border border-violet-100/90 bg-white/60 px-3.5 py-2.5">
            <button
              type="button"
              onClick={() => setShowAdvanced((v) => !v)}
              className="flex w-full items-center justify-between text-xs font-medium text-slate-600"
            >
              <span>进阶选配：联网检索（Tavily / Bocha）与学术检索邮箱</span>
              {showAdvanced ? (
                <ChevronDown className="h-4 w-4 text-slate-400" />
              ) : (
                <ChevronRight className="h-4 w-4 text-slate-400" />
              )}
            </button>

            {showAdvanced && (
              <div className="mt-3 space-y-3 border-t border-violet-100 pt-3">
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-600">
                      联网引擎
                    </label>
                    <select
                      value={webProvider}
                      onChange={(e) => setWebProvider(e.target.value as "" | "tavily" | "bocha")}
                      className="w-full rounded-xl border border-violet-200/80 bg-white px-2.5 py-2 text-xs text-slate-700 outline-none focus:border-violet-400"
                    >
                      <option value="">暂不启用</option>
                      <option value="tavily">Tavily</option>
                      <option value="bocha">博查 Bocha</option>
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <div className="mb-1 flex items-center justify-between">
                      <label className="text-[11px] font-medium text-slate-600">联网检索 API Key</label>
                      {initialSettings?.has_web_search_key && !clearWebKey && (
                        <button
                          type="button"
                          onClick={() => {
                            setClearWebKey(true);
                            setWebKeyInput("");
                          }}
                          className="text-[10px] text-slate-400 hover:text-rose-500"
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
                      className="w-full rounded-xl border border-violet-200/80 bg-white px-3 py-2 text-xs font-mono text-slate-800 outline-none focus:border-violet-400"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-medium text-slate-600">
                    学术文献高速通道邮箱（OpenAlex / CrossRef Polite Pool，选填）
                  </label>
                  <input
                    type="email"
                    value={contactEmail}
                    onChange={(e) => setContactEmail(e.target.value)}
                    placeholder="student@university.edu.cn"
                    className="w-full rounded-xl border border-violet-200/80 bg-white px-3 py-2 text-xs text-slate-800 outline-none focus:border-violet-400"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Privacy Notice */}
          <div className="flex items-start gap-2 rounded-xl bg-violet-50/70 px-3 py-2 text-[11px] leading-relaxed text-violet-700/90">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-500" />
            <span>
              你的 API Key 仅存储在本地数据库（或当前账号独立配置）中，接口不会明文回传。不填 Key 也可继续使用「演示模式」体验界面与步骤审批。
            </span>
          </div>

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
              className="inline-flex items-center gap-1.5 rounded-xl border border-violet-200 bg-white/90 px-3.5 py-2 text-xs font-semibold text-violet-700 transition hover:border-violet-300 hover:bg-violet-50 disabled:opacity-50"
            >
              {testing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <PlugZap className="h-3.5 w-3.5 text-pink-500" />
              )}
              {testing ? "测试中…" : "测试连通性"}
            </button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl px-3.5 py-2 text-xs font-medium text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={saving}
                className="brand-gradient-bg inline-flex items-center gap-1.5 rounded-xl px-5 py-2 text-xs font-semibold text-white shadow-sm shadow-violet-300/50 transition hover:opacity-95 disabled:opacity-50"
              >
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                保存配置
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
