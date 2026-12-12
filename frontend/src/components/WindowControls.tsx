import { useCallback, useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import { Copy, Minus, Square, X } from "lucide-react";

/** Python side: course_paper_writer.desktop.WindowControlApi (only present in the desktop client). */
interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}
interface WindowApi {
  window_info: () => Promise<{ frameless: boolean; maximized: boolean }>;
  minimize: () => Promise<void>;
  toggle_maximize: () => Promise<boolean>;
  close: () => Promise<void>;
  get_bounds: () => Promise<Bounds | null>;
  set_bounds: (x: number, y: number, w: number, h: number) => Promise<void>;
}

declare global {
  interface Window {
    pywebview?: { api?: Partial<WindowApi> };
  }
}

const getApi = () => window.pywebview?.api as WindowApi | undefined;

const MIN_W = 900;
const MIN_H = 640;

/** Detects whether we run inside the frameless desktop window and exposes window actions. */
export function useDesktopWindow() {
  const [frameless, setFrameless] = useState(false);
  const [maximized, setMaximized] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const init = async () => {
      const api = getApi();
      if (!api?.window_info) return;
      try {
        const info = await api.window_info();
        if (!cancelled) {
          setFrameless(Boolean(info.frameless));
          setMaximized(Boolean(info.maximized));
        }
      } catch {
        // not in desktop mode
      }
    };
    if (getApi()?.window_info) void init();
    else window.addEventListener("pywebviewready", init, { once: true });
    return () => {
      cancelled = true;
      window.removeEventListener("pywebviewready", init);
    };
  }, []);

  const toggleMaximize = useCallback(async () => {
    const api = getApi();
    if (!api) return;
    setMaximized(Boolean(await api.toggle_maximize()));
  }, []);

  return { frameless, maximized, setMaximized, toggleMaximize };
}

type Dir = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";

const EDGE_CLASS: Record<Dir, string> = {
  n: "top-0 left-2 right-2 h-[5px] cursor-ns-resize",
  s: "bottom-0 left-2 right-2 h-[5px] cursor-ns-resize",
  e: "right-0 top-2 bottom-2 w-[5px] cursor-ew-resize",
  w: "left-0 top-2 bottom-2 w-[5px] cursor-ew-resize",
  ne: "top-0 right-0 h-2 w-2 cursor-nesw-resize",
  sw: "bottom-0 left-0 h-2 w-2 cursor-nesw-resize",
  nw: "top-0 left-0 h-2 w-2 cursor-nwse-resize",
  se: "bottom-0 right-0 h-2 w-2 cursor-nwse-resize",
};

/** Invisible edge handles that resize the frameless window. */
function ResizeEdges({ onResized }: { onResized: () => void }) {
  const pending = useRef<Bounds | null>(null);
  const busy = useRef(false);

  const flush = useCallback(async () => {
    const api = getApi();
    if (!api || busy.current) return;
    busy.current = true;
    while (pending.current) {
      const b = pending.current;
      pending.current = null;
      try {
        await api.set_bounds(b.x, b.y, b.width, b.height);
      } catch {
        break;
      }
    }
    busy.current = false;
  }, []);

  const start = async (dir: Dir, ev: ReactPointerEvent<HTMLDivElement>) => {
    const api = getApi();
    if (!api || ev.button !== 0) return;
    ev.preventDefault();
    const target = ev.currentTarget;
    const pointerId = ev.pointerId;
    const sx = ev.screenX;
    const sy = ev.screenY;
    target.setPointerCapture(pointerId);
    const base = await api.get_bounds();
    if (!base) return;
    onResized();

    const onMove = (e: PointerEvent) => {
      const dx = e.screenX - sx;
      const dy = e.screenY - sy;
      let { x, y, width, height } = base;
      if (dir.includes("e")) width = Math.max(MIN_W, base.width + dx);
      if (dir.includes("s")) height = Math.max(MIN_H, base.height + dy);
      if (dir.includes("w")) {
        width = Math.max(MIN_W, base.width - dx);
        x = base.x + base.width - width;
      }
      if (dir.includes("n")) {
        height = Math.max(MIN_H, base.height - dy);
        y = base.y + base.height - height;
      }
      pending.current = { x, y, width, height };
      void flush();
    };
    const onUp = () => {
      target.removeEventListener("pointermove", onMove);
      target.removeEventListener("pointerup", onUp);
      target.removeEventListener("pointercancel", onUp);
      if (target.hasPointerCapture(pointerId)) target.releasePointerCapture(pointerId);
    };
    target.addEventListener("pointermove", onMove);
    target.addEventListener("pointerup", onUp);
    target.addEventListener("pointercancel", onUp);
  };

  return (
    <>
      {(Object.keys(EDGE_CLASS) as Dir[]).map((d) => (
        <div
          key={d}
          className={`fixed z-[70] ${EDGE_CLASS[d]}`}
          onPointerDown={(e) => void start(d, e)}
        />
      ))}
    </>
  );
}

/** Minimize / maximize / close buttons blended into the top-right corner of the page. */
export function WindowControls({
  maximized,
  onToggleMaximize,
  onResized,
}: {
  maximized: boolean;
  onToggleMaximize: () => void;
  onResized: () => void;
}) {
  const btn =
    "inline-flex h-8 w-11 items-center justify-center text-stone-500 transition-colors duration-150";
  return (
    <>
      {!maximized && <ResizeEdges onResized={onResized} />}
      <div className="fixed right-0 top-0 z-[60] flex select-none items-start">
        <button
          type="button"
          className={`${btn} hover:bg-claude-100/80 hover:text-claude-700`}
          title="最小化"
          onClick={() => void getApi()?.minimize()}
        >
          <Minus className="h-3.5 w-3.5" strokeWidth={1.8} />
        </button>
        <button
          type="button"
          className={`${btn} hover:bg-claude-100/80 hover:text-claude-700`}
          title={maximized ? "还原" : "最大化"}
          onClick={onToggleMaximize}
        >
          {maximized ? (
            <Copy className="h-3 w-3 -scale-x-100" strokeWidth={1.8} />
          ) : (
            <Square className="h-3 w-3" strokeWidth={1.8} />
          )}
        </button>
        <button
          type="button"
          className={`${btn} hover:bg-rose-500 hover:text-white`}
          title="关闭"
          onClick={() => void getApi()?.close()}
        >
          <X className="h-4 w-4" strokeWidth={1.8} />
        </button>
      </div>
    </>
  );
}
