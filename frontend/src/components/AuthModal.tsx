import { useState } from "react";
import { GraduationCap, Sparkles } from "lucide-react";
import { api, setStoredToken } from "../api";
import type { AuthUser, QuotaStatus } from "../types";

interface Props {
  allowDemo: boolean;
  onSuccess: (user: AuthUser, quota: QuotaStatus) => void;
}

export function AuthModal({ allowDemo, onSuccess }: Props) {
  const [tab, setTab] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [studentId, setStudentId] = useState("");
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res =
        tab === "login"
          ? await api.login({ username, password })
          : await api.register({ username, password, student_id: studentId, email });
      setStoredToken(res.token);
      onSuccess(res.user, res.quota);
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败");
    } finally {
      setLoading(false);
    }
  };

  const handleDemo = async () => {
    setError("");
    setLoading(true);
    try {
      const res = await api.demoLogin();
      setStoredToken(res.token);
      onSuccess(res.user, res.quota);
    } catch (err) {
      setError(err instanceof Error ? err.message : "演示登录失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="aurora-canvas flex min-h-screen items-center justify-center p-4">
      <div className="glass-card w-full max-w-[420px] rounded-3xl p-8">
        <div className="mb-6 text-center">
          <div className="brand-gradient-bg mx-auto mb-3.5 flex h-12 w-12 items-center justify-center rounded-2xl text-white shadow-md shadow-violet-300/50">
            <GraduationCap className="h-6 w-6" />
          </div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900">Course Paper Writer</h1>
          <p className="mt-1 text-xs text-slate-500">
            面向全体本科生的结课论文 · 实验报告 · 课程设计协作工作台
          </p>
        </div>

        <div className="mb-5 grid grid-cols-2 rounded-2xl bg-violet-50/80 p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => {
              setTab("login");
              setError("");
            }}
            className={`rounded-xl py-2 transition ${
              tab === "login" ? "bg-white text-violet-700 shadow-sm" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            账号登录
          </button>
          <button
            type="button"
            onClick={() => {
              setTab("register");
              setError("");
            }}
            className={`rounded-xl py-2 transition ${
              tab === "register" ? "bg-white text-violet-700 shadow-sm" : "text-slate-500 hover:text-slate-800"
            }`}
          >
            新生注册
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">
              {tab === "login" ? "用户名 / 校园邮箱" : "用户名"}
            </label>
            <input
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={tab === "login" ? "输入用户名或邮箱" : "2–32 位中英文或数字"}
              className="w-full rounded-xl border border-violet-200/80 bg-white/90 px-3.5 py-2.5 text-sm text-slate-800 outline-none transition focus:border-violet-400 focus:ring-2 focus:ring-violet-200/60"
            />
          </div>

          {tab === "register" && (
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">学号（选填）</label>
                <input
                  value={studentId}
                  onChange={(e) => setStudentId(e.target.value)}
                  placeholder="如 20240108"
                  className="w-full rounded-xl border border-violet-200/80 bg-white/90 px-3 py-2 text-xs text-slate-800 outline-none focus:border-violet-400"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">校园邮箱（选填）</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@edu.cn"
                  className="w-full rounded-xl border border-violet-200/80 bg-white/90 px-3 py-2 text-xs text-slate-800 outline-none focus:border-violet-400"
                />
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">密码</label>
            <input
              required
              type="password"
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="至少 6 位密码"
              className="w-full rounded-xl border border-violet-200/80 bg-white/90 px-3.5 py-2.5 text-sm text-slate-800 outline-none transition focus:border-violet-400 focus:ring-2 focus:ring-violet-200/60"
            />
          </div>

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-600">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="brand-gradient-bg w-full rounded-xl py-2.5 text-sm font-semibold text-white shadow-md shadow-violet-300/40 transition hover:opacity-95 disabled:opacity-50"
          >
            {loading ? "处理中…" : tab === "login" ? "进入写作工作台" : "创建学生账号"}
          </button>
        </form>

        {allowDemo && (
          <div className="mt-5 border-t border-violet-100 pt-4">
            <button
              type="button"
              disabled={loading}
              onClick={handleDemo}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-pink-200/90 bg-gradient-to-r from-blue-50/80 via-violet-50/80 to-pink-50/80 py-2.5 text-xs font-semibold text-violet-700 transition hover:border-violet-300 hover:shadow-sm disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5 text-pink-500" />
              免注册 · 一键体验离线演示账号
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
