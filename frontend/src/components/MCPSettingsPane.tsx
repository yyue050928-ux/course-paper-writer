import { useEffect, useState } from "react";
import { Plug, Plus, RefreshCw, ShieldAlert, Trash2 } from "lucide-react";
import { api } from "../api";
import type { MCPServerConfig } from "../types";

export function MCPSettingsPane() {
  const [desktopMode, setDesktopMode] = useState(true);
  const [servers, setServers] = useState<MCPServerConfig[]>([]);
  const [name, setName] = useState("");
  const [transport, setTransport] = useState<"http" | "stdio">("http");
  const [url, setUrl] = useState("");
  const [command, setCommand] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.listMcpServers();
      setDesktopMode(res.desktop_mode);
      setServers(res.servers || []);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "加载 MCP 配置失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleAdd = async () => {
    if (!name.trim()) return;
    setMessage("");
    try {
      const res = await api.saveMcpServer({
        name: name.trim(),
        transport: desktopMode ? transport : "http",
        url: url.trim(),
        command: command.trim(),
        enabled: true,
        read_only_hint: true,
      });
      setServers(res.servers || []);
      setName("");
      setUrl("");
      setCommand("");
      setMessage("已保存外部 MCP 服务配置。");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "保存失败");
    }
  };

  return (
    <div className="space-y-4 text-xs">
      <div className="rounded-xl border border-stone-200 bg-stone-50/70 p-3 text-stone-600">
        <div className="flex items-center gap-1.5 font-semibold text-stone-800">
          <Plug className="h-3.5 w-3.5 text-claude-600" />
          <span>外部 MCP 扩展接入（{desktopMode ? "桌面单机模式：支持 stdio / HTTP" : "公网 Web 模式：仅限管理员白名单 HTTP"}）</span>
        </div>
        {!desktopMode && (
          <p className="mt-1 flex items-center gap-1 text-[11px] text-amber-700">
            <ShieldAlert className="h-3.5 w-3.5" />
            公网多用户部署默认关闭本地 stdio 命令型 MCP，外部返回数据均受间接提示注入隔离保护。
          </p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-2 rounded-xl border border-stone-200 bg-white p-3 sm:grid-cols-2">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="服务名称（如 zotero-mcp）"
          className="rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs"
        />
        <select
          value={desktopMode ? transport : "http"}
          onChange={(e) => setTransport(e.target.value as "http" | "stdio")}
          disabled={!desktopMode}
          className="rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs"
        >
          <option value="http">Streamable HTTP</option>
          {desktopMode && <option value="stdio">本地 stdio 命令</option>}
        </select>
        {transport === "http" || !desktopMode ? (
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="HTTP Endpoint URL (https://...)"
            className="rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs sm:col-span-2"
          />
        ) : (
          <input
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder="本地命令路径（如 npx / python）"
            className="rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs sm:col-span-2"
          />
        )}
        <div className="flex items-center justify-between sm:col-span-2">
          <span className="text-[11px] text-stone-500">{message}</span>
          <button
            type="button"
            onClick={() => void handleAdd()}
            className="inline-flex items-center gap-1 rounded-lg bg-[#D97757] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#c66647]"
          >
            <Plus className="h-3.5 w-3.5" />
            添加 MCP 服务
          </button>
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between font-medium text-stone-700">
          <span>已配置服务 ({servers.length})</span>
          <button type="button" onClick={() => void load()} className="inline-flex items-center gap-1 text-[11px] text-stone-500 hover:text-stone-800">
            <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
            刷新
          </button>
        </div>
        {servers.length === 0 ? (
          <p className="text-stone-400">暂未配置外部 MCP 服务。</p>
        ) : (
          servers.map((s) => (
            <div key={s.server_id} className="flex items-center justify-between rounded-xl border border-stone-200 bg-white px-3 py-2">
              <div>
                <div className="font-medium text-stone-900">
                  {s.name} <span className="ml-1 rounded bg-stone-100 px-1.5 py-0.5 text-[10px] text-stone-600">{s.transport}</span>
                </div>
                <div className="text-[11px] text-stone-500">{s.transport === "http" ? s.url : s.command}</div>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={async () => {
                    if (!s.server_id) return;
                    const d = await api.discoverMcpServer(s.server_id);
                    setMessage(d.ok ? `探测成功：发现 ${d.tools.length} 个工具` : d.error || "连接失败");
                  }}
                  className="rounded-lg border border-stone-200 px-2 py-1 text-[11px] text-stone-700 hover:bg-stone-100"
                >
                  探测工具
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    if (!s.server_id) return;
                    const r = await api.deleteMcpServer(s.server_id);
                    setServers(r.servers || []);
                  }}
                  className="rounded-lg p-1 text-stone-400 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
