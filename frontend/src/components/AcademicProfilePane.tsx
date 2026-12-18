import { useCallback, useEffect, useState } from "react";
import {
  BookMarked,
  Check,
  ChevronDown,
  ChevronUp,
  History,
  Loader2,
  PauseCircle,
  Pencil,
  PlayCircle,
  Plus,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import type {
  AcademicProfile,
  CitationStyleType,
  DisciplineType,
  MemoryDisciplineType,
  ReviewDimension,
  WritingMemoryItem,
} from "../types";
import {
  CITATION_STYLE_LABELS,
  MEMORY_DISCIPLINE_LABELS,
  REVIEW_DIMENSION_LABELS,
} from "../types";

interface Props {
  onProfileUpdated?: (profile: AcademicProfile) => void;
  onNotify?: (msg: string) => void;
}

const GRADE_OPTIONS = [
  "",
  "本科大一",
  "本科大二",
  "本科大三",
  "本科大四",
  "硕士研究生",
  "博士研究生",
] as const;

const DISCIPLINE_OPTIONS: Array<{ value: DisciplineType; label: string }> = [
  { value: "", label: "不预设（每次新建时手动选择）" },
  { value: "engineering", label: "工科（计算机 / 电子 / 机械 / 自动化等）" },
  { value: "science", label: "理科（数学 / 物理 / 化学 / 生物 / 统计等）" },
  { value: "econ_mgmt", label: "经管社科（经济 / 金融 / 管理 / 社会学等）" },
  { value: "humanities", label: "文史哲法（文学 / 历史 / 法学 / 新传等）" },
  { value: "medical_interdisciplinary", label: "医农交叉 / 通识课程" },
];

export function AcademicProfilePane({ onProfileUpdated, onNotify }: Props) {
  const [loading, setLoading] = useState(true);
  const [savingProfile, setSavingProfile] = useState(false);

  const [major, setMajor] = useState("");
  const [gradeLevel, setGradeLevel] = useState("");
  const [preferredDiscipline, setPreferredDiscipline] = useState<DisciplineType>("");
  const [defaultCitationStyle, setDefaultCitationStyle] = useState<CitationStyleType>("gbt7714");
  const [writingStyleNotes, setWritingStyleNotes] = useState("");
  const [schoolTemplateNotes, setSchoolTemplateNotes] = useState("");
  const [memoryAutoCollect, setMemoryAutoCollect] = useState(true);

  const [memories, setMemories] = useState<WritingMemoryItem[]>([]);
  const [disciplineFilter, setDisciplineFilter] = useState<"all" | MemoryDisciplineType>("all");
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());

  const [addingManual, setAddingManual] = useState(false);
  const [newSummary, setNewSummary] = useState("");
  const [newDiscipline, setNewDiscipline] = useState<MemoryDisciplineType>("general");
  const [newDimension, setNewDimension] = useState<ReviewDimension>("logic");
  const [submittingMemory, setSubmittingMemory] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState("");
  const [busyMemoryId, setBusyMemoryId] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getProfile();
      const p = res.profile;
      setMajor(p.major || "");
      setGradeLevel(p.grade_level || "");
      setPreferredDiscipline(p.preferred_discipline || "");
      setDefaultCitationStyle(p.default_citation_style || "gbt7714");
      setWritingStyleNotes(p.writing_style_notes || "");
      setSchoolTemplateNotes(p.school_template_notes || "");
      setMemoryAutoCollect(p.memory_auto_collect);
      setMemories(res.memories || []);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "读取写作档案失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveProfile = async () => {
    setSavingProfile(true);
    setStatusMessage("");
    try {
      const res = await api.saveProfile({
        major,
        grade_level: gradeLevel,
        preferred_discipline: preferredDiscipline,
        default_citation_style: defaultCitationStyle,
        writing_style_notes: writingStyleNotes,
        school_template_notes: schoolTemplateNotes,
        memory_auto_collect: memoryAutoCollect,
      });
      setMemories(res.memories || []);
      onProfileUpdated?.(res.profile);
      setStatusMessage("已保存你的个人写作档案，后续新建任务将自动套用偏好。");
      onNotify?.("已保存个人写作档案");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "保存写作档案失败");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleAddManualMemory = async () => {
    if (!newSummary.trim()) return;
    setSubmittingMemory(true);
    try {
      const res = await api.createWritingMemory({
        pattern_summary: newSummary.trim(),
        discipline: newDiscipline,
        dimension: newDimension,
      });
      setMemories(res.memories);
      setNewSummary("");
      setAddingManual(false);
      onNotify?.("已添加一条个人写作避坑提醒");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "添加失败");
    } finally {
      setSubmittingMemory(false);
    }
  };

  const handleToggleMemoryStatus = async (m: WritingMemoryItem) => {
    setBusyMemoryId(m.memory_id);
    const nextStatus = m.status === "active" ? "muted" : "active";
    try {
      const res = await api.patchWritingMemory(m.memory_id, { status: nextStatus });
      setMemories(res.memories);
      onNotify?.(nextStatus === "active" ? "已开启该条写作提醒" : "已暂停该条写作提醒");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "更新状态失败");
    } finally {
      setBusyMemoryId(null);
    }
  };

  const handleSaveEditMemory = async (memoryId: string) => {
    if (!editingText.trim()) return;
    setBusyMemoryId(memoryId);
    try {
      const res = await api.patchWritingMemory(memoryId, {
        pattern_summary: editingText.trim(),
      });
      setMemories(res.memories);
      setEditingId(null);
      setEditingText("");
      onNotify?.("已更新提醒内容");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "修改失败");
    } finally {
      setBusyMemoryId(null);
    }
  };

  const handleDeleteMemory = async (memoryId: string) => {
    setBusyMemoryId(memoryId);
    try {
      const res = await api.deleteWritingMemory(memoryId);
      setMemories(res.memories);
      onNotify?.("已删除该条记录");
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "删除失败");
    } finally {
      setBusyMemoryId(null);
    }
  };

  const toggleExpandSource = (id: string) => {
    setExpandedSources((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const filteredMemories =
    disciplineFilter === "all"
      ? memories
      : memories.filter((m) => m.discipline === disciplineFilter);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12 text-xs text-stone-400">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-claude-500" />
        正在加载你的写作档案…
      </div>
    );
  }

  return (
    <div data-testid="academic-profile-pane" className="space-y-4">
      {/* Section 1: Basic Profile & Defaults */}
      <div className="space-y-3 rounded-2xl border border-stone-200/85 bg-white/85 p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <BookMarked className="h-4 w-4 text-claude-600" />
            <h3 className="text-xs font-bold text-stone-800">个人学习信息与默认习惯</h3>
          </div>
          <span className="text-[10.5px] text-stone-400">新建作业时自动带入，单次任务可随时覆盖</span>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-stone-600">所学专业</label>
            <input
              type="text"
              data-testid="profile-major-input"
              value={major}
              onChange={(e) => setMajor(e.target.value)}
              placeholder="如：金融学 / 计算机科学与技术"
              className="w-full rounded-xl border border-stone-200/90 bg-white px-3 py-1.5 text-xs text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-stone-600">当前年级</label>
            <select
              data-testid="profile-grade-select"
              value={gradeLevel}
              onChange={(e) => setGradeLevel(e.target.value)}
              className="w-full rounded-xl border border-stone-200/90 bg-white px-3 py-1.5 text-xs text-stone-800 focus:border-claude-400 focus:outline-none"
            >
              {GRADE_OPTIONS.map((g) => (
                <option key={g || "empty"} value={g}>
                  {g || "未设置"}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-stone-600">常写学科大类</label>
            <select
              data-testid="profile-discipline-select"
              value={preferredDiscipline}
              onChange={(e) => setPreferredDiscipline(e.target.value as DisciplineType)}
              className="w-full rounded-xl border border-stone-200/90 bg-white px-3 py-1.5 text-xs text-stone-800 focus:border-claude-400 focus:outline-none"
            >
              {DISCIPLINE_OPTIONS.map((opt) => (
                <option key={opt.value || "none"} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-stone-600">默认参考文献格式</label>
            <select
              data-testid="profile-citation-select"
              value={defaultCitationStyle}
              onChange={(e) => setDefaultCitationStyle(e.target.value as CitationStyleType)}
              className="w-full rounded-xl border border-stone-200/90 bg-white px-3 py-1.5 text-xs text-stone-800 focus:border-claude-400 focus:outline-none"
            >
              {(Object.keys(CITATION_STYLE_LABELS) as CitationStyleType[]).map((k) => (
                <option key={k} value={k}>
                  {CITATION_STYLE_LABELS[k]}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-stone-600">
              个人写作风格偏好（选填）
            </label>
            <textarea
              rows={2}
              data-testid="profile-style-notes"
              value={writingStyleNotes}
              onChange={(e) => setWritingStyleNotes(e.target.value)}
              placeholder="如：行文克制简洁，重数据图表与公式推导，少用抒情长句"
              className="w-full resize-none rounded-xl border border-stone-200/90 bg-white px-3 py-1.5 text-xs leading-relaxed text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-stone-600">
              学校常用排版或格式要求（选填）
            </label>
            <textarea
              rows={2}
              data-testid="profile-school-notes"
              value={schoolTemplateNotes}
              onChange={(e) => setSchoolTemplateNotes(e.target.value)}
              placeholder="如：正文小四宋体 1.5 倍行距，图表标题序号与名称用空格不用冒号"
              className="w-full resize-none rounded-xl border border-stone-200/90 bg-white px-3 py-1.5 text-xs leading-relaxed text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-stone-200/70 pt-2.5">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-stone-700">
            <input
              type="checkbox"
              data-testid="profile-auto-collect-toggle"
              checked={memoryAutoCollect}
              onChange={(e) => setMemoryAutoCollect(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-stone-300 text-claude-600 focus:ring-claude-400"
            />
            <span>自动从我确认采纳的审校建议中汇总常犯易错点（忽略的建议绝不记录）</span>
          </label>

          <button
            type="button"
            data-testid="profile-save-btn"
            disabled={savingProfile}
            onClick={() => void handleSaveProfile()}
            className="brand-gradient-bg inline-flex items-center gap-1.5 rounded-xl px-4 py-1.5 text-xs font-semibold text-white shadow-2xs transition hover:opacity-95 disabled:opacity-50"
          >
            {savingProfile ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
            保存写作档案
          </button>
        </div>

        {statusMessage && (
          <div className="rounded-xl bg-teal-50/90 px-3 py-1.5 text-[11px] text-teal-800 ring-1 ring-teal-200/80">
            {statusMessage}
          </div>
        )}
      </div>

      {/* Section 2: Traceable Cross-Session Writing Weakness Reminders */}
      <div className="space-y-2.5 rounded-2xl border border-stone-200/85 bg-white/85 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5">
              <Sparkles className="h-4 w-4 text-amber-600" />
              <h3 className="text-xs font-bold text-stone-800">
                我的历史易错点避坑清单（共 {memories.length} 条）
              </h3>
            </div>
            <p className="mt-0.5 text-[11px] text-stone-500">
              仅在正文撰写与终审阶段按同门类学科精选前 5 条提醒 AI 主动规避，完全透明可控
            </p>
          </div>

          <button
            type="button"
            data-testid="add-manual-memory-btn"
            onClick={() => setAddingManual((v) => !v)}
            className="inline-flex items-center gap-1 rounded-xl border border-claude-200 bg-claude-50/70 px-2.5 py-1.5 text-[11px] font-semibold text-claude-700 transition hover:bg-claude-100/80"
          >
            <Plus className="h-3.5 w-3.5" />
            手动添加提醒
          </button>
        </div>

        {/* Manual Memory Creation Form */}
        {addingManual && (
          <div className="space-y-2 rounded-xl border border-claude-200/80 bg-claude-50/35 p-3">
            <div className="grid grid-cols-2 gap-2">
              <select
                value={newDiscipline}
                onChange={(e) => setNewDiscipline(e.target.value as MemoryDisciplineType)}
                className="rounded-lg border border-stone-200 bg-white px-2.5 py-1 text-[11px] text-stone-700 focus:border-claude-400 focus:outline-none"
              >
                {(Object.keys(MEMORY_DISCIPLINE_LABELS) as MemoryDisciplineType[]).map((k) => (
                  <option key={k} value={k}>
                    适用：{MEMORY_DISCIPLINE_LABELS[k]}
                  </option>
                ))}
              </select>

              <select
                value={newDimension}
                onChange={(e) => setNewDimension(e.target.value as ReviewDimension)}
                className="rounded-lg border border-stone-200 bg-white px-2.5 py-1 text-[11px] text-stone-700 focus:border-claude-400 focus:outline-none"
              >
                {(Object.keys(REVIEW_DIMENSION_LABELS) as ReviewDimension[]).map((k) => (
                  <option key={k} value={k}>
                    分类：{REVIEW_DIMENSION_LABELS[k]}
                  </option>
                ))}
              </select>
            </div>

            <input
              type="text"
              data-testid="manual-memory-input"
              value={newSummary}
              onChange={(e) => setNewSummary(e.target.value)}
              placeholder="输入希望 AI 每次帮你留意规避的习惯问题，如：实证回归表后必须紧跟经济含义解读"
              className="w-full rounded-lg border border-stone-200 bg-white px-3 py-1.5 text-xs text-stone-800 placeholder:text-stone-400 focus:border-claude-400 focus:outline-none"
            />

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAddingManual(false)}
                className="rounded-lg px-2.5 py-1 text-[11px] text-stone-500 hover:bg-stone-100"
              >
                取消
              </button>
              <button
                type="button"
                data-testid="manual-memory-submit-btn"
                disabled={submittingMemory || !newSummary.trim()}
                onClick={() => void handleAddManualMemory()}
                className="brand-gradient-bg inline-flex items-center gap-1 rounded-lg px-3 py-1 text-[11px] font-semibold text-white disabled:opacity-50"
              >
                {submittingMemory && <Loader2 className="h-3 w-3 animate-spin" />}
                确认添加
              </button>
            </div>
          </div>
        )}

        {/* Discipline Filter Chips */}
        {memories.length > 0 && (
          <div className="flex flex-wrap items-center gap-1">
            {(
              [
                ["all", "全部"],
                ["general", "通用"],
                ["engineering", "工科"],
                ["science", "理科"],
                ["econ_mgmt", "经管社科"],
                ["humanities", "文史哲法"],
                ["medical_interdisciplinary", "医农交叉"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setDisciplineFilter(key)}
                className={`rounded-full px-2.5 py-0.5 text-[10.5px] font-medium transition ${
                  disciplineFilter === key
                    ? "bg-claude-600 text-white"
                    : "bg-stone-100 text-stone-600 hover:bg-stone-200/75"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        )}

        {/* Memory Cards */}
        <div data-testid="profile-memory-list" className="max-h-[250px] space-y-2 overflow-y-auto pr-0.5">
          {filteredMemories.length === 0 ? (
            <div className="rounded-xl border border-dashed border-stone-200 bg-stone-50/60 px-4 py-6 text-center text-xs text-stone-400">
              暂无历史易错点记录。在右侧「审校」页签中采纳修改建议后会自动沉淀到这里，也可点击右上角手动添加。
            </div>
          ) : (
            filteredMemories.map((m) => {
              const isEditing = editingId === m.memory_id;
              const isBusy = busyMemoryId === m.memory_id;
              const sourcesOpen = expandedSources.has(m.memory_id);
              return (
                <div
                  key={m.memory_id}
                  data-testid={`memory-item-${m.memory_id}`}
                  className={`rounded-xl border p-3 transition ${
                    m.status === "muted"
                      ? "border-stone-200/70 bg-stone-50/70 opacity-75"
                      : "border-stone-200/90 bg-white"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
                      {m.status === "active" ? (
                        <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700 ring-1 ring-emerald-200/80">
                          生效中
                        </span>
                      ) : m.status === "observing" ? (
                        <span
                          className="rounded-full bg-amber-50 px-2 py-0.5 font-medium text-amber-800 ring-1 ring-amber-200/80"
                          title="非关键问题首次出现先记入观察，再次出现将自动生效，也可点击右侧立即开启"
                        >
                          观察中（可手动开启）
                        </span>
                      ) : (
                        <span className="rounded-full bg-stone-100 px-2 py-0.5 font-medium text-stone-500">
                          已暂停提醒
                        </span>
                      )}

                      <span className="rounded-md bg-claude-50 px-1.5 py-0.5 font-medium text-claude-700">
                        {REVIEW_DIMENSION_LABELS[m.dimension] || m.dimension_label}
                      </span>

                      <span className="rounded-md bg-stone-100 px-1.5 py-0.5 text-stone-600">
                        {MEMORY_DISCIPLINE_LABELS[m.discipline] || m.discipline}
                      </span>

                      <span className="text-stone-400">
                        {m.origin === "manual" ? "手动添加" : `累计出现 ${m.evidence_count} 次`}
                      </span>
                    </div>

                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleToggleMemoryStatus(m)}
                        className="inline-flex items-center gap-0.5 rounded-lg px-2 py-0.5 text-[10.5px] font-medium text-stone-600 transition hover:bg-stone-100 hover:text-claude-700"
                        title={m.status === "active" ? "暂停在后续作业中提醒此条" : "开启在后续作业中自动提醒"}
                      >
                        {m.status === "active" ? (
                          <>
                            <PauseCircle className="h-3 w-3 text-stone-400" />
                            暂停
                          </>
                        ) : (
                          <>
                            <PlayCircle className="h-3 w-3 text-emerald-600" />
                            开启提醒
                          </>
                        )}
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => {
                          setEditingId(m.memory_id);
                          setEditingText(m.pattern_summary);
                        }}
                        className="rounded-lg p-1 text-stone-400 transition hover:bg-stone-100 hover:text-stone-700"
                        title="编辑提醒文字"
                      >
                        <Pencil className="h-3 w-3" />
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleDeleteMemory(m.memory_id)}
                        className="rounded-lg p-1 text-stone-400 transition hover:bg-rose-50 hover:text-rose-600"
                        title="删除此条记录"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </div>

                  {isEditing ? (
                    <div className="mt-2 flex items-center gap-1.5">
                      <input
                        type="text"
                        value={editingText}
                        onChange={(e) => setEditingText(e.target.value)}
                        className="flex-1 rounded-lg border border-claude-300 bg-white px-2.5 py-1 text-xs text-stone-800 focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleSaveEditMemory(m.memory_id)}
                        className="rounded-lg bg-claude-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                      >
                        保存
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg px-2 py-1 text-[11px] text-stone-500 hover:bg-stone-100"
                      >
                        取消
                      </button>
                    </div>
                  ) : (
                    <p className="mt-1.5 text-xs leading-relaxed text-stone-800">{m.pattern_summary}</p>
                  )}

                  {m.source_sessions && m.source_sessions.length > 0 && (
                    <div className="mt-1.5">
                      <button
                        type="button"
                        data-testid={`memory-source-toggle-${m.memory_id}`}
                        onClick={() => toggleExpandSource(m.memory_id)}
                        className="inline-flex items-center gap-1 text-[10.5px] font-medium text-stone-400 transition hover:text-claude-600"
                      >
                        <History className="h-3 w-3" />
                        <span>来自 {m.source_sessions.length} 次课程作业审校溯源</span>
                        {sourcesOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                      </button>
                      {sourcesOpen && (
                        <div className="mt-1.5 space-y-1 rounded-lg bg-stone-50 px-2.5 py-1.5 text-[10.5px] text-stone-500">
                          {m.source_sessions.map((src, idx) => (
                            <div key={`${src.session_id}-${src.issue_id}-${idx}`} className="flex items-center justify-between gap-2">
                              <span className="truncate">
                                《{src.course_name || src.title || "课程作业"}》 · 建议编号 {src.issue_id}
                              </span>
                              <span className="shrink-0 font-mono text-[10px] text-stone-400">
                                {(src.recorded_at || "").slice(0, 10)}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
