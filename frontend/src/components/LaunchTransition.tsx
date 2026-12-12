import { useCallback, useEffect, useRef, useState } from "react";
import { GraduationCap, RefreshCw, Sparkles } from "lucide-react";

interface Props {
  ready: boolean;
  error?: string;
  onRetry?: () => void;
  onExitStart: () => void;
  onComplete: () => void;
}

const CAPABILITY_PILLS = [
  { label: "学科分流", dot: "bg-blue-400", delay: "320ms" },
  { label: "数据绘图", dot: "bg-violet-400", delay: "420ms" },
  { label: "四轮终审", dot: "bg-pink-400", delay: "520ms" },
];

export function LaunchTransition({
  ready,
  error,
  onRetry,
  onExitStart,
  onComplete,
}: Props) {
  const [minElapsed, setMinElapsed] = useState(false);
  const [exiting, setExiting] = useState(false);
  const [progress, setProgress] = useState(14);
  const hasExitedRef = useRef(false);
  const reducedMotionRef = useRef(false);

  useEffect(() => {
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    reducedMotionRef.current = reduced;

    const minTimer = window.setTimeout(() => {
      setMinElapsed(true);
    }, reduced ? 220 : 1320);

    const p1 = window.setTimeout(() => setProgress((v) => Math.max(v, 48)), 160);
    const p2 = window.setTimeout(() => setProgress((v) => Math.max(v, 78)), 620);

    return () => {
      window.clearTimeout(minTimer);
      window.clearTimeout(p1);
      window.clearTimeout(p2);
    };
  }, []);

  useEffect(() => {
    if (ready && !error) {
      setProgress(100);
    }
  }, [ready, error]);

  const triggerExit = useCallback(() => {
    if (hasExitedRef.current) return;
    hasExitedRef.current = true;
    setExiting(true);
    onExitStart();
    const duration = reducedMotionRef.current ? 180 : 540;
    window.setTimeout(() => {
      onComplete();
    }, duration);
  }, [onComplete, onExitStart]);

  useEffect(() => {
    if (ready && minElapsed && !error) {
      triggerExit();
    }
  }, [ready, minElapsed, error, triggerExit]);

  useEffect(() => {
    if (!ready || error || exiting) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " " || e.key === "Escape") {
        triggerExit();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [ready, error, exiting, triggerExit]);

  const canSkip = ready && !error && !exiting;

  return (
    <div
      role="status"
      aria-live="polite"
      onClick={() => {
        if (canSkip) triggerExit();
      }}
      className={`cpw-launch-overlay aurora-canvas fixed inset-0 z-50 flex flex-col items-center justify-center overflow-hidden select-none ${
        exiting ? "cpw-launch-overlay-exit" : ""
      } ${canSkip ? "cursor-pointer" : ""}`}
    >
      {/* Ambient Living Aurora Orbs */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        <div
          className="cpw-orb-a absolute -top-24 -left-20 h-[360px] w-[360px] rounded-full opacity-55 blur-3xl"
          style={{ background: "radial-gradient(circle, rgba(91,141,239,0.42) 0%, transparent 70%)" }}
        />
        <div
          className="cpw-orb-b absolute -right-24 top-1/4 h-[380px] w-[380px] rounded-full opacity-50 blur-3xl"
          style={{ background: "radial-gradient(circle, rgba(236,138,184,0.40) 0%, transparent 70%)" }}
        />
        <div
          className="cpw-orb-c absolute bottom-[-110px] left-1/3 h-[340px] w-[340px] rounded-full opacity-50 blur-3xl"
          style={{ background: "radial-gradient(circle, rgba(139,124,246,0.38) 0%, transparent 70%)" }}
        />
        <div
          className="absolute inset-0 opacity-[0.22]"
          style={{
            backgroundImage:
              "radial-gradient(rgba(139, 124, 246, 0.24) 1px, transparent 1px)",
            backgroundSize: "28px 28px",
            maskImage: "radial-gradient(circle at center, black 20%, transparent 75%)",
            WebkitMaskImage: "radial-gradient(circle at center, black 20%, transparent 75%)",
          }}
        />
      </div>

      {/* Central Showcase Stage */}
      <div
        className={`cpw-launch-stage relative z-10 flex flex-col items-center px-6 text-center ${
          exiting ? "cpw-launch-stage-exit" : ""
        }`}
      >
        {/* Emblem + Luminous Orbital Rings */}
        <div className="cpw-emblem-in relative mb-7 flex h-32 w-32 items-center justify-center">
          {/* Soft Breathing Aura */}
          <div
            className="cpw-halo-breathe absolute inset-3 rounded-full blur-2xl"
            style={{
              background:
                "linear-gradient(135deg, rgba(91,141,239,0.42), rgba(139,124,246,0.45), rgba(236,138,184,0.42))",
            }}
          />

          {/* Outer Clockwise Orbit */}
          <div className="cpw-orbit-cw absolute inset-0 rounded-full border border-violet-300/45">
            <span className="absolute -top-1 left-1/2 h-2 w-2 -translate-x-1/2 rounded-full bg-blue-400 shadow-[0_0_10px_rgba(91,141,239,0.85)]" />
          </div>

          {/* Inner Counter-Clockwise Orbit */}
          <div className="cpw-orbit-ccw absolute inset-3.5 rounded-full border border-dashed border-pink-300/55">
            <span className="absolute -bottom-1 left-1/2 h-2 w-2 -translate-x-1/2 rounded-full bg-pink-400 shadow-[0_0_10px_rgba(236,138,184,0.85)]" />
          </div>

          {/* Brand Emblem Pedestal */}
          <div className="brand-gradient-bg relative flex h-[74px] w-[74px] items-center justify-center overflow-hidden rounded-[24px] text-white shadow-[0_14px_34px_-10px_rgba(118,95,230,0.65)] ring-4 ring-white/75">
            <GraduationCap className="relative z-10 h-9 w-9 drop-shadow-xs" />
            <div className="cpw-sheen-bar pointer-events-none absolute inset-y-0 left-0 w-10 bg-gradient-to-r from-transparent via-white/45 to-transparent" />
          </div>
        </div>

        {/* Title & Tagline */}
        <h1
          className="cpw-rise-in text-[28px] font-bold tracking-tight text-slate-900 sm:text-[32px]"
          style={{ animationDelay: "120ms" }}
        >
          <span className="brand-gradient-text">Course Paper Writer</span>
        </h1>
        <p
          className="cpw-rise-in mt-2 text-xs font-medium tracking-wide text-slate-500 sm:text-[13px]"
          style={{ animationDelay: "220ms" }}
        >
          面向全体本科生的结课论文 · 实验报告 · 课程设计智能工作台
        </p>

        {/* Staggered Capability Micro-Pills */}
        <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
          {CAPABILITY_PILLS.map((pill) => (
            <span
              key={pill.label}
              className="cpw-rise-in inline-flex items-center gap-1.5 rounded-full border border-violet-200/75 bg-white/80 px-3 py-1 text-[11px] font-medium text-slate-600 shadow-2xs backdrop-blur-md"
              style={{ animationDelay: pill.delay }}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${pill.dot}`} />
              {pill.label}
            </span>
          ))}
        </div>

        {/* Progress Track or Connection Retry */}
        {error ? (
          <div
            className="glass-card cpw-rise-in mt-7 flex max-w-xs flex-col items-center gap-3 rounded-2xl px-5 py-4"
            onClick={(e) => e.stopPropagation()}
          >
            <p className="text-xs leading-relaxed text-rose-600">{error}</p>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="brand-gradient-bg inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold text-white shadow-sm shadow-violet-300/50 transition hover:opacity-95"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                重新连接工作台
              </button>
            )}
          </div>
        ) : (
          <div className="cpw-rise-in mt-7 flex flex-col items-center gap-2.5" style={{ animationDelay: "360ms" }}>
            <div className="h-[3px] w-56 overflow-hidden rounded-full bg-violet-100/90">
              <div
                className="brand-gradient-bg h-full rounded-full transition-[width] duration-500 ease-out"
                style={{ width: `${progress}%` }}
              />
            </div>
            <div className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
              <Sparkles className="h-3 w-3 text-violet-400" />
              <span>{ready ? "工作台已就绪，正在进入…" : "正在唤醒学术写作工作台…"}</span>
            </div>
          </div>
        )}
      </div>

      {/* Subtle Author Signature Footer */}
      <div
        className={`cpw-rise-in pointer-events-none absolute bottom-6 z-10 text-[11px] text-slate-400/90 transition-opacity duration-300 ${
          exiting ? "opacity-0" : "opacity-100"
        }`}
        style={{ animationDelay: "480ms" }}
      >
        Open-Source Academic Agent · <span className="font-medium text-violet-500/90">@yyue050928-ux</span>
      </div>
    </div>
  );
}
