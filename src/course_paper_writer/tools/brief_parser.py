"""Dual-engine assignment brief & rubric parser (deterministic rules + optional LLM/Vision refinement).

Extracts structured AssignmentBrief, RubricItem list, course_name, discipline, scenario, and
citation_style from uploaded coursework documents (PDF/DOCX/PPTX/TXT) or screenshots (PNG/JPG/WEBP)
without requiring heavy local OCR dependencies.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from course_paper_writer.config import Settings
from course_paper_writer.state import (
    AssignmentBrief,
    CitationStyle,
    DeliverableItem,
    DisciplineType,
    FormatConstraints,
    RubricItem,
    ScenarioType,
    SessionState,
)
from course_paper_writer.tools.file_parser import IMAGE_EXTENSIONS, _resolve_safe_path, parse_file

_DISCIPLINE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "engineering": (
        "操作系统",
        "数据结构",
        "计算机",
        "软件工程",
        "人工智能",
        "机器学习",
        "深度学习",
        "神经网络",
        "计算机视觉",
        "自然语言处理",
        "网络安全",
        "数据库",
        "编译原理",
        "单片机",
        "嵌入式",
        "电路",
        "机械",
        "自动化",
        "控制工程",
        "通信原理",
        "化工原理",
        "土木",
        "系统架构",
        "模块设计",
        "接口设计",
        "源代码",
        "源码",
        "测试用例",
        "压测",
        "性能测试",
        "算法实现",
    ),
    "science": (
        "大学物理",
        "物理实验",
        "化学实验",
        "分析化学",
        "有机化学",
        "生物实验",
        "高等数学",
        "数学分析",
        "概率论",
        "数理统计",
        "不确定度",
        "误差传递",
        "有效数字",
        "实验仪器",
        "定理证明",
        "量纲",
        "滴定",
        "光谱",
    ),
    "econ_mgmt": (
        "经济学",
        "宏观经济",
        "微观经济",
        "计量经济",
        "管理学",
        "金融学",
        "公司金融",
        "会计",
        "财务管理",
        "市场营销",
        "公共管理",
        "社会学",
        "心理学",
        "实证分析",
        "回归分析",
        "稳健性检验",
        "异质性",
        "内生性",
        "政策建议",
        "面板数据",
        "问卷调查",
    ),
    "humanities": (
        "中国近代史",
        "历史学",
        "文学",
        "哲学",
        "伦理学",
        "法学",
        "民法",
        "刑法",
        "宪法",
        "新闻传播",
        "思想政治",
        "马克思主义",
        "艺术史",
        "史料",
        "文本细读",
        "法条",
        "司法判例",
        "学术史",
        "一手文献",
    ),
    "medical_interdisciplinary": (
        "临床医学",
        "公共卫生",
        "流行病学",
        "药理学",
        "护理学",
        "农学",
        "生态学",
        "环境科学",
        "通识课",
        "通识选修",
        "病例",
        "医学伦理",
        "知情同意",
    ),
}

_COMMON_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("摘要与关键词", ("摘要", "abstract", "关键词")),
    ("引言 / 绪论", ("引言", "绪论", "研究背景")),
    ("文献综述 / 相关工作", ("文献综述", "相关工作", "国内外研究现状", "学术史回顾")),
    ("理论框架 / 实验原理", ("理论基础", "理论框架", "实验原理", "基本原理", "模型假设")),
    ("研究方法 / 系统设计", ("研究方法", "研究设计", "系统架构", "总体设计", "方案选型", "详细设计")),
    ("实验结果 / 实证与实现", ("实验结果", "实验数据", "实证分析", "系统实现", "核心实现", "案例分析")),
    ("测试验证 / 误差与稳健性分析", ("测试验证", "系统测试", "误差分析", "不确定度评定", "稳健性检验")),
    ("讨论与对策建议", ("分析与讨论", "结果讨论", "政策建议", "管理启示")),
    ("结论与展望", ("结论", "总结与展望", "结语")),
    ("参考文献", ("参考文献", "references")),
    ("附录", ("附录", "appendix")),
)

_CN_NUM_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _parse_cn_or_int(raw: str) -> int | None:
    s = raw.strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s in _CN_NUM_MAP:
        return _CN_NUM_MAP[s]
    if s.startswith("十") and len(s) == 2 and s[1] in _CN_NUM_MAP:
        return 10 + _CN_NUM_MAP[s[1]]
    return None


def _parse_word_num(num_str: str, unit_str: str = "") -> int | None:
    try:
        val = float(num_str)
    except ValueError:
        return None
    unit = unit_str.strip()
    if unit == "万":
        val *= 10000
    elif unit == "千":
        val *= 1000
    res = int(round(val))
    return res if 100 <= res <= 200_000 else None


def _infer_discipline(text: str, course_name: str = "") -> DisciplineType:
    combined = f"{course_name}\n{text}".lower()
    scores: dict[str, int] = {k: 0 for k in _DISCIPLINE_KEYWORDS}
    for disc, keywords in _DISCIPLINE_KEYWORDS.items():
        for kw in keywords:
            kw_low = kw.lower()
            if course_name and kw_low in course_name.lower():
                scores[disc] += 4
            if kw_low in combined:
                scores[disc] += 1
    best_disc, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score >= 2:
        return best_disc  # type: ignore[return-value]
    return ""


def _infer_scenario(text: str) -> ScenarioType | None:
    low = text.lower()
    scores: dict[ScenarioType, int] = {
        "term_paper": 0,
        "lab_report": 0,
        "course_design": 0,
        "polish_and_defense": 0,
    }
    for kw in ("课程设计", "课设", "系统设计报告", "大作业设计", "模块设计", "软件设计", "硬件设计"):
        if kw in low:
            scores["course_design"] += 3
    for kw in ("实验报告", "实验指导书", "实验原理", "实验步骤", "不确定度", "误差分析", "实验数据记录"):
        if kw in low:
            scores["lab_report"] += 3
    for kw in ("结课论文", "课程论文", "期末论文", "学年论文", "文献综述", "专题论文", "读书报告"):
        if kw in low:
            scores["term_paper"] += 3
    for kw in ("初稿润色", "修改意见回复", "模拟审稿", "仅制作答辩ppt"):
        if kw in low:
            scores["polish_and_defense"] += 3

    best_scen, best_score = max(scores.items(), key=lambda kv: kv[1])
    return best_scen if best_score > 0 else None


def _infer_citation_style(text: str) -> CitationStyle | None:
    up = text.upper()
    if "APA" in up and "GB/T" not in up:
        return "apa"
    if "IEEE" in up and "GB/T" not in up:
        return "ieee"
    if "GB/T" in up or "7714" in up or "国家标准" in up:
        return "gbt7714"
    return None


def _extract_course_name(text: str) -> str:
    # 1. Explicit label: 课程名称：xxx
    m = re.search(r"(?:课程名称|所属课程|科目名称|课程)\s*[:：]\s*《?([^\n《》，,；;（）()]{2,28})》?", text)
    if m:
        cand = m.group(1).strip()
        if not any(bad in cand for bad in ("论文要求", "评分标准", "任务书", "作业要求")):
            return cand

    # 2. 《课程名》 followed by coursework keywords
    m2 = re.search(
        r"《([^《》\n]{2,26})》\s*(?:课程)?(?:交叉学科)?(?:结课论文|课程论文|期末论文|课程设计|大作业|实验报告|综述报告|考核|作业要求|任务书)",
        text,
    )
    if m2:
        return m2.group(1).strip()

    # 3. Title line pattern like "操作系统课程设计任务书"
    first_lines = "\n".join(line.strip() for line in text.splitlines()[:8] if line.strip())
    m3 = re.search(
        r"(?:^|\n)(?:\d{4}[-~]\d{4}学年[^\s]*\s*)?([A-Za-z0-9\u4e00-\u9fa5]{2,18}?)(?:课程)?(?:结课论文|课程论文|期末论文|课程设计|实验报告)(?:任务书|要求|评分细则|评分标准|指导书)?",
        first_lines,
    )
    if m3:
        cand = m3.group(1).strip()
        for prefix in ("本科生", "本科", "大学", "关于", "期末"):
            if cand.startswith(prefix) and len(cand) > len(prefix) + 1:
                cand = cand[len(prefix) :]
        if 2 <= len(cand) <= 18:
            return cand
    return ""


def _extract_word_bounds(text: str) -> tuple[int | None, int | None]:
    min_w: int | None = None
    max_w: int | None = None

    # Range: 3000-5000字 / 3000~5000字 / 0.8~1.2万字
    m_range = re.search(
        r"(\d+(?:\.\d+)?)\s*(千|万)?\s*[-~～—至到]\s*(\d+(?:\.\d+)?)\s*(千|万)?\s*字",
        text,
    )
    if m_range:
        u2 = m_range.group(4) or ""
        u1 = m_range.group(2) or u2
        w1 = _parse_word_num(m_range.group(1), u1)
        w2 = _parse_word_num(m_range.group(3), u2)
        if w1 and w2:
            return min(w1, w2), max(w1, w2)

    m_min = re.search(
        r"(?:字数(?:要求)?|正文(?:字数)?|全文(?:字数)?)?[^\n。；;]{0,12}?(?:不少于|不低于|至少|>=|≥|以上)\s*(\d+(?:\.\d+)?)\s*(千|万)?\s*字",
        text,
    )
    if not m_min:
        m_min = re.search(r"(\d+(?:\.\d+)?)\s*(千|万)?\s*字\s*(?:以上|及以上)", text)
    if m_min:
        min_w = _parse_word_num(m_min.group(1), m_min.group(2) or "")

    m_max = re.search(
        r"(?:不超过|不多于|控制在|上限(?:为)?|<=|≤)\s*(\d+(?:\.\d+)?)\s*(千|万)?\s*字(?:\s*以内)?",
        text,
    )
    if not m_max:
        m_max = re.search(r"(\d+(?:\.\d+)?)\s*(千|万)?\s*字\s*(?:以内|以下)", text)
    if m_max:
        max_w = _parse_word_num(m_max.group(1), m_max.group(2) or "")

    if min_w is None and max_w is None:
        m_approx = re.search(r"(?:字数|篇幅)\s*[:：为约]?\s*(\d+(?:\.\d+)?)\s*(千|万)?\s*字(?:左右)?", text)
        if m_approx:
            approx = _parse_word_num(m_approx.group(1), m_approx.group(2) or "")
            if approx:
                min_w = approx

    if min_w and max_w and min_w > max_w:
        min_w, max_w = max_w, min_w
    return min_w, max_w


def _extract_min_references(text: str) -> int | None:
    patterns = (
        r"参考文献[^\n。；;]{0,28}?(?:不少于|不低于|至少|>=|≥)\s*([0-9]+|[一二三四五六七八九十]+)\s*(?:篇|条|项)",
        r"(?:引用\s*)?(?:不少于|不低于|至少|>=|≥)\s*([0-9]+|[一二三四五六七八九十]+)\s*(?:篇|条)\s*[^\n。；;，,]{0,16}?文献",
        r"引用\s*([0-9]+|[一二三四五六七八九十]+)\s*(?:篇|条)\s*(?:以上)?[^\n。；;，,]{0,16}?文献",
        r"参考文献\s*[:：]?\s*([0-9]+)\s*(?:篇|条)\s*(?:以上|及以上)",
    )
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            val = _parse_cn_or_int(m.group(1))
            if val and 1 <= val <= 200:
                return val
    return None


def _extract_deadline(text: str) -> str:
    patterns = (
        r"(?:截止(?:时间|日期)?|提交(?:时间|截止|期限|日期)|交稿(?:时间|日期)|Deadline)\s*[:：为]?\s*([^\n。；;]{4,42})",
        r"(\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日[^\n。；;]{0,18}?(?:前|截止|提交))",
        r"((?:第\s*\d{1,2}\s*周|\d{1,2}\s*月\s*\d{1,2}\s*日)[^\n。；;]{0,20}?(?:前提交|前上交|截止|前发送))",
    )
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1).strip().rstrip("，,")
    return ""


def _extract_deliverables(text: str, scenario: ScenarioType | None) -> list[DeliverableItem]:
    items: list[DeliverableItem] = []
    seen_kinds: set[str] = set()

    paper_label = {
        "lab_report": "实验报告正文",
        "course_design": "课程设计说明书 / 报告",
        "term_paper": "课程结课论文正文",
    }.get(scenario or "", "课程作业主文档")
    fmt_hints: list[str] = []
    if re.search(r"\bdocx?\b|word", text, re.IGNORECASE):
        fmt_hints.append("Word")
    if re.search(r"\bpdf\b", text, re.IGNORECASE):
        fmt_hints.append("PDF")
    if re.search(r"\blatex\b|\.tex\b", text, re.IGNORECASE):
        fmt_hints.append("LaTeX")
    if fmt_hints:
        paper_label += f"（{'/'.join(fmt_hints)}）"
    items.append(DeliverableItem(name=paper_label, kind="paper", required=True))
    seen_kinds.add("paper")

    if re.search(
        r"(?:(?:提交|附上|打包|包含|含|上传)[^\n。]{0,50}?(?:源代码|源码|工程代码|程序代码|代码包|github)|(?:源代码压缩包|源码压缩包|完整源代码|工程源码包))",
        text,
        re.IGNORECASE,
    ):
        items.append(DeliverableItem(name="完整源代码与可执行工程包", kind="code", required=True))
        seen_kinds.add("code")

    if re.search(r"(?:答辩|汇报|展示|提交|附上)[^\n。]{0,45}?(?:ppt|pptx|幻灯片|演示文稿)", text, re.IGNORECASE):
        is_opt = bool(re.search(r"可选[^\n。]{0,12}?(?:ppt|幻灯片)", text, re.IGNORECASE))
        items.append(DeliverableItem(name="答辩 / 课堂汇报 PPT", kind="slides", required=not is_opt))
        seen_kinds.add("slides")

    if re.search(r"(?:提交|附上|附带|上传)[^\n。]{0,45}?(?:原始数据|数据集|实验数据表|csv|excel|xlsx)", text, re.IGNORECASE):
        items.append(DeliverableItem(name="原始实验 / 实证数据文件", kind="dataset", required=True))
        seen_kinds.add("dataset")

    if re.search(r"(?:查重报告|检测报告|分工说明|实验记录单)", text):
        items.append(DeliverableItem(name="配套说明 / 检测附件", kind="appendix", required=True))
        seen_kinds.add("appendix")

    return items


def _extract_required_sections(text: str) -> list[str]:
    found: list[str] = []
    # Prioritize matching near structural requirement sentences, or explicit mentions across the brief
    for canonical, aliases in _COMMON_SECTIONS:
        for alias in aliases:
            if re.search(re.escape(alias), text, re.IGNORECASE):
                found.append(canonical)
                break
    return found


def _extract_layout_notes(text: str) -> str:
    layout_keywords = (
        "宋体",
        "黑体",
        "楷体",
        "仿宋",
        "times new roman",
        "小四",
        "四号",
        "三号",
        "五号",
        "行距",
        "1.5倍",
        "20磅",
        "22磅",
        "页边距",
        "三线表",
        "gb/t 7714",
        "7714",
        "apa",
        "ieee",
        "首行缩进",
    )
    matched_snippets: list[str] = []
    for raw_line in re.split(r"[\n。；;]", text):
        line = raw_line.strip()
        if not line or len(line) > 120:
            continue
        low = line.lower()
        if any(kw in low for kw in layout_keywords):
            if line not in matched_snippets:
                matched_snippets.append(line)
        if len(matched_snippets) >= 5:
            break
    return "；".join(matched_snippets)


def _extract_prohibitions(text: str) -> list[str]:
    prohibitions: list[str] = []
    for raw_line in re.split(r"[\n。；;]", text):
        line = raw_line.strip(" \t•·-*0123456789.、)）")
        if len(line) < 5 or len(line) > 110:
            continue
        if re.search(r"(?:严禁|禁止|不得|切勿|杜绝|不准|抄袭|剽窃|查重率|重复率|AI率|AIGC|一票否决|零分处理)", line, re.IGNORECASE):
            if line not in prohibitions:
                prohibitions.append(line)
        if len(prohibitions) >= 8:
            break
    return prohibitions


def _extract_rubrics(text: str) -> list[RubricItem]:
    rubrics: list[RubricItem] = []
    seen: set[str] = set()

    def _add(criterion: str, weight: str = "", evidence_req: str = "") -> None:
        crit = re.sub(r"\s+", " ", criterion).strip(" ：:—-·•|\t")
        if len(crit) < 2 or len(crit) > 90:
            return
        # Filter noise like pure dates or word count headers already captured
        if crit.lower() in seen or crit in ("合计", "总分", "评分维度", "评分标准", "考核项目"):
            return
        seen.add(crit.lower())
        rubrics.append(
            RubricItem(
                rubric_id=f"R{len(rubrics) + 1}",
                criterion=crit,
                weight=weight.strip(),
                evidence_requirement=re.sub(r"\s+", " ", evidence_req).strip(" ：:—-|\t"),
            )
        )

    # 1. Markdown table rows with weights/scores: | 维度 | 20% / 20分 | 细则 |
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|") and "---" not in s:
            cells = [c.strip() for c in s.strip("|").split("|") if c.strip()]
            if len(cells) >= 2:
                weight_idx = -1
                for idx, cell in enumerate(cells[:3]):
                    if re.fullmatch(r"\d{1,3}(?:\.\d+)?\s*(?:%|％|分)", cell):
                        weight_idx = idx
                        break
                if weight_idx == 1:
                    detail = "；".join(cells[2:]) if len(cells) > 2 else ""
                    _add(cells[0], cells[1], detail)
                elif weight_idx == 0 and len(cells) >= 2:
                    detail = "；".join(cells[2:]) if len(cells) > 2 else ""
                    _add(cells[1], cells[0], detail)

    # 2. Inline bullet / numbered rubric lines with explicit weight (e.g., "1. 系统架构设计（25分）：需画出总体架构图...")
    inline_pat = re.compile(
        r"(?:^|[\n；;。，,：:])\s*(?:(?:[\d一二三四五六七八九十]+[、.．)\）]|[-•·*])\s*)?"
        r"([^\n（(【\[：:|。；;，,]{2,42}?)\s*[（(【\[]\s*(\d{1,3}(?:\.\d+)?\s*(?:%|％|分)(?:\s*[/／]\s*100\s*分?)?)\s*[）)】\]]"
        r"(?:\s*[:：—-]\s*([^\n；;。]{2,140}))?"
    )
    for m in inline_pat.finditer(text):
        _add(m.group(1), m.group(2), m.group(3) or "")

    # 2b. Pattern like "文献综述：20%，要求梳理近五年核心文献"
    colon_weight_pat = re.compile(
        r"(?:^|[\n；;。])\s*(?:(?:[\d一二三四五六七八九十]+[、.．)\）]|[-•·*])\s*)?"
        r"([^\n：:|。；;，,]{2,36}?)\s*[:：]\s*(\d{1,3}(?:\.\d+)?\s*(?:%|％|分))\s*[，,。；;：:—-]?\s*([^\n；;。]{0,130})"
    )
    for m in colon_weight_pat.finditer(text):
        _add(m.group(1), m.group(2), m.group(3) or "")

    # 3. Fallback: numbered items under explicit requirement / rubric headings if no weighted items found
    if not rubrics:
        in_req_block = False
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if re.search(r"(?:评分标准|评分细则|考核要求|考核标准|具体要求|内容要求|写作要求)", line):
                in_req_block = True
                continue
            if in_req_block:
                m_item = re.match(r"^(?:[\d一二三四五六七八九十]+[、.．)\）]|[-•·*])\s*(.+)$", line)
                if m_item:
                    body = m_item.group(1).strip()
                    if "：" in body or ":" in body:
                        parts = re.split(r"[:：]", body, maxsplit=1)
                        if 2 <= len(parts[0].strip()) <= 32:
                            _add(parts[0], "", parts[1])
                            continue
                    _add(body[:56], "", body if len(body) > 56 else "")
                elif re.match(r"^[#一二三四五六七八九十]+[、.．\s]", line) and len(rubrics) >= 2:
                    in_req_block = False
            if len(rubrics) >= 8:
                break

    return rubrics[:12]


def _summarize_task(text: str, course_name: str, scenario: ScenarioType | None) -> str:
    scen_label = {
        "term_paper": "课程结课论文",
        "lab_report": "实验报告",
        "course_design": "课程设计报告",
        "polish_and_defense": "论文润色与答辩准备",
    }.get(scenario or "", "课程学术作业")
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]
    core_lines = [ln for ln in lines if len(ln) >= 8][:3]
    preview = " ".join(core_lines)[:140]
    prefix = f"《{course_name}》{scen_label}" if course_name else scen_label
    return f"{prefix}：{preview}" if preview else prefix


def heuristic_parse_brief(
    text: str,
    *,
    source_files: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministic zero-latency parser extracting brief constraints and rubrics from plain text."""
    cleaned = (text or "").strip()
    srcs = list(source_files or [])
    course_name = _extract_course_name(cleaned)
    discipline = _infer_discipline(cleaned, course_name)
    scenario = _infer_scenario(cleaned)
    citation_style = _infer_citation_style(cleaned)
    min_words, max_words = _extract_word_bounds(cleaned)
    min_refs = _extract_min_references(cleaned)
    deadline = _extract_deadline(cleaned)
    required_sections = _extract_required_sections(cleaned)
    layout_notes = _extract_layout_notes(cleaned)
    prohibitions = _extract_prohibitions(cleaned)
    deliverables = _extract_deliverables(cleaned, scenario)
    rubrics = _extract_rubrics(cleaned)

    template_file = ""
    for sf in srcs:
        low = sf.lower()
        if any(tok in low for tok in ("模板", "template")) and low.endswith((".docx", ".tex", ".doc")):
            template_file = sf
            break

    brief = AssignmentBrief(
        source_files=srcs,
        raw_excerpt=cleaned[:1500],
        task_summary=_summarize_task(cleaned, course_name, scenario) if cleaned else "",
        deadline=deadline,
        deliverables=deliverables if cleaned else [],
        format_constraints=FormatConstraints(
            min_words=min_words,
            max_words=max_words,
            min_references=min_refs,
            required_sections=required_sections,
            font_and_layout_notes=layout_notes,
            template_file=template_file,
        ),
        prohibitions=prohibitions,
        confirmed_by_user=False,
    )

    return {
        "course_name": course_name,
        "inferred_discipline": discipline,
        "inferred_scenario": scenario,
        "inferred_citation_style": citation_style,
        "assignment_brief": brief,
        "rubric_items": rubrics,
    }


