import { useEffect, useId, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import mermaid from "mermaid";
import { Check, Copy } from "lucide-react";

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

export function MarkdownView({ content }: { content: string }) {
  return (
    <div className="prose-editorial">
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
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
