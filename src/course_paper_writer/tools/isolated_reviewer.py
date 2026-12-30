"""Context-isolated manuscript reviewer + deterministic academic pre-audit rules.

Eliminates author self-review blind spots in API mode by running a clean single-turn review
with zero drafting chat history—injecting only the rubric_peer_review specification, assignment
brief/rubrics, consistency ledger, and assembled section drafts. Always pairs with fast
deterministic rule checks so offline / local CLI environments get reliable structured issues too.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from course_paper_writer.config import Settings
from course_paper_writer.evidence_store import EvidenceStore, ReviewerBackendKind, ReviewExecStatus
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import (
    DEFAULT_AUDIT_GATE_LABELS,
    AuditGate,
    AuditGateId,
    ReviewDimension,
    ReviewIssue,
    ReviewSeverity,
    SessionState,
    SQLiteSessionStore,
    estimate_academic_word_count,
)
from course_paper_writer.tools.exporter import _count_markdown_references

LONG_MANUSCRIPT_CHUNK_THRESHOLD = 20_000

_VALID_DIMENSIONS: frozenset[str] = frozenset(
    {"logic", "evidence_refs", "narrative_deai", "format_consistency", "rubric_gap"}
)
_VALID_SEVERITIES: frozenset[str] = frozenset({"critical", "major", "minor"})

_DEAI_CLICHE_PATTERNS: tuple[str, ...] = (
    "综上所述，不难发现",
    "随着科技的飞速发展",
    "随着人工智能的迅猛发展",
    "具有重要意义",
    "完美解决了所有问题",
    "毋庸置疑",
    "总而言之，本文的研究",
    "在当今数字化时代",
)

_ISOLATED_REVIEW_SYSTEM_PROMPT = """你是一位严谨、客观、完全独立的高校课程论文与实验报告盲审专家。
你没有参与这篇稿件的撰写，请彻底摒弃“顺着作者思路夸奖”的倾向，对照教师作业要求、评分点与学术规范执行严格审校。

你必须仅输出一个合法的 JSON 对象（不要输出额外解释文字），格式如下：
{
  "summary": "100字以内的整体审校结论（指出核心优点与最需优先修改的短板）",
  "issues": [
    {
      "dimension": "logic | evidence_refs | narrative_deai | format_consistency | rubric_gap",
      "severity": "critical | major | minor",
      "section_id": "对应章节编号（如 sec1 / 1 / 2.1；全文级问题留空字符串）",
      "quote": "定位到的原文问题片段（不超过100字，无精确片段可留空）",
      "problem": "用学生一眼能看懂的通俗中文指出具体问题（避免生硬术语）",
      "suggestion": "可直接落地执行的具体修改建议（告诉学生或AI该怎么改、补什么证据）"
    }
  ]
}