def _try_windows_native_ocr(image_path: Path) -> str:
    """Zero-dependency Windows 10/11 built-in WinRT OCR fallback via PowerShell."""
    if sys.platform != "win32" or not image_path.is_file():
        return ""
    escaped_path = str(image_path.resolve()).replace("'", "''")
    ps_script = f"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}})[0]
function Await-WinRT($WinRtTask, $ResultType) {{
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(10000) | Out-Null
    return $netTask.Result
}}
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation.UniversalApiContract, ContentType = WindowsRuntime] | Out-Null

$file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{escaped_path}')) ([Windows.Storage.StorageFile])
$stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {{ exit 2 }}
$result = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
Write-Output $result.Text
"""
    encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True,
            timeout=14,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.decode("utf-8", errors="replace").strip()
    except Exception:
        return ""
    return ""


def _render_scanned_pdf_pages_as_png(pdf_path: Path, max_pages: int = 3) -> list[tuple[str, bytes]]:
    """Render first few pages of a low-text/scanned PDF into PNG bytes via PyMuPDF."""
    try:
        import fitz
    except ImportError:
        return []
    images: list[tuple[str, bytes]] = []
    doc = fitz.open(pdf_path)
    try:
        for idx in range(min(max_pages, len(doc))):
            pix = doc[idx].get_pixmap(dpi=170)
            images.append(("image/png", pix.tobytes("png")))
    except Exception:
        return images
    finally:
        doc.close()
    return images


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    s = (raw or "").strip()
    if not s:
        return None
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.DOTALL)
    if fence:
        s = fence.group(1)
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start != -1 and end > start:
            s = s[start : end + 1]
    try:
        parsed = json.loads(s)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


_BRIEF_EXTRACTION_SYSTEM_PROMPT = """你是高校课程作业任务书与评分标准结构化抽取引擎。
请从用户提供的任务书文本或通知截图中精准提取作业要求，严格只输出一个合法 JSON 对象（不要输出任何解释文字），字段格式如下：
{
  "course_name": "课程名称（未提及则填 \"\"）",
  "inferred_discipline": "engineering | science | econ_mgmt | humanities | medical_interdisciplinary | \"\"",
  "inferred_scenario": "term_paper | lab_report | course_design | polish_and_defense | null",
  "inferred_citation_style": "gbt7714 | apa | ieee | null",
  "task_summary": "一句话概括本次课程作业核心任务（≤80字）",
  "deadline": "截止提交时间原文（未提及填 \"\"）",
  "min_words": null,
  "max_words": null,
  "min_references": null,
  "required_sections": ["必选章节1", "必选章节2"],
  "font_and_layout_notes": "字体、字号、行距、图表与引用排版硬要求摘要",
  "prohibitions": ["严禁抄袭/查重率红线等明确禁忌"],
  "deliverables": [
    {"name": "交付物名称", "kind": "paper|code|slides|dataset|appendix|other", "required": true}
  ],
  "rubric_items": [
    {
      "criterion": "采分点维度名称",
      "weight": "分值或百分比（如 25% 或 20分，未标明填 \"\"）",
      "evidence_requirement": "拿到该项高分需要提供的具体图表/数据/推导/文献/代码证据"
    }
  ]
}
严守原则：所有数字约束（字数、文献数、分值、截止日期）必须忠实锚定原文，未提及填 null 或空，严禁凭空捏造分值。"""


async def llm_parse_brief(
    *,
    text: str,
    images: list[tuple[str, bytes]] | None = None,
    settings: Settings | None = None,
    llm_client: Any | None = None,
) -> tuple[dict[str, Any] | None, bool, str]:
    """Optional low-temperature LLM / Vision structured refinement.

    Returns `(parsed_dict_or_none, used_vision, fallback_warning)`.
    """
    client = llm_client
    http_client = None
    model = (settings.llm_model if settings else "deepseek-chat") or "deepseek-chat"

    if client is None:
        if settings is None or settings.llm_provider != "api" or not settings.llm_api_key.strip():
            return None, False, ""
        try:
            import httpx
            from openai import AsyncOpenAI

            url_lower = settings.llm_base_url.lower()
            is_local = "://127.0.0.1" in url_lower or "://localhost" in url_lower
            http_client = httpx.AsyncClient(trust_env=False, timeout=35.0) if is_local else httpx.AsyncClient(timeout=35.0)
            client = AsyncOpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url,
                http_client=http_client,
            )
        except Exception as exc:
            return None, False, f"初始化解析模型客户端失败，已降级为本地规则提取：{exc}"

    imgs = list(images or [])
    try:
        if imgs:
            content_parts: list[dict[str, Any]] = []
            prompt_text = "请识别截图中的全部课程作业要求与评分标准文字，并结合以下补充文本提取结构化 JSON。"
            if text.strip():
                prompt_text += f"\n\n【补充文本】\n{text[:10000]}"
            content_parts.append({"type": "text", "text": prompt_text})
            for mime, raw_bytes in imgs[:4]:
                b64 = base64.b64encode(raw_bytes).decode("ascii")
                content_parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
            try:
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": _BRIEF_EXTRACTION_SYSTEM_PROMPT},
                        {"role": "user", "content": content_parts},
                    ],
                    temperature=0.1,
                )
                raw_out = (resp.choices[0].message.content or "") if resp.choices else ""
                parsed = _extract_json_object(raw_out)
                if parsed is not None:
                    return parsed, True, ""
            except Exception as vis_exc:
                # Vision unsupported by pure-text model (e.g., deepseek-chat 400): fall through to text-only if text exists
                if not text.strip():
                    return (
                        None,
                        False,
                        f"当前模型 `{model}` 不支持直接识图（{str(vis_exc)[:90]}），请粘贴文字或切换多模态视觉模型。",
                    )

        if not text.strip():
            return None, False, ""

        resp = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _BRIEF_EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": f"【课程作业要求原文】\n{text[:12000]}"},
            ],
            temperature=0.1,
        )
        raw_out = (resp.choices[0].message.content or "") if resp.choices else ""
        parsed = _extract_json_object(raw_out)
        if parsed is None:
            return None, False, "模型返回的结构化 JSON 格式异常，已自动采用确定性规则提取结果。"
        return parsed, False, ""
    except Exception as exc:
        return None, False, f"模型精提超时或异常，已自动采用确定性规则提取结果（{str(exc)[:80]}）。"
    finally:
        if http_client is not None:
            await http_client.aclose()


def _merge_heuristic_and_llm(
    heur: dict[str, Any],
    llm_data: dict[str, Any] | None,
    *,
    source_files: list[str],
    raw_excerpt: str,
) -> dict[str, Any]:
    if not llm_data:
        return heur

    h_brief: AssignmentBrief = heur["assignment_brief"]
    h_fc = h_brief.format_constraints

    def _safe_int(v: Any, fallback: int | None) -> int | None:
        if isinstance(v, int) and v >= 0:
            return v
        if isinstance(v, str) and v.strip().isdigit():
            return int(v.strip())
        return fallback

    valid_disc = {"engineering", "science", "econ_mgmt", "humanities", "medical_interdisciplinary"}
    llm_disc = str(llm_data.get("inferred_discipline") or "").strip()
    discipline: DisciplineType = (
        llm_disc if llm_disc in valid_disc else heur["inferred_discipline"]  # type: ignore[assignment]
    )

    valid_scen = {"term_paper", "lab_report", "course_design", "polish_and_defense"}
    llm_scen = str(llm_data.get("inferred_scenario") or "").strip()
    scenario: ScenarioType | None = (
        llm_scen if llm_scen in valid_scen else heur["inferred_scenario"]  # type: ignore[assignment]
    )

    valid_cite = {"gbt7714", "apa", "ieee"}
    llm_cite = str(llm_data.get("inferred_citation_style") or "").strip().lower()
    citation_style: CitationStyle | None = (
        llm_cite if llm_cite in valid_cite else heur["inferred_citation_style"]  # type: ignore[assignment]
    )

    course_name = str(llm_data.get("course_name") or "").strip() or heur["course_name"]
    min_words = _safe_int(llm_data.get("min_words"), h_fc.min_words)
    max_words = _safe_int(llm_data.get("max_words"), h_fc.max_words)
    if min_words and max_words and min_words > max_words:
        min_words, max_words = max_words, min_words
    min_refs = _safe_int(llm_data.get("min_references"), h_fc.min_references)

    req_secs = [
        str(x).strip()
        for x in (llm_data.get("required_sections") or [])
        if isinstance(x, str) and str(x).strip()
    ] or h_fc.required_sections

    prohibs = [
        str(x).strip()
        for x in (llm_data.get("prohibitions") or [])
        if isinstance(x, str) and str(x).strip()
    ] or h_brief.prohibitions

    valid_kinds = {"paper", "code", "slides", "dataset", "appendix", "other"}
    deliverables: list[DeliverableItem] = []
    for d in llm_data.get("deliverables") or []:
        if isinstance(d, dict) and str(d.get("name") or "").strip():
            kind = str(d.get("kind") or "other").strip()
            deliverables.append(
                DeliverableItem(
                    name=str(d["name"]).strip(),
                    kind=kind if kind in valid_kinds else "other",  # type: ignore[arg-type]
                    required=bool(d.get("required", True)),
                )
            )
    if not deliverables:
        deliverables = h_brief.deliverables

    rubrics: list[RubricItem] = []
    for idx, r in enumerate(llm_data.get("rubric_items") or [], start=1):
        if isinstance(r, dict) and str(r.get("criterion") or "").strip():
            rubrics.append(
                RubricItem(
                    rubric_id=f"R{idx}",
                    criterion=str(r["criterion"]).strip(),
                    weight=str(r.get("weight") or "").strip(),
                    evidence_requirement=str(r.get("evidence_requirement") or "").strip(),
                )
            )
    if not rubrics:
        rubrics = heur["rubric_items"]

    merged_brief = AssignmentBrief(
        source_files=source_files,
        raw_excerpt=raw_excerpt[:1500] or str(llm_data.get("task_summary") or "")[:1500],
        task_summary=str(llm_data.get("task_summary") or "").strip() or h_brief.task_summary,
        deadline=str(llm_data.get("deadline") or "").strip() or h_brief.deadline,
        deliverables=deliverables,
        format_constraints=FormatConstraints(
            min_words=min_words,
            max_words=max_words,
            min_references=min_refs,
            required_sections=req_secs,
            font_and_layout_notes=str(llm_data.get("font_and_layout_notes") or "").strip()
            or h_fc.font_and_layout_notes,
            template_file=h_fc.template_file,
        ),
        prohibitions=prohibs,
        confirmed_by_user=False,
    )

    return {
        "course_name": course_name,
        "inferred_discipline": discipline,
        "inferred_scenario": scenario,
        "inferred_citation_style": citation_style,
        "assignment_brief": merged_brief,
        "rubric_items": rubrics,
    }


def apply_parsed_brief_to_state(
    state: SessionState,
    parsed: dict[str, Any],
    *,
    overwrite_meta: bool = False,
) -> None:
    """Apply parsed brief & rubrics onto SessionState without clobbering user-confirmed metadata."""
    raw_brief = parsed["assignment_brief"]
    brief = raw_brief if isinstance(raw_brief, AssignmentBrief) else AssignmentBrief.model_validate(raw_brief)
    raw_rubrics = parsed.get("rubric_items") or []
    rubrics = [r if isinstance(r, RubricItem) else RubricItem.model_validate(r) for r in raw_rubrics]

    state.assignment_brief = brief
    if rubrics:
        # Preserve covered / mapped_sections / evidence_pointer if matching criterion already exists
        old_by_crit = {r.criterion.strip(): r for r in state.rubric_items}
        merged_rubrics: list[RubricItem] = []
        for idx, item in enumerate(rubrics, start=1):
            prev = old_by_crit.get(item.criterion.strip())
            if prev is not None:
                merged_rubrics.append(
                    RubricItem(
                        rubric_id=prev.rubric_id or f"R{idx}",
                        criterion=item.criterion,
                        weight=item.weight or prev.weight,
                        evidence_requirement=item.evidence_requirement or prev.evidence_requirement,
                        mapped_sections=list(prev.mapped_sections),
                        coverage_status=prev.coverage_status,
                        covered=prev.covered,
                        evidence_pointer=prev.evidence_pointer,
                    )
                )
            else:
                item.rubric_id = f"R{idx}"
                merged_rubrics.append(item)
        state.rubric_items = merged_rubrics

    course_name = str(parsed.get("course_name") or "").strip()
    if course_name and (overwrite_meta or not state.project_meta.course_name.strip()):
        state.project_meta.course_name = course_name

    disc = parsed.get("inferred_discipline") or ""
    if disc and (overwrite_meta or not state.project_meta.discipline_confirmed):
        if not state.project_meta.discipline or overwrite_meta:
            state.project_meta.discipline = disc

    scen = parsed.get("inferred_scenario")
    if scen and (overwrite_meta or state.scenario is None):
        state.mark_skill_loaded(scen)

    cite = parsed.get("inferred_citation_style")
    if cite:
        state.project_meta.citation_style = cite

    fc = brief.format_constraints
    target_wc = fc.min_words or fc.max_words
    if target_wc and target_wc >= 100 and (overwrite_meta or state.project_meta.target_word_count is None):
        state.project_meta.target_word_count = target_wc

    state.sync_rubric_outline_links()


async def parse_assignment_brief(
    *,
    file_paths: list[str] | None = None,
    raw_text: str = "",
    allowed_roots: list[Path],
    settings: Settings | None = None,
    llm_client: Any | None = None,
) -> dict[str, Any]:
    """End-to-end dual-engine brief parser supporting documents, screenshots, scanned PDFs, and pasted text."""
    text_chunks: list[str] = []
    source_files: list[str] = []
    image_payloads: list[tuple[str, bytes]] = []
    image_paths_for_ocr: list[Path] = []
    warnings: list[str] = []

    if raw_text and raw_text.strip():
        text_chunks.append(raw_text.strip())

    for fp in file_paths or []:
        if not str(fp).strip():
            continue
        try:
            resolved = _resolve_safe_path(str(fp).strip(), allowed_roots)
        except (FileNotFoundError, PermissionError) as exc:
            warnings.append(str(exc))
            continue

        source_files.append(resolved.name)
        ext = resolved.suffix.lower()
        if ext in IMAGE_EXTENSIONS:
            mime = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
                ".bmp": "image/bmp",
            }.get(ext, "image/png")
            image_payloads.append((mime, resolved.read_bytes()))
            image_paths_for_ocr.append(resolved)
            continue

        parsed_doc = parse_file(file_path=str(resolved), allowed_roots=allowed_roots, mode="full")
        if not parsed_doc.get("ok"):
            warnings.append(f"解析 `{resolved.name}` 失败：{parsed_doc.get('error')}")
            continue

        if parsed_doc.get("low_text_density") and ext == ".pdf":
            warnings.append(str(parsed_doc.get("warning") or f"`{resolved.name}` 疑似扫描版 PDF。"))
            rendered_pages = _render_scanned_pdf_pages_as_png(resolved, max_pages=3)
            for mime, png_bytes in rendered_pages:
                image_payloads.append((mime, png_bytes))
        doc_text = str(parsed_doc.get("content") or "").strip()
        if doc_text and not parsed_doc.get("low_text_density"):
            text_chunks.append(f"【文件：{resolved.name}】\n{doc_text}")

    combined_text = "\n\n".join(text_chunks).strip()

    # Try LLM / Vision refinement first when images or text are present and API client is available
    llm_data, used_vision, llm_warn = await llm_parse_brief(
        text=combined_text,
        images=image_payloads,
        settings=settings,
        llm_client=llm_client,
    )

    # If images were uploaded and Vision API wasn't used (e.g., pure-text DeepSeek API or offline/CLI mode),
    # try zero-dependency Windows native WinRT OCR so screenshot parsing still works out of the box!
    used_winrt_ocr = False
    if image_payloads and not used_vision:
        ocr_texts: list[str] = []
        for img_path in image_paths_for_ocr:
            ocr_out = _try_windows_native_ocr(img_path)
            if ocr_out:
                ocr_texts.append(f"【截图识别：{img_path.name}】\n{ocr_out}")
        # Also try OCR on rendered scanned-PDF pages if no direct image path
        if not ocr_texts and not image_paths_for_ocr and sys.platform == "win32":
            for idx, (_, png_bytes) in enumerate(image_payloads[:3], start=1):
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    tf.write(png_bytes)
                    tmp_png = Path(tf.name)
                try:
                    ocr_out = _try_windows_native_ocr(tmp_png)
                    if ocr_out:
                        ocr_texts.append(f"【扫描页 {idx} 识别】\n{ocr_out}")
                finally:
                    tmp_png.unlink(missing_ok=True)

        if ocr_texts:
            used_winrt_ocr = True
            combined_text = ("\n\n".join([combined_text, *ocr_texts])).strip()
            # Re-run text-only LLM refinement now that we have OCR text!
            llm_data, _, llm_warn = await llm_parse_brief(
                text=combined_text,
                images=None,
                settings=settings,
                llm_client=llm_client,
            )
        else:
            if llm_warn:
                warnings.append(llm_warn)
            elif not combined_text:
                warnings.append(
                    "检测到图片或扫描版文档，但当前环境未启用多模态视觉模型且系统原生 OCR 未提取到文字；"
                    "建议直接粘贴作业要求文字，或切换支持视觉的模型 / 本地官方 CLI。"
                )
    elif llm_warn:
        warnings.append(llm_warn)

    if not combined_text and not llm_data:
        return {
            "ok": False,
            "error": warnings[0] if warnings else "未提供可解析的作业要求文本或文件。",
            "warnings": warnings,
        }

    heur = heuristic_parse_brief(combined_text, source_files=source_files)
    merged = _merge_heuristic_and_llm(
        heur,
        llm_data,
        source_files=source_files,
        raw_excerpt=combined_text,
    )

    engine = "vision_llm" if used_vision else ("winrt_ocr+llm" if (used_winrt_ocr and llm_data) else ("winrt_ocr+rules" if used_winrt_ocr else ("llm+rules" if llm_data else "rules")))
    brief_model: AssignmentBrief = merged["assignment_brief"]
    rubrics_list: list[RubricItem] = merged["rubric_items"]

    return {
        "ok": True,
        "engine": engine,
        "course_name": merged["course_name"],
        "inferred_discipline": merged["inferred_discipline"],
        "inferred_scenario": merged["inferred_scenario"],
        "inferred_citation_style": merged["inferred_citation_style"],
        "assignment_brief": brief_model.model_dump(),
        "rubric_items": [r.model_dump() for r in rubrics_list],
        "warnings": warnings,
    }
