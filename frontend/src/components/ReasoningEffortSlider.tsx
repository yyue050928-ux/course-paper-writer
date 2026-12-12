import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import { Brain } from "lucide-react";

export type ReasoningEffort = "off" | "low" | "medium" | "high";

export const EFFORT_LEVELS: { key: ReasoningEffort; label: string; hint: string }[] = [
  { key: "off", label: "关", hint: "不额外思考，响应最快" },
  { key: "low", label: "低", hint: "轻度思考，适合日常问答与润色" },
  { key: "medium", label: "中", hint: "均衡思考，适合大纲与章节写作" },
  { key: "high", label: "高", hint: "深度思考，适合复杂推导与数据分析（较慢）" },
];

const STORAGE_KEY = "cpw_reasoning_effort";

export function loadStoredEffort(): ReasoningEffort {
  const v = typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
  return EFFORT_LEVELS.some((l) => l.key === v) ? (v as ReasoningEffort) : "medium";
}

export function storeEffort(v: ReasoningEffort) {
  try {
    localStorage.setItem(STORAGE_KEY, v);
  } catch {
    // ignore
  }
}

const STEP_W = 26; // px per stop

/** Draggable capsule slider for selecting the model's reasoning (thinking) effort. */
export function ReasoningEffortSlider({
  value,
  onChange,
  disabled,
}: {
  value: ReasoningEffort;
  onChange: (v: ReasoningEffort) => void;
  disabled?: boolean;
}) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const [dragX, setDragX] = useState<number | null>(null);
  const idx = Math.max(0, EFFORT_LEVELS.findIndex((l) => l.key === value));
  const maxX = STEP_W * (EFFORT_LEVELS.length - 1);

  const xToIdx = (x: number) => Math.round(Math.min(maxX, Math.max(0, x)) / STEP_W);
  const localX = (clientX: number) => {
    const rect = trackRef.current!.getBoundingClientRect();
    return clientX - rect.left - STEP_W / 2;
  };

  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (disabled || e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragX(Math.min(maxX, Math.max(0, localX(e.clientX))));
  };
  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (dragX === null) return;
    setDragX(Math.min(maxX, Math.max(0, localX(e.clientX))));
  };
  const onPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (dragX === null) return;
    const next = EFFORT_LEVELS[xToIdx(dragX)].key;
    setDragX(null);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    if (next !== value) onChange(next);
  };

  // keyboard support
  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
      e.preventDefault();
      if (idx > 0) onChange(EFFORT_LEVELS[idx - 1].key);
    } else if (e.key === "ArrowRight" || e.key === "ArrowUp") {
      e.preventDefault();
      if (idx < EFFORT_LEVELS.length - 1) onChange(EFFORT_LEVELS[idx + 1].key);
    }
  };

  useEffect(() => {
    if (disabled) setDragX(null);
  }, [disabled]);

  const activeIdx = dragX !== null ? xToIdx(dragX) : idx;
  const thumbX = dragX !== null ? dragX : idx * STEP_W;
  const level = EFFORT_LEVELS[activeIdx];

  return (
    <div
      className={`flex shrink-0 select-none items-center gap-1.5 rounded-full bg-claude-50/90 py-1 pl-2 pr-1 ring-1 ring-claude-200/80 ${
        disabled ? "opacity-50" : ""
      }`}
      title={`思考强度：${level.label} · ${level.hint}（可拖动或点击切换）`}
    >
      <Brain className={`h-3.5 w-3.5 ${activeIdx === 0 ? "text-stone-400" : "text-claude-500"}`} />
      <span className="whitespace-nowrap text-[11px] font-medium text-stone-500">思考</span>
      <div
        ref={trackRef}
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-label="思考强度"
        aria-valuemin={0}
        aria-valuemax={EFFORT_LEVELS.length - 1}
        aria-valuenow={activeIdx}
        aria-valuetext={level.label}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onKeyDown={onKeyDown}
        className={`relative flex h-6 items-center rounded-full bg-white/95 ring-1 ring-claude-200/80 focus:outline-none focus-visible:ring-2 focus-visible:ring-claude-500 ${
          disabled ? "cursor-not-allowed" : dragX !== null ? "cursor-grabbing" : "cursor-pointer"
        }`}
        style={{ width: STEP_W * EFFORT_LEVELS.length }}
      >
        {/* filled portion */}
        <div
          className="brand-gradient-bg absolute left-0 top-0 h-full rounded-full opacity-20"
          style={{
            width: thumbX + STEP_W,
            transition: dragX !== null ? "none" : "width 180ms ease",
          }}
        />
        {/* thumb */}
        <div
          className="brand-gradient-bg absolute top-0.5 h-5 rounded-full shadow-sm shadow-claude-300/60"
          style={{
            width: STEP_W - 2,
            left: thumbX + 1,
            transition: dragX !== null ? "none" : "left 180ms ease",
          }}
        />
        {EFFORT_LEVELS.map((l, i) => (
          <span
            key={l.key}
            className={`relative z-10 flex h-full items-center justify-center text-[10px] font-semibold transition-colors ${
              i === activeIdx ? "text-white" : "text-stone-400"
            }`}
            style={{ width: STEP_W }}
          >
            {l.label}
          </span>
        ))}
      </div>
    </div>
  );
}
