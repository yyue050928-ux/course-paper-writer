import { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  Loader2,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Terminal,
  X,
} from "lucide-react";
import type { AvailableModelsResponse, ModelSettingsInfo } from "../types";

interface Props {
  modelSettings: ModelSettingsInfo;
  modelsData: AvailableModelsResponse | null;
  loading: boolean;
  switching: boolean;
  disabled?: boolean;
  onOpen?: () => void;
  onRefresh: () => void;
  onSelectModel: (modelId: string) => void;
  onOpenSettings: () => void;
}

export function ComposerModelPicker({
  modelSettings,
  modelsData,
  loading,
  switching,
  disabled,
  onOpen,
  onRefresh,
  onSelectModel,
  onOpenSettings,
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef<HTMLDivElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const provider = modelSettings.llm_provider || "api";
  const isCli =
    provider === "codex_cli" ||
    provider === "antigravity_cli" ||
    provider === "doubao_cli";
  const currentModel = isCli ? (modelSettings.cli_model || "").trim() : (modelSettings.llm_model || "").trim();

  const models = useMemo(() => {
    if (!modelsData || modelsData.provider !== provider) return [];
    return modelsData.models || [];
  }, [modelsData, provider]);

  const defaultCliOption = useMemo(() => {
    if (!isCli) return null;
    return models.find((m) => m.is_default) || null;
  }, [isCli, models]);

  const activeOption = useMemo(
    () => (currentModel ? models.find((m) => m.id === currentModel) || null : null),
    [currentModel, models]
  );

  const triggerLabel = useMemo(() => {
    if (isCli) {
      if (currentModel) {
        return activeOption?.label || currentModel;
      }
      if (defaultCliOption) {
        return defaultCliOption.label;
      }
      if (provider === "codex_cli") return "Codex 默认模型";
      if (provider === "doubao_cli") return "豆包默认模型";
      return "Antigravity 默认模型";
    }
    return activeOption?.label || currentModel || "选择模型";
  }, [activeOption, currentModel, defaultCliOption, isCli, provider]);

  const providerTitle = useMemo(() => {
    if (modelsData && modelsData.provider === provider && modelsData.provider_label) {
      return modelsData.provider_label;
    }
    if (provider === "codex_cli") return "OpenAI Codex CLI";
    if (provider === "antigravity_cli") return "Google Antigravity CLI";
    if (provider === "doubao_cli") return "豆包 CLI";
    return "API Key 模式";
  }, [modelsData, provider]);

  const trimmedQuery = query.trim();
  const filteredModels = useMemo(() => {
    if (!trimmedQuery) return models;
    const q = trimmedQuery.toLowerCase();
    return models.filter(
      (m) =>
        m.id.toLowerCase().includes(q) ||
        m.label.toLowerCase().includes(q) ||
        (m.description || "").toLowerCase().includes(q)
    );
  }, [models, trimmedQuery]);

  const exactIdExists = useMemo(() => {
    if (!trimmedQuery) return false;
    const lower = trimmedQuery.toLowerCase();
    return models.some((m) => m.id.toLowerCase() === lower);
  }, [models, trimmedQuery]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      setQuery("");
      window.setTimeout(() => searchInputRef.current?.focus(), 0);
    }
  }, [open]);

  const handleToggle = () => {
    if (disabled) return;
    const next = !open;
    setOpen(next);
    if (next) {
      onOpen?.();
    }
  };

  const handlePick = (modelId: string) => {
    setOpen(false);
    setQuery("");
    if (modelId !== currentModel) {
      onSelectModel(modelId);
    }
  };

  const handleSearchEnter = () => {
    if (!trimmedQuery) return;
    const exactMatch = filteredModels.find(
      (m) =>
        m.id.toLowerCase() === trimmedQuery.toLowerCase() ||
        m.label.toLowerCase() === trimmedQuery.toLowerCase()
    );
    if (exactMatch) {
      handlePick(exactMatch.id);
      return;
    }
    if (filteredModels.length === 1) {
      handlePick(filteredModels[0].id);
      return;
    }
    if (modelsData?.allow_custom ?? true) {
      handlePick(trimmedQuery);
    }
  };

  return (
    <div ref={rootRef} className="relative min-w-0">
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={handleToggle}
        title={`当前模型：${triggerLabel}（点击快速切换）`}
        className={`inline-flex max-w-[230px] items-center gap-1.5 rounded-xl px-2.5 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
          open
            ? "bg-claude-50/95 text-claude-700 ring-1 ring-claude-200/90"
            : "text-stone-600 hover:bg-stone-100/90 hover:text-stone-900"
        }`}
      >
        {isCli ? (
          <Terminal className="h-3.5 w-3.5 shrink-0 text-claude-500" />
        ) : (
          <Sparkles className="h-3.5 w-3.5 shrink-0 text-claude-500" />
        )}
        <span className="truncate">{triggerLabel}</span>
        {isCli && !currentModel && defaultCliOption && (
          <span className="shrink-0 rounded bg-stone-200/75 px-1 py-0.5 text-[9.5px] leading-none font-medium text-stone-500">
            默认
          </span>
        )}
        {switching ? (
          <Loader2 className="h-3 w-3 shrink-0 animate-spin text-claude-500" />
        ) : (
          <ChevronDown
            className={`h-3 w-3 shrink-0 text-stone-400 transition-transform ${
              open ? "rotate-180 text-claude-600" : ""
            }`}
          />
        )}
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="选择模型"
          className="glass-card absolute bottom-full left-0 z-40 mb-2 w-[328px] max-w-[calc(100vw-2.5rem)] overflow-hidden rounded-2xl border border-stone-200/95 shadow-2xl shadow-stone-900/12"
        >
          {/* Header */}
          <div className="flex items-center justify-between gap-2 border-b border-stone-200/75 bg-stone-50/70 px-3 py-2">
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
              <span className="truncate text-[11px] font-semibold text-stone-700">
                {providerTitle}
              </span>
            </div>
            <button
              type="button"
              disabled={loading}
              onClick={onRefresh}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-1.5 py-0.5 text-[10.5px] font-medium text-stone-500 transition hover:bg-white hover:text-claude-700 disabled:opacity-50"
              title="重新拉取可用模型列表"
            >
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin text-claude-500" : ""}`} />
              <span>刷新</span>
            </button>
          </div>

          {/* Search / Custom Model Input */}
          <div className="border-b border-stone-200/70 px-2.5 py-2">
            <div className="relative flex items-center">
              <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-stone-400" />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleSearchEnter();
                  }
                }}
                placeholder="搜索或输入模型 ID，回车切换…"
                className="w-full rounded-xl border border-stone-200/85 bg-white/95 py-1.5 pr-7 pl-8 text-xs text-stone-800 placeholder:text-stone-400 outline-none transition focus:border-claude-400 focus:ring-2 focus:ring-claude-200/50"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  className="absolute right-2 rounded-md p-0.5 text-stone-400 hover:text-stone-600"
                  title="清空"
                >
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>
          </div>

          {/* Model List */}
          <div className="max-h-64 overflow-y-auto p-1.5">
            {isCli && !trimmedQuery && (
              <button
                type="button"
                role="option"
                aria-selected={currentModel === ""}
                onClick={() => handlePick("")}
                className={`mb-0.5 flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left transition ${
                  currentModel === ""
                    ? "bg-claude-50/90 text-claude-800"
                    : "text-stone-700 hover:bg-stone-100/80"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5 text-xs font-medium">
                    <span className="truncate">跟随 CLI 默认模型</span>
                  </div>
                  <div className="mt-0.5 truncate text-[10.5px] text-stone-400">
                    {defaultCliOption
                      ? `当前默认：${defaultCliOption.label}`
                      : "沿用本机官方 CLI 当前默认配置"}
                  </div>
                </div>
                {currentModel === "" && (
                  <Check className="h-3.5 w-3.5 shrink-0 text-claude-600" />
                )}
              </button>
            )}

            {loading && models.length === 0 ? (
              <div className="space-y-1.5 px-1.5 py-2">
                <div className="h-8 animate-pulse rounded-xl bg-stone-100" />
                <div className="h-8 animate-pulse rounded-xl bg-stone-100" />
                <div className="h-8 animate-pulse rounded-xl bg-stone-100" />
              </div>
            ) : (
              filteredModels.map((m) => {
                const selected = currentModel === m.id;
                const showSubId = m.label !== m.id;
                return (
                  <button
                    key={m.id}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    onClick={() => handlePick(m.id)}
                    className={`flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left transition ${
                      selected
                        ? "bg-claude-50/90 text-claude-800"
                        : "text-stone-700 hover:bg-stone-100/80"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 text-xs font-medium">
                        <span className="truncate">{m.label}</span>
                        {m.is_default && (
                          <span className="shrink-0 rounded-md bg-claude-100/80 px-1.5 py-0.5 text-[9.5px] leading-none font-medium text-claude-700">
                            推荐
                          </span>
                        )}
                      </div>
                      {(showSubId || m.description) && (
                        <div className="mt-0.5 truncate text-[10.5px] text-stone-400">
                          {showSubId ? (
                            <span className="font-mono">{m.id}</span>
                          ) : (
                            m.description
                          )}
                        </div>
                      )}
                    </div>
                    {selected && (
                      <Check className="h-3.5 w-3.5 shrink-0 text-claude-600" />
                    )}
                  </button>
                );
              })
            )}

            {trimmedQuery && !exactIdExists && (modelsData?.allow_custom ?? true) && (
              <button
                type="button"
                onClick={() => handlePick(trimmedQuery)}
                className="mt-1 flex w-full items-center justify-between gap-2 rounded-xl border border-dashed border-claude-300/85 bg-claude-50/55 px-2.5 py-2 text-left text-xs text-claude-800 transition hover:bg-claude-50"
              >
                <span className="flex min-w-0 items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5 shrink-0 text-claude-500" />
                  <span className="shrink-0 font-medium">使用自定义模型</span>
                  <code className="truncate rounded bg-white/90 px-1.5 py-0.5 font-mono text-[11px] text-claude-700">
                    {trimmedQuery}
                  </code>
                </span>
                <span className="shrink-0 text-[10px] text-claude-500">↵</span>
              </button>
            )}

            {!loading && filteredModels.length === 0 && !trimmedQuery && !isCli && (
              <div className="px-3 py-4 text-center text-[11px] text-stone-400">
                暂无可选模型，可在上方输入模型 ID 并回车切换
              </div>
            )}

            {modelsData && modelsData.provider === provider && modelsData.note && (
              <div className="mt-1 rounded-xl bg-stone-100/75 px-2.5 py-1.5 text-[10.5px] leading-snug text-stone-500">
                {modelsData.note}
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="flex items-center justify-between gap-2 border-t border-stone-200/75 bg-stone-50/60 px-3 py-2">
            <span className="truncate text-[10.5px] text-stone-400">
              {models.length > 0
                ? modelsData?.source === "preset"
                  ? `${models.length} 个常用预设`
                  : `共 ${models.length} 个可用模型`
                : "支持自定义模型名"}
            </span>
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                onOpenSettings();
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-claude-700 transition hover:bg-claude-50"
            >
              <SlidersHorizontal className="h-3 w-3" />
              <span>连接设置</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