分级标准：
- critical：核心评分点遗漏、未填完的占位符、严重逻辑硬伤、数据/引文明显失实或编号悬空、字数严重不达标；
- major：论证链条跳跃、实验误差/稳健性分析流于表面、图表缺少正文解读、公式符号未说明物理含义或单位；
- minor：AI 套话过渡句、排版细节瑕疵、术语表述轻微不一致。
请控制在 3~10 条最有价值、最可操作的问题，不要凑数。"""


def _extract_json_payload(raw_text: str) -> dict[str, Any] | None:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return {"issues": data, "summary": ""}
    except Exception:
        return None
    return None


def _snippet_around(text: str, needle: str, max_len: int = 100) -> str:
    idx = text.find(needle)
    if idx == -1:
        return needle[:max_len]
    half = max(15, (max_len - len(needle)) // 2)
    start = max(0, idx - half)
    end = min(len(text), idx + len(needle) + half)
    snippet = re.sub(r"\s+", " ", text[start:end]).strip()
    return snippet[:max_len]


def _locate_section_for_needle(needle: str, drafts: list[dict[str, Any]]) -> str:
    for d in drafts:
        if needle in str(d.get("content_md") or ""):
            return str(d.get("section_id") or "")
    return ""


def run_rule_based_review(
    state: SessionState,
    assembled_markdown: str,
    *,
    drafts: list[dict[str, Any]] | None = None,
    only_section_id: str = "",
) -> list[dict[str, Any]]:
    """Fast deterministic pre-review covering rubric gaps, word counts, placeholders, refs, and AI clichés."""
    issues: list[dict[str, Any]] = []
    draft_list = list(drafts or [])
    md = (assembled_markdown or "").strip()

    if not md:
        issues.append(
            {
                "dimension": "rubric_gap",
                "severity": "critical",
                "section_id": only_section_id,
                "quote": "",
                "problem": "当前还没有已保存的正文草稿，无法开展有效内容审校。",
                "suggestion": "请先分章撰写并保存正文草稿（或在对话框让 AI 先写完第一章并保存），再发起审校。",
            }
        )
        return issues

    # 1. Missing outline section drafts (full-paper review only)
    if not only_section_id and state.outline_sections and draft_list:
        saved_ids = {str(d.get("section_id") or "").strip() for d in draft_list}
        for sec in state.outline_sections:
            if sec.section_id.strip() not in saved_ids:
                issues.append(
                    {
                        "dimension": "rubric_gap",
                        "severity": "critical",
                        "section_id": sec.section_id,
                        "quote": "",
                        "problem": f"大纲章节「{sec.title}」尚未保存正文草稿，全文结构不完整。",
                        "suggestion": f"请按大纲完成「{sec.title}」的正文撰写并调用草稿保存，确保结构闭环。",
                    }
                )

    # 2. Uncovered rubric items
    for r in state.rubric_items:
        if r.covered or r.coverage_status == "covered":
            continue
        mapped_sec = r.mapped_sections[0] if r.mapped_sections else ""
        if only_section_id and mapped_sec != only_section_id:
            continue
        is_heavy = any(tok in (r.weight or "") for tok in ("25", "30", "35", "40", "50"))
        issues.append(
            {
                "dimension": "rubric_gap",
                "severity": "critical" if is_heavy else "major",
                "section_id": mapped_sec,
                "quote": "",
                "problem": f"评分要求「{r.criterion}」{f'（权重 {r.weight}）' if r.weight else ''}尚未在正文中落实确认。",
                "suggestion": (
                    f"请在{f'章节 {mapped_sec}' if mapped_sec else '对应章节'}补充针对「{r.criterion}」的"
                    f"{r.evidence_requirement or '具体分析、图表或推导证据'}，完成后标记该评分点已覆盖。"
                ),
            }
        )

    # 3. Unresolved placeholders in text or ledger
    ph_matches = re.findall(r"\[(?:待补充|待填入|待实测|TODO)[^\]]*\]", md, flags=re.IGNORECASE)
    if ph_matches:
        first_ph = ph_matches[0]
        sec_id = only_section_id or _locate_section_for_needle(first_ph, draft_list)
        issues.append(
            {
                "dimension": "format_consistency",
                "severity": "critical",
                "section_id": sec_id,
                "quote": _snippet_around(md, first_ph),
                "problem": f"正文中仍残留 {len(ph_matches)} 处未填完的占位内容（如 `{first_ph}`）。",
                "suggestion": "请用真实实验数据、运行结果或课程案例替换所有待补占位符，切勿直接带占位符交稿。",
            }
        )
    else:
        open_ledger_ph = [
            p for p in state.placeholders if not p.resolved and (not only_section_id or p.section_id == only_section_id)
        ]
        if open_ledger_ph:
            p0 = open_ledger_ph[0]
            issues.append(
                {
                    "dimension": "format_consistency",
                    "severity": "major",
                    "section_id": p0.section_id,
                    "quote": "",
                    "problem": f"仍有 {len(open_ledger_ph)} 项待补充数据/截图记录未标记完成（如：{p0.description}）。",
                    "suggestion": "核对正文是否已补齐对应实测数据或截图，并在确认无误后关闭该待补项。",
                }
            )

    # 4. Word count constraints (full-paper review)
    if not only_section_id:
        wc = estimate_academic_word_count(md)
        fc = state.assignment_brief.format_constraints if state.assignment_brief else None
        min_words = fc.min_words if fc and fc.min_words else (
            int(state.project_meta.target_word_count * 0.85) if state.project_meta.target_word_count else None
        )
        max_words = fc.max_words if fc and fc.max_words else None
        if min_words and wc < min_words:
            issues.append(
                {
                    "dimension": "format_consistency",
                    "severity": "major",
                    "section_id": "",
                    "quote": "",
                    "problem": f"当前全文约 {wc} 字，低于作业最低字数要求（{min_words} 字，还差约 {min_words - wc} 字）。",
                    "suggestion": "建议在核心方法、实验结果解读或案例讨论章节补充具体推导与对比细节，避免空洞扩写。",
                }
            )
        elif max_words and wc > max_words:
            issues.append(
                {
                    "dimension": "format_consistency",
                    "severity": "major",
                    "section_id": "",
                    "quote": "",
                    "problem": f"当前全文约 {wc} 字，超出了作业字数上限（{max_words} 字，超出约 {wc - max_words} 字）。",
                    "suggestion": "建议精简引言背景铺垫与重复性过渡段落，保留核心论证、图表与结论。",
                }
            )

        # Reference count & citation bracket bounds
        min_refs = fc.min_references if fc and fc.min_references else None
        total_refs = max(len(state.verified_references), _count_markdown_references(md))
        if min_refs and total_refs < min_refs:
            issues.append(
                {
                    "dimension": "evidence_refs",
                    "severity": "major",
                    "section_id": "",
                    "quote": "",
                    "problem": f"作业要求不少于 {min_refs} 篇参考文献，目前仅检索/列入 {total_refs} 篇。",
                    "suggestion": "请补充检索与主题直接相关的近五年核心文献并在文献综述或方法讨论中规范引用。",
                }
            )

        cite_nums = [
            int(n)
            for n in re.findall(r"\[(\d{1,2})\]", md)
            if 1 <= int(n) <= 99
        ]
        if cite_nums and total_refs > 0 and max(cite_nums) > total_refs:
            bad_num = max(cite_nums)
            needle = f"[{bad_num}]"
            issues.append(
                {
                    "dimension": "evidence_refs",
                    "severity": "critical",
                    "section_id": _locate_section_for_needle(needle, draft_list),
                    "quote": _snippet_around(md, needle),
                    "problem": f"正文出现了文献引用角标 `[{bad_num}]`，但当前参考文献列表仅有 {total_refs} 篇，编号对不上。",
                    "suggestion": "请核对并重排正文引用角标与文末参考文献序号，确保每一处角标都有真实文献一一对应。",
                }
            )

    # 5. Thin sections check
    target_drafts = [
        d for d in draft_list if not only_section_id or str(d.get("section_id") or "") == only_section_id
    ]
    outline_by_id = {s.section_id: s for s in state.outline_sections}
    for d in target_drafts:
        sid = str(d.get("section_id") or "")
        title = str(d.get("title") or sid)
        if any(k in title.lower() for k in ("参考文献", "references", "致谢")):
            continue
        sec_wc = int(d.get("word_count") or estimate_academic_word_count(str(d.get("content_md") or "")))
        out_sec = outline_by_id.get(sid)
        min_sec_wc = max(80, int(out_sec.target_words * 0.4)) if (out_sec and out_sec.target_words) else 80
        if sec_wc < min_sec_wc:
            issues.append(
                {
                    "dimension": "logic",
                    "severity": "major",
                    "section_id": sid,
                    "quote": str(d.get("content_md") or "")[:90].strip(),
                    "problem": f"章节「{title}」目前仅有 {sec_wc} 字，篇幅偏单薄，论证尚未充分展开。",
                    "suggestion": f"请围绕「{title}」补充具体的原理推导、案例/数据分析或图表讨论。",
                }
            )

    # 6. AI clichés check
    for cliche in _DEAI_CLICHE_PATTERNS:
        if cliche in md:
            sec_id = only_section_id or _locate_section_for_needle(cliche, draft_list)
            issues.append(
                {
                    "dimension": "narrative_deai",
                    "severity": "minor",
                    "section_id": sec_id,
                    "quote": _snippet_around(md, cliche),
                    "problem": f"包含明显的模板化套话「{cliche}」，容易让老师觉得空泛或有 AI 腔。",
                    "suggestion": "删掉空泛过渡句，直接写出本章得到的具体数值结果、对比发现或适用条件。",
                }
            )
            break

    # 7. Caption colon check
    colon_m = re.search(r"(?:^|\n)\s*((?:图|表)\s*\d+(?:[-.]\d+)?\s*[:：][^\n]{0,40})", md)
    if colon_m:
        hit = colon_m.group(1).strip()
        issues.append(
            {
                "dimension": "format_consistency",
                "severity": "minor",
                "section_id": only_section_id or _locate_section_for_needle(hit, draft_list),
                "quote": hit[:100],
                "problem": f"图表标题使用了冒号（`{hit[:24]}`），不符合中文学术排版习惯。",
                "suggestion": "将图表编号与标题之间的冒号改为空格，例如改为 `图 1 实验装置示意图`。",
            }
        )

    return issues


def _build_isolated_user_payload(
    state: SessionState,
    markdown_text: str,
    *,
    only_section_id: str = "",
) -> str:
    blocks: list[str] = []
    meta = state.project_meta
    blocks.append(
        "【课程与稿件基本信息】\n"
        f"- 课程名称：{meta.course_name or '未填'} | 学科大类：{meta.discipline or '通用'} | 任务类型：{state.scenario or '课程论文'}\n"
        f"- 论文题目：{meta.title or '未命名'} | 目标字数：{meta.target_word_count or '未指定'} | 引文格式：{meta.citation_style}"
    )

    if state.assignment_brief:
        b = state.assignment_brief
        fc = b.format_constraints
        blocks.append(
            "【教师作业要求摘要】\n"
            f"- 核心要求：{b.task_summary or '无'}\n"
            f"- 字数/文献约束：最低字数={fc.min_words or '无'}, 最高字数={fc.max_words or '无'}, 最低文献篇数={fc.min_references or '无'}\n"
            f"- 必含章节：{', '.join(fc.required_sections) or '无'}\n"
            f"- 红线禁忌：{'；'.join(b.prohibitions) or '无'}"
        )

    if state.rubric_items:
        r_lines = [
            f"  - {r.rubric_id}: {r.criterion}（权重:{r.weight or '-'}，承接章节:{','.join(r.mapped_sections) or '未分配'}，当前状态:{r.coverage_status}）"
            for r in state.rubric_items
        ]
        blocks.append("【评分标准清单】\n" + "\n".join(r_lines))

    if state.outline_sections:
        o_lines = [f"  - {s.section_id}: {s.title}" for s in state.outline_sections]
        blocks.append("【章节大纲编号对照】\n" + "\n".join(o_lines))

    if state.symbol_table:
        s_lines = [f"  - {s.symbol}: {s.meaning} ({s.unit})" for s in state.symbol_table[:25]]
        blocks.append("【已登记符号表】\n" + "\n".join(s_lines))

    if state.verified_references:
        ref_lines = [
            f"  - [{r.ref_index}] {r.formatted_citation} (核验状态:{r.verification_status})"
            for r in state.verified_references[:30]
        ]
        blocks.append("【已核验参考文献清单】\n" + "\n".join(ref_lines))

    scope_note = f"（仅审校章节 `{only_section_id}`）" if only_section_id else "（全文草稿）"
    blocks.append(f"【待审校正文草稿{scope_note}】\n\n{markdown_text}")
    return "\n\n".join(blocks)


def _split_long_manuscript_chunks(
    markdown_text: str,
    drafts: list[dict[str, Any]],
    *,
    max_chunk_chars: int = LONG_MANUSCRIPT_CHUNK_THRESHOLD,
) -> list[tuple[str, str]]:
    """Split >20,000-char manuscripts by section + cross-section digest so tail chapters NEVER get truncated (fixes D1)."""
    if len(markdown_text) <= max_chunk_chars:
        return [("full", markdown_text)]

    chunks: list[tuple[str, str]] = []
    if drafts:
        cur_labels: list[str] = []
        cur_parts: list[str] = []
        cur_len = 0
        for d in drafts:
            sid = str(d.get("section_id") or "")
            title = str(d.get("title") or sid)
            body = str(d.get("content_md") or "").strip()
            block = body if body.lstrip().startswith("#") else f"## {title}\n\n{body}"
            # If a single section exceeds max_chunk_chars, slice it cleanly into overlapping windows
            if len(block) > max_chunk_chars:
                if cur_parts:
                    chunks.append((",".join(cur_labels), "\n\n".join(cur_parts)))
                    cur_labels, cur_parts, cur_len = [], [], 0
                step = max_chunk_chars - 500
                for start in range(0, len(block), step):
                    part = block[start : start + max_chunk_chars]
                    chunks.append((f"{sid}#part{start // step + 1}", part))
                continue
            if cur_len + len(block) > max_chunk_chars and cur_parts:
                chunks.append((",".join(cur_labels), "\n\n".join(cur_parts)))
                cur_labels, cur_parts, cur_len = [], [], 0
            cur_labels.append(sid)
            cur_parts.append(block)
            cur_len += len(block)
        if cur_parts:
            chunks.append((",".join(cur_labels), "\n\n".join(cur_parts)))

        # Add compact cross-section consistency check payload covering numbers/sample-sizes across ALL chapters
        digest_lines: list[str] = ["【跨章节数据、符号与结论一致性比对摘录】"]
        for d in drafts:
            sid = str(d.get("section_id") or "")
            title = str(d.get("title") or sid)
            body = str(d.get("content_md") or "")
            nums = re.findall(r"(?:[Nn]\s*=\s*\d+|p\s*[<=>]\s*0?\.\d+|\d+(?:\.\d+)?%)", body)[:12]
            head = re.sub(r"\s+", " ", body[:400]).strip()
            tail = re.sub(r"\s+", " ", body[-400:]).strip() if len(body) > 400 else ""
            digest_lines.append(
                f"- 章节 {sid} ({title}): 关键数值={', '.join(nums) or '无'} | 开头={head} | 结尾={tail}"
            )
        chunks.append(("cross_section", "\n".join(digest_lines)))
        return chunks

    # Fallback: raw markdown without section drafts
    step = max_chunk_chars - 500
    for idx, start in enumerate(range(0, len(markdown_text), step), start=1):
        chunks.append((f"chunk_{idx}", markdown_text[start : start + max_chunk_chars]))
    return chunks


class ReviewerBackend:
    """Unified independent reviewer backend interface (API / LocalCLI / RuleOnly)."""

    backend_kind: ReviewerBackendKind = "rule_only"

    async def review(
        self,
        *,
        state: SessionState,
        markdown_text: str,
        drafts: list[dict[str, Any]],
        prompts: PromptManager,
        only_section_id: str = "",
    ) -> tuple[list[dict[str, Any]], str, ReviewExecStatus, str]:
        raise NotImplementedError


class RuleOnlyReviewer(ReviewerBackend):
    backend_kind: ReviewerBackendKind = "rule_only"

    async def review(
        self,
        *,
        state: SessionState,
        markdown_text: str,
        drafts: list[dict[str, Any]],
        prompts: PromptManager,
        only_section_id: str = "",
    ) -> tuple[list[dict[str, Any]], str, ReviewExecStatus, str]:
        return [], "", "degraded", "未配置独立审校模型，仅执行确定性规则审校。"


class APIReviewer(ReviewerBackend):
    """Context-isolated single-turn API reviewer with automatic >20,000-char chunking (fixes D1)."""

    backend_kind: ReviewerBackendKind = "api"

    def __init__(self, settings: Settings | None, llm_client: Any | None = None) -> None:
        self.settings = settings
        self.llm_client = llm_client

    async def review(
        self,
        *,
        state: SessionState,
        markdown_text: str,
        drafts: list[dict[str, Any]],
        prompts: PromptManager,
        only_section_id: str = "",
    ) -> tuple[list[dict[str, Any]], str, ReviewExecStatus, str]:
        client = self.llm_client
        http_client = None
        model = (self.settings.llm_model if self.settings else "deepseek-chat") or "deepseek-chat"

        if client is None:
            if self.settings is None or not self.settings.llm_api_key.strip():
                return [], "", "degraded", "缺少 API Key，已降级为规则审校。"
            try:
                import httpx
                from openai import AsyncOpenAI

                url_lower = self.settings.llm_base_url.lower()
                is_local = "://127.0.0.1" in url_lower or "://localhost" in url_lower
                http_client = (
                    httpx.AsyncClient(trust_env=False, timeout=45.0)
                    if is_local
                    else httpx.AsyncClient(timeout=45.0)
                )
                client = AsyncOpenAI(
                    api_key=self.settings.llm_api_key,
                    base_url=self.settings.llm_base_url,
                    http_client=http_client,
                    max_retries=0,
                )
            except Exception as exc:
                return [], "", "failed", f"独立审校模型连接初始化失败：{exc}"

        try:
            peer_review_spec = ""
            try:
                peer_review_spec = prompts.load_skill_prompt("rubric_peer_review")[:6000]
            except Exception:
                peer_review_spec = ""

            sys_prompt = _ISOLATED_REVIEW_SYSTEM_PROMPT
            if peer_review_spec:
                sys_prompt += "\n\n【附加审校准则摘录】\n" + peer_review_spec

            chunks = _split_long_manuscript_chunks(markdown_text, drafts)
            all_issues: list[dict[str, Any]] = []
            summaries: list[str] = []

            for label, chunk_md in chunks:
                sec_hint = only_section_id or ("" if label in ("full", "cross_section") else label.split(",")[0].split("#")[0])
                user_payload = _build_isolated_user_payload(state, chunk_md, only_section_id=sec_hint)
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_payload},
                    ],
                    temperature=0.2,
                )
                raw_out = (resp.choices[0].message.content or "") if resp.choices else ""
                parsed = _extract_json_payload(raw_out)
                if parsed is None:
                    return all_issues, "；".join(summaries), "degraded", "独立审校模型返回非标准 JSON，已采用规则审校兜底。"

                s_txt = str(parsed.get("summary") or "").strip()
                if s_txt:
                    summaries.append(s_txt)
                raw_issues = parsed.get("issues")
                if isinstance(raw_issues, list):
                    for item in raw_issues[:12]:
                        if not isinstance(item, dict):
                            continue
                        problem = str(item.get("problem") or "").strip()
                        if not problem:
                            continue
                        dim = str(item.get("dimension") or "logic").strip()
                        if dim not in _VALID_DIMENSIONS:
                            dim = "logic"
                        sev = str(item.get("severity") or "major").strip()
                        if sev not in _VALID_SEVERITIES:
                            sev = "major"
                        all_issues.append(
                            {
                                "dimension": dim,
                                "severity": sev,
                                "section_id": str(item.get("section_id") or sec_hint or "").strip(),
                                "quote": str(item.get("quote") or "").strip()[:120],
                                "problem": problem,
                                "suggestion": str(item.get("suggestion") or "").strip(),
                                "source": "isolated_reviewer",
                            }
                        )
            return all_issues, "；".join(summaries[:2]), "succeeded", ""
        except Exception as exc:
            return [], "", "failed", f"独立审校模型请求异常（{str(exc)[:90]}），已回退规则审校。"
        finally:
            if http_client is not None:
                await http_client.aclose()


class LocalCLIReviewer(ReviewerBackend):
    """Context-isolated single-turn local CLI reviewer (Codex / Antigravity / Doubao) with zero drafting history (fixes D1)."""

    backend_kind: ReviewerBackendKind = "local_cli"

    def __init__(self, settings: Settings, cli_invoke: Any | None = None) -> None:
        self.settings = settings
        self._cli_invoke = cli_invoke

    async def _default_cli_invoke(self, prompt_text: str) -> str:
        from course_paper_writer.cli_backend import (
            resolve_antigravity_command,
            resolve_codex_command,
            resolve_doubao_command,
        )
        import asyncio

        provider = self.settings.llm_provider
        cmd: list[str] | None = None
        if provider == "codex_cli":
            base = resolve_codex_command()
            if base:
                cmd = [*base, "exec", "--sandbox", "read-only", prompt_text]
        elif provider == "antigravity_cli":
            base = resolve_antigravity_command()
            if base:
                cmd = [*base, "agent", "--no-workspace", "--prompt", prompt_text]
        elif provider == "doubao_cli":
            base = resolve_doubao_command()
            if base:
                cmd = [*base, "--print", prompt_text]
        if not cmd:
            raise RuntimeError(f"未检测到可用的本地 CLI ({provider})。")
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=90)
        if proc.returncode != 0:
            raise RuntimeError((stderr_b or b"").decode("utf-8", errors="replace")[:200] or f"exit={proc.returncode}")
        return (stdout_b or b"").decode("utf-8", errors="replace")

    async def review(
        self,
        *,
        state: SessionState,
        markdown_text: str,
        drafts: list[dict[str, Any]],
        prompts: PromptManager,
        only_section_id: str = "",
    ) -> tuple[list[dict[str, Any]], str, ReviewExecStatus, str]:
        invoker = self._cli_invoke or self._default_cli_invoke
        chunks = _split_long_manuscript_chunks(markdown_text, drafts)
        all_issues: list[dict[str, Any]] = []
        summaries: list[str] = []
        try:
            for label, chunk_md in chunks:
                sec_hint = only_section_id or ("" if label in ("full", "cross_section") else label.split(",")[0].split("#")[0])
                payload = (
                    _ISOLATED_REVIEW_SYSTEM_PROMPT
                    + "\n\n"
                    + _build_isolated_user_payload(state, chunk_md, only_section_id=sec_hint)
                )
                raw_out = await invoker(payload)
                parsed = _extract_json_payload(str(raw_out or ""))
                if parsed is None:
                    return all_issues, "；".join(summaries), "degraded", "本地 CLI 独立审校返回非标准 JSON，已采用规则审校兜底。"
                s_txt = str(parsed.get("summary") or "").strip()
                if s_txt:
                    summaries.append(s_txt)
                for item in (parsed.get("issues") or [])[:12]:
                    if not isinstance(item, dict):
                        continue
                    prob = str(item.get("problem") or "").strip()
                    if not prob:
                        continue
                    dim = str(item.get("dimension") or "logic").strip()
                    sev = str(item.get("severity") or "major").strip()
                    all_issues.append(
                        {
                            "dimension": dim if dim in _VALID_DIMENSIONS else "logic",
                            "severity": sev if sev in _VALID_SEVERITIES else "major",
                            "section_id": str(item.get("section_id") or sec_hint or "").strip(),
                            "quote": str(item.get("quote") or "").strip()[:120],
                            "problem": prob,
                            "suggestion": str(item.get("suggestion") or "").strip(),
                            "source": "isolated_reviewer",
                        }
                    )
            return all_issues, "；".join(summaries[:2]), "succeeded", ""
        except Exception as exc:
            return [], "", "failed", f"本地 CLI 独立审校异常（{str(exc)[:90]}），已回退规则审校。"


def select_reviewer_backend(
    settings: Settings | None,
    *,
    llm_client: Any | None = None,
    cli_reviewer_invoke: Any | None = None,
) -> ReviewerBackend:
    if llm_client is not None:
        return APIReviewer(settings, llm_client=llm_client)
    if cli_reviewer_invoke is not None and settings is not None:
        return LocalCLIReviewer(settings, cli_invoke=cli_reviewer_invoke)
    if settings is not None:
        if settings.llm_provider in {"codex_cli", "antigravity_cli", "doubao_cli"} and settings.desktop_mode:
            return LocalCLIReviewer(settings)
        if settings.llm_provider == "api" and settings.llm_api_key.strip():
            return APIReviewer(settings)
    return RuleOnlyReviewer()


def sync_audit_gates_from_issues(state: SessionState) -> None:
    """Refresh the 4 quality gates: open, reopened, proposed_fix, and pending_verification ALL block passing (fixes D1)."""
    unresolved_statuses = {"open", "reopened", "proposed_fix", "pending_verification", "legacy_accepted_unverified"}
    active_issues = [i for i in state.review_issues if i.status in unresolved_statuses]
    dim_map: dict[AuditGateId, tuple[ReviewDimension, ...]] = {
        "logic": ("logic", "rubric_gap"),
        "evidence_refs": ("evidence_refs",),
        "narrative_deai": ("narrative_deai",),
        "format_consistency": ("format_consistency",),
    }
    gates: list[AuditGate] = []
    for gid in ("logic", "evidence_refs", "narrative_deai", "format_consistency"):
        related = [i for i in active_issues if i.dimension in dim_map[gid]]
        if any(i.severity == "critical" for i in related):
            st = "failed"
            note = f"存在 {sum(1 for i in related if i.severity == 'critical')} 项未验证通过的关键问题"
        elif any(i.severity == "major" for i in related):
            st = "warning"
            note = f"存在 {len(related)} 项待复核优化点"
        else:
            st = "passed"
            note = "未发现阻塞问题" if not related else f"仅 {len(related)} 项细节润色建议"
        gates.append(
            AuditGate(
                gate_id=gid,
                label=DEFAULT_AUDIT_GATE_LABELS[gid],
                status=st,
                notes=note,
            )
        )
    state.audit_gates = gates


async def run_isolated_review(
    *,
    state: SessionState,
    store: SQLiteSessionStore,
    prompts: PromptManager,
    settings: Settings | None = None,
    source_markdown: str = "",
    section_id: str = "",
    submitted_issues: list[dict[str, Any]] | None = None,
    replace_open: bool = True,
    llm_client: Any | None = None,
    cli_reviewer_invoke: Any | None = None,
) -> dict[str, Any]:
    """Run snapshot-bound isolated review (API / LocalCLI / RuleOnly) with non-self-attestation verification (fixes D1)."""
    clean_sec = section_id.strip()
    drafts = store.list_latest_section_drafts(state.session_id)
    ev_store = EvidenceStore(store.db_path)

    is_adhoc_override = False
    snapshot_id = ""
    if source_markdown.strip():
        target_md = source_markdown.strip()
        if drafts:
            assembled_stored = store.assemble_full_draft_markdown(state.session_id)
            if str(assembled_stored.get("markdown") or "").strip() != target_md:
                is_adhoc_override = True
    elif clean_sec:
        sec_draft = store.get_section_draft(state.session_id, clean_sec)
        target_md = str(sec_draft.get("content_md") or "").strip() if sec_draft else ""
    else:
        search_roots = (
            [settings.uploads_dir / state.session_id, settings.sandbox_dir / state.session_id]
            if settings is not None
            else []
        )
        snap = ev_store.create_manuscript_snapshot(
            state=state,
            store=store,
            search_roots=search_roots,
            delivery_level="for_review",
        )
        snapshot_id = snap["snapshot_id"]
        target_md = str(snap.get("frozen_assembled_markdown") or "").strip()

    rule_issues = run_rule_based_review(
        state,
        target_md,
        drafts=drafts if not is_adhoc_override else [],
        only_section_id=clean_sec,
    )

    llm_issues: list[dict[str, Any]] = []
    summary = ""
    warning = ""
    reviewer_backend: ReviewerBackendKind = "rule_only"
    execution_status: ReviewExecStatus = "degraded"
    engine = "deterministic_rules"

    if isinstance(submitted_issues, list) and submitted_issues:
        for item in submitted_issues:
            if not isinstance(item, dict) or not str(item.get("problem") or "").strip():
                continue
            dim = str(item.get("dimension") or "logic").strip()
            sev = str(item.get("severity") or "major").strip()
            llm_issues.append(
                {
                    "issue_id": str(item.get("issue_id") or "").strip(),
                    "dimension": dim if dim in _VALID_DIMENSIONS else "logic",
                    "severity": sev if sev in _VALID_SEVERITIES else "major",
                    "section_id": str(item.get("section_id") or clean_sec or "").strip(),
                    "quote": str(item.get("quote") or "").strip()[:120],
                    "problem": str(item.get("problem") or "").strip(),
                    "suggestion": str(item.get("suggestion") or "").strip(),
                    "source": str(item.get("source") or "active_agent"),
                }
            )
        engine = "agent_submitted+rules"
        reviewer_backend = "rule_only"
        execution_status = "degraded"
    elif target_md:
        backend = select_reviewer_backend(
            settings,
            llm_client=llm_client,
            cli_reviewer_invoke=cli_reviewer_invoke,
        )
        reviewer_backend = backend.backend_kind
        llm_issues, summary, execution_status, warning = await backend.review(
            state=state,
            markdown_text=target_md,
            drafts=drafts if not is_adhoc_override else [],
            prompts=prompts,
            only_section_id=clean_sec,
        )
        # Fix D1 zero-issue misjudgment: determine engine by backend + execution_status, NOT `if llm_issues:`
        if reviewer_backend == "api" and execution_status == "succeeded":
            engine = "isolated_llm+rules"
        elif reviewer_backend == "local_cli" and execution_status == "succeeded":
            engine = "local_cli+rules"
        else:
            engine = "deterministic_rules"

    merged_inputs: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    now_iso = datetime.now(timezone.utc).isoformat()

    for raw in [*llm_issues, *rule_issues]:
        dim = str(raw.get("dimension") or "logic")
        sec = str(raw.get("section_id") or "")
        prob = str(raw.get("problem") or "").strip()
        dedup_key = (dim, sec, prob[:28])
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        merged_inputs.append(
            {
                **raw,
                "source": raw.get("source") or "isolated_reviewer",
                "snapshot_id": snapshot_id,
                "created_at": raw.get("created_at") or now_iso,
            }
        )

    checked_sections = (
        [clean_sec]
        if clean_sec
        else [str(d.get("section_id") or "") for d in drafts if d.get("section_id")]
    )
    review_scope: Any = "adhoc_preview" if is_adhoc_override else ("section" if clean_sec else "full")

    # Ad-hoc temporary text review MUST NOT overwrite stored draft review issues or pass stored draft audit_gates (fixes D1/Reg02)
    if is_adhoc_override:
        ev_store.record_review_run(
            session_id=state.session_id,
            snapshot_id="",
            review_scope="adhoc_preview",
            reviewer_backend=reviewer_backend,
            execution_status=execution_status,
            checked_sections=[],
            issue_count=len(merged_inputs),
            critical_count=sum(1 for i in merged_inputs if i.get("severity") == "critical"),
            summary=summary or "临时文本预览审校完成（未绑定会话冻结草稿，不影响正式门禁）。",
            degraded_reason=warning,
        )
        return {
            "ok": True,
            "adhoc_preview": True,
            "snapshot_id": "",
            "engine": engine,
            "reviewer_backend": reviewer_backend,
            "execution_status": execution_status,
            "word_count": estimate_academic_word_count(target_md) if target_md else 0,
            "summary": summary or "临时文本预览审校完成（未绑定库中草稿快照，不影响正式门禁状态）。",
            "open_counts": {
                "critical": sum(1 for i in merged_inputs if i.get("severity") == "critical"),
                "major": sum(1 for i in merged_inputs if i.get("severity") == "major"),
                "minor": sum(1 for i in merged_inputs if i.get("severity") == "minor"),
                "total_open": len(merged_inputs),
            },
            "issues": merged_inputs,
            "warning": warning or "本次审校针对临时传入文本执行，不会覆盖会话已保存草稿的门禁状态。",
        }

    # Verify any previously pending_verification / proposed_fix issues against the fresh review findings
    new_problem_sigs = {(m["dimension"], m["section_id"], m["problem"][:24]) for m in merged_inputs}
    new_dims_present = {m["dimension"] for m in merged_inputs}
    for existing in state.review_issues:
        if existing.status in ("proposed_fix", "pending_verification"):
            if clean_sec and existing.section_id and existing.section_id != clean_sec:
                continue
            sig = (existing.dimension, existing.section_id, existing.problem[:24])
            still_has_placeholder = (
                "占位" in existing.problem
                and bool(re.search(r"\[(?:待补充|待填入|待实测|TODO)[^\]]*\]", target_md, re.IGNORECASE))
            )
            if sig in new_problem_sigs or still_has_placeholder:
                existing.status = "reopened"
                existing.resolved_at = ""
            elif existing.dimension not in new_dims_present or (
                execution_status == "succeeded" and reviewer_backend in ("api", "local_cli")
            ):
                existing.status = "verified"
                existing.resolved_at = now_iso

    state.upsert_review_issues(
        merged_inputs,
        replace_open=replace_open,
        scope_section_id=clean_sec,
    )

    if target_md and not clean_sec:
        sync_audit_gates_from_issues(state)

    open_like = {"open", "reopened", "proposed_fix", "pending_verification"}
    open_issues = [i for i in state.review_issues if i.status in open_like]
    counts = {
        "critical": sum(1 for i in open_issues if i.severity == "critical"),
        "major": sum(1 for i in open_issues if i.severity == "major"),
        "minor": sum(1 for i in open_issues if i.severity == "minor"),
        "total_open": len(open_issues),
    }

    run_rec = ev_store.record_review_run(
        session_id=state.session_id,
        snapshot_id=snapshot_id,
        review_scope=review_scope,
        reviewer_backend=reviewer_backend,
        execution_status=execution_status,
        checked_sections=checked_sections,
        issue_count=counts["total_open"],
        critical_count=counts["critical"],
        summary=summary,
        degraded_reason=warning,
    )
    state.latest_review_run_id = run_rec["review_run_id"]
    for iss in state.review_issues:
        if iss.status in ("open", "reopened") and not iss.review_run_id:
            iss.review_run_id = run_rec["review_run_id"]
            iss.snapshot_id = snapshot_id

    store.save_state(state)

    if not summary:
        if not target_md:
            summary = "尚未检测到已保存的正文草稿，请先完成章节草稿保存。"
        elif counts["total_open"] == 0:
            summary = "全文结构、字数与评分点核查通过，未发现明显问题。"
        else:
            summary = (
                f"共发现 {counts['total_open']} 条待处理审校建议"
                f"（关键 {counts['critical']} 条、重要 {counts['major']} 条、细节 {counts['minor']} 条）。"
            )

    res: dict[str, Any] = {
        "ok": True,
        "review_run_id": run_rec["review_run_id"],
        "snapshot_id": snapshot_id,
        "engine": engine,
        "reviewer_backend": reviewer_backend,
        "execution_status": execution_status,
        "checked_sections": checked_sections,
        "word_count": estimate_academic_word_count(target_md) if target_md else 0,
        "summary": summary,
        "open_counts": counts,
        "issues": [i.model_dump() for i in state.review_issues],
    }
    if warning:
        res["warning"] = warning
    return res
