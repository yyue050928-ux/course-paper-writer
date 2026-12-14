import { useEffect, useId, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import mermaid from "mermaid";
import { Check, Copy, ExternalLink, ImageOff, Loader2, Palette } from "lucide-react";
import { api } from "../api";
import { parseVisualPickerSpec, VisualPickerCard } from "./VisualPickerCard";
import type { VisualPickerSpec } from "./VisualPickerCard";

mermaid.initialize({
  startOnLoad: false,
  theme: "base",
  themeVariables: {
    primaryColor: "#faece5",
    primaryTextColor: "#141413",
    primaryBorderColor: "#d97757",
    lineColor: "#8c8a84",
    secondaryColor: "#f4f1ea",
    tertiaryColor: "#faf9f5",
    fontFamily: "Inter, PingFang SC, Microsoft YaHei, sans-serif",
  },
});

function MermaidBlock({ chart }: { chart: string }) {
  const uid = useId().replace(/:/g, "");
  const [svg, setSvg] = useState<string>("");
  const [err, setErr] = useState<string>("");

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const { svg: rendered } = await mermaid.render(`mmd_${uid}_${Date.now()}`, chart.trim());
        if (active) {
          setSvg(rendered);
          setErr("");
        }
      } catch (e) {
        if (active) setErr(String(e));
      }
    })();
    return () => {
      active = false;
    };
  }, [chart, uid]);

  if (err) {
    return (
      <pre className="my-3 overflow-x-auto rounded-xl bg-[#1f1e1c] p-4 text-xs text-stone-200">
        <code>{chart}</code>
      </pre>
    );
  }

  return (
    <div className="my-3 overflow-x-auto rounded-2xl border border-stone-200/80 bg-white/95 p-4 shadow-sm">
      <div className="mb-2 flex items-center justify-between text-[11px] font-medium text-claude-600">
        <span>Mermaid 工程视图</span>
      </div>
      <div className="flex justify-center" dangerouslySetInnerHTML={{ __html: svg }} />
    </div>
  );
}

function CodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="my-3 overflow-hidden rounded-2xl border border-stone-800/30 bg-[#1f1e1c] shadow-md">
      <div className="flex items-center justify-between border-b border-white/10 px-4 py-2 text-[11px] text-stone-300">
        <span className="font-mono uppercase tracking-wider text-claude-400">{language || "code"}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-stone-300 transition hover:bg-white/10 hover:text-white"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
          <span>{copied ? "已复制" : "复制"}</span>
        </button>
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-[13px] leading-relaxed text-[#f5f3ee]">
        <code>{code}</code>
      </pre>
    </div>
  );
}

type ContentSegment =
  | { kind: "markdown"; text: string }
  | { kind: "visual_picker"; spec: VisualPickerSpec; raw: string }
  | { kind: "visual_picker_loading" };

function splitVisualPickerSegments(content: string, isStreaming: boolean): ContentSegment[] {
  const segments: ContentSegment[] = [];
  const blockRe = /(?:^|\r?\n)```visual[-_]picker[ \t]*\r?\n([\s\S]*?)\r?\n```(?=\r?\n|$)/gi;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = blockRe.exec(content)) !== null) {
    const start = match.index;
    const end = blockRe.lastIndex;
    if (start > lastIndex) {
      segments.push({ kind: "markdown", text: content.slice(lastIndex, start) });
    }
    const parsed = parseVisualPickerSpec(match[1]);
    if (parsed) {
      segments.push({ kind: "visual_picker", spec: parsed, raw: match[1] });
    } else {
      segments.push({ kind: "markdown", text: content.slice(start, end) });
    }
    lastIndex = end;
  }

  const tail = content.slice(lastIndex);
  if (tail) {
    if (isStreaming) {
      const openRe = /(?:^|\r?\n)```visual[-_]picker[ \t]*(?:\r?\n[\s\S]*)?$/i;
      const openMatch = openRe.exec(tail);
      if (openMatch) {
        const prefix = tail.slice(0, openMatch.index);
        if (prefix.trim()) {
          segments.push({ kind: "markdown", text: prefix });
        }
        segments.push({ kind: "visual_picker_loading" });
        return segments;
      }
    }
    segments.push({ kind: "markdown", text: tail });
  }

  return segments;
}

function resolveMarkdownImageSrc(rawSrc: string | undefined, sessionId?: string | null): string {
  const src = (rawSrc || "").trim();
  if (!src) return "";
  if (/^(?:https?:|data:|blob:|\/api\/)/i.test(src)) {
    return src.startsWith("/api/") ? api.artifactUrl(src) : src;
  }
  if (!sessionId) return src;
  const cleaned = src.replace(/^\.\//, "").replace(/^\/+/, "");
  const parts = cleaned.split(/[\\/]/).filter(Boolean);
  const fileName = parts[parts.length - 1] || cleaned;
  const kind = parts[0]?.toLowerCase() === "exports" ? "exports" : "sandbox";
  return api.artifactUrl(`/api/sessions/${encodeURIComponent(sessionId)}/artifacts/${kind}/${encodeURIComponent(fileName)}`);
}

function SessionImage({ src, alt, sessionId }: { src?: string; alt?: string; sessionId?: string | null }) {
  const [failed, setFailed] = useState(false);
  const resolved = useMemo(() => resolveMarkdownImageSrc(src, sessionId), [src, sessionId]);

  if (!resolved || failed) {
    return (
      <span className="my-3 inline-flex items-center gap-2 rounded-xl border border-stone-200/80 bg-stone-50/90 px-3 py-2 text-xs text-stone-500">
        <ImageOff className="h-3.5 w-3.5 shrink-0 text-stone-400" />
        <span>图片暂不可预览：{alt || src || "未命名图片"}</span>
      </span>
    );
  }

  return (
    <span className="my-3 block overflow-hidden rounded-2xl border border-stone-200/80 bg-white p-2.5 shadow-sm">
      <a href={resolved} target="_blank" rel="noreferrer" className="group relative block">
        <img
          src={resolved}
          alt={alt || "论文配图"}
          loading="lazy"
          onError={() => setFailed(true)}
          className="mx-auto max-h-[460px] w-auto max-w-full rounded-xl object-contain"
        />
        <span className="pointer-events-none absolute right-2 top-2 inline-flex items-center gap-1 rounded-lg bg-stone-900/75 px-2 py-1 text-[10px] font-medium text-white opacity-0 transition group-hover:opacity-100">
          <ExternalLink className="h-3 w-3" />
          查看大图
        </span>
      </a>
      {alt && (
        <span className="mt-2 block text-center text-[11px] text-stone-500">{alt}</span>
      )}
    </span>
  );
}

interface MarkdownViewProps {
  content: string;
  sessionId?: string | null;
  isStreaming?: boolean;
  visualPickerDisabled?: boolean;
  visualPickerCollapsed?: boolean;
  onVisualPick?: (promptText: string) => void;
}

export function MarkdownView({
  content,
  sessionId = null,
  isStreaming = false,
  visualPickerDisabled = false,
  visualPickerCollapsed = false,
  onVisualPick,
}: MarkdownViewProps) {
  const segments = useMemo(
    () => splitVisualPickerSegments(content, isStreaming),
    [content, isStreaming]
  );

  const firstVisualPickerIdx = useMemo(
    () => segments.findIndex((s) => s.kind === "visual_picker"),
    [segments]
  );

  const renderMarkdownBlock = (md: string, key: string) => {
    if (!md.trim()) return null;
    return (
      <div key={key} className="prose-editorial">
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[rehypeKatex]}
          components={{
            code({ className, children, ...props }) {
              const match = /language-([\w-]+)/.exec(className || "");
              const raw = String(children).replace(/\n$/, "");
              const isBlock = Boolean(match) || raw.includes("\n");
              if (!isBlock) {
                return (
                  <code className={className} {...props}>
                    {children}
                  </code>
                );
              }
              const lang = match?.[1]?.toLowerCase() || "";
              if (lang === "mermaid") {
                return <MermaidBlock chart={raw} />;
              }
              return <CodeBlock language={lang} code={raw} />;
            },
            img({ src, alt }) {
              return <SessionImage src={src} alt={alt} sessionId={sessionId} />;
            },
          }}
        >
          {md}
        </ReactMarkdown>
      </div>
    );
  };

  return (
    <div className="space-y-1">
      {segments.map((seg, idx) => {
        if (seg.kind === "visual_picker") {
          return (
            <VisualPickerCard
              key={`vp-${idx}`}
              spec={seg.spec}
              sessionId={sessionId}
              isStreaming={isStreaming}
              autoPopup={idx === firstVisualPickerIdx}
              disabled={visualPickerDisabled || isStreaming}
              initiallyCollapsed={visualPickerCollapsed}
              onConfirm={onVisualPick}
            />
          );
        }
        if (seg.kind === "visual_picker_loading") {
          return (
            <div
              key={`vpl-${idx}`}
              className="my-3 flex items-center gap-2.5 rounded-2xl border border-claude-200/80 bg-claude-50/50 px-4 py-3 text-xs text-claude-700"
            >
              <Loader2 className="h-4 w-4 animate-spin text-claude-500" />
              <Palette className="h-4 w-4 text-claude-500" />
              <span>AI 正在生成绘图方案与智能推荐，即将弹出绘图选项卡…</span>
            </div>
          );
        }
        return renderMarkdownBlock(seg.text, `md-${idx}`);
      })}
    </div>
  );
}
