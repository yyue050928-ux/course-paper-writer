"""Document exporter supporting .docx, .tex, and .pdf with overwrite protection."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _resolve_output_path(output_path: str, exports_dir: Path) -> Path:
    raw = Path(output_path)
    target = raw.resolve() if raw.is_absolute() else (exports_dir / raw).resolve()
    try:
        target.relative_to(exports_dir.resolve())
    except ValueError:
        # Force relative filename under exports_dir for safety
        target = (exports_dir / raw.name).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _load_markdown_content(source_markdown: str, allowed_roots: list[Path]) -> str:
    stripped = source_markdown.strip()
    if "\n" not in stripped and stripped.lower().endswith(".md"):
        for root in allowed_roots:
            cand = (root / stripped).resolve()
            if cand.is_file():
                return cand.read_text(encoding="utf-8")
    return source_markdown


def _export_docx_native(markdown_text: str, out_path: Path, template_path: Path | None) -> None:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document(str(template_path)) if template_path and template_path.is_file() else Document()

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(11)
    rpr = normal._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), "宋体")

    lines = markdown_text.splitlines()
    i = 0
    in_code = False
    code_buf: list[str] = []

    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            if in_code:
                p = doc.add_paragraph("\n".join(code_buf))
                for run in p.runs:
                    run.font.name = "Consolas"
                    run.font.size = Pt(9.5)
                code_buf.clear()
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # Markdown table block
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|\s*[-:]+", lines[i + 1].strip()):
            tbl_rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.match(r"^[-:\s]+$", c) for c in cells):
                    tbl_rows.append(cells)
                i += 1
            if tbl_rows:
                cols = max(len(r) for r in tbl_rows)
                table = doc.add_table(rows=len(tbl_rows), cols=cols)
                table.style = "Table Grid"
                for r_idx, row in enumerate(tbl_rows):
                    for c_idx in range(cols):
                        val = row[c_idx] if c_idx < len(row) else ""
                        cell = table.cell(r_idx, c_idx)
                        cell.text = val
                        if r_idx == 0:
                            for p in cell.paragraphs:
                                for run in p.runs:
                                    run.bold = True
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading_match:
            level = min(len(heading_match.group(1)), 4)
            doc.add_heading(heading_match.group(2).strip(), level=level)
            i += 1
            continue

        bullet_match = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet_match:
            doc.add_paragraph(re.sub(r"\*\*(.*?)\*\*", r"\1", bullet_match.group(1)), style="List Bullet")
            i += 1
            continue

        num_match = re.match(r"^\d+\.\s+(.*)$", stripped)
        if num_match:
            doc.add_paragraph(re.sub(r"\*\*(.*?)\*\*", r"\1", num_match.group(1)), style="List Number")
            i += 1
            continue

        # Regular paragraph with simple **bold** inline spans
        p = doc.add_paragraph()
        tokens = re.split(r"(\*\*.*?\*\*)", stripped)
        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                run = p.add_run(tok[2:-2])
                run.bold = True
            else:
                p.add_run(tok)
        i += 1

    doc.save(str(out_path))


def _markdown_to_ctex(markdown_text: str) -> str:
    body_lines: list[str] = []
    in_code = False
    for raw in markdown_text.splitlines():
        s = raw.strip()
        if s.startswith("```"):
            body_lines.append("\\end{verbatim}" if in_code else "\\begin{verbatim}")
            in_code = not in_code
            continue
        if in_code:
            body_lines.append(raw)
            continue
        if not s:
            body_lines.append("")
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", s)
        if m:
            cmd = {1: "section", 2: "subsection", 3: "subsubsection"}[len(m.group(1))]
            body_lines.append(f"\\{cmd}{{{m.group(2).strip()}}}")
        else:
            escaped = s.replace("%", "\\%").replace("&", "\\&").replace("#", "\\#")
            escaped = re.sub(r"\*\*(.*?)\*\*", r"\\textbf{\1}", escaped)
            body_lines.append(escaped)

    return (
        "\\documentclass[12pt,a4paper]{ctexart}\n"
        "\\usepackage{amsmath,amssymb,booktabs,graphicx,hyperref}\n"
        "\\usepackage[margin=2.5cm]{geometry}\n"
        "\\begin{document}\n\n"
        + "\n".join(body_lines)
        + "\n\n\\end{document}\n"
    )


_PREFLIGHT_CLICHES: tuple[str, ...] = (
    "随着科技的飞速发展",
    "赋能",
    "打造闭环",
    "具有重要意义",
    "一句话总结",
    "完美解决了所有问题",
)


def run_export_preflight(markdown_text: str, target_format: str) -> list[str]:
    """Run deterministic pre-delivery checks (placeholders, LaTeX refs, caption style, privacy, AI clichés)."""
    warnings: list[str] = []

    placeholders = re.findall(r"\[待(?:补充|填入|实测)[^\]]*\]", markdown_text)
    if placeholders:
        warnings.append(f"正文仍含 {len(placeholders)} 处未关闭占位符（如 `{placeholders[0]}`），交稿前请补齐。")

    if re.search(r"(?:^|\n)\s*(?:图|表)\s*\d+(?:[-.]\d+)?\s*[:：]", markdown_text):
        warnings.append("检测到中文图表标题后带冒号（如 `图 1:`），规范学术/数模排版建议改为空格（`图 1 标题`）。")

    hit_cliches = [c for c in _PREFLIGHT_CLICHES if c in markdown_text]
    if hit_cliches:
        warnings.append(f"检测到高频 AI 套话：{', '.join(hit_cliches[:4])}，建议替换为基于数据/机理的具体表达。")

    if re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", markdown_text):
        warnings.append("检测到疑似真实 11 位手机号，提交盲审/公开作业前建议改为 `[手机号]` 占位符。")

    if target_format == "tex":
        labels = set(re.findall(r"\\label\{([^}]+)\}", markdown_text))
        refs = set(re.findall(r"\\(?:eq)?ref\{([^}]+)\}", markdown_text))
        missing_labels = sorted(refs - labels)
        if missing_labels:
            warnings.append(f"LaTeX 交叉引用存在未定义标签：{', '.join(missing_labels[:5])}。")
        if "\\begin{thebibliography}" in markdown_text and "\\bibliography{" in markdown_text:
            warnings.append("同时检测到 inline `thebibliography` 与 `\\bibliography{}`，请保留单一参考文献模式。")

    return warnings


def export_document(
    *,
    source_markdown: str,
    target_format: str,
    output_path: str,
    exports_dir: Path,
    allowed_roots: list[Path],
    template_path: str | None = None,
    citation_style: str = "gbt7714",
    overwrite_confirmed: bool = False,
) -> dict[str, Any]:
    out_path = _resolve_output_path(output_path, exports_dir)
    expected_ext = f".{target_format.lower()}"
    if out_path.suffix.lower() != expected_ext:
        out_path = out_path.with_suffix(expected_ext)

    # Hard safety guardrail: require explicit user confirmation before overwriting existing files
    if out_path.exists() and not overwrite_confirmed:
        return {
            "ok": False,
            "needs_confirmation": True,
            "output_path": str(out_path),
            "error": (
                f"目标文件 `{out_path.name}` 已存在。根据安全规范，覆盖前必须先向用户确认；"
                "获用户同意后请重新调用并传入 overwrite_confirmed=true。"
            ),
        }

    md_text = _load_markdown_content(source_markdown, allowed_roots)
    preflight_warnings = run_export_preflight(md_text, target_format)
    tpl = Path(template_path).resolve() if template_path else None
    pandoc_bin = shutil.which("pandoc")

    if target_format == "tex":
        if pandoc_bin:
            proc = subprocess.run(
                [pandoc_bin, "-f", "markdown", "-t", "latex", "-s", "-o", str(out_path)],
                input=md_text,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            if proc.returncode == 0:
                return {
                    "ok": True,
                    "engine": "pandoc",
                    "output_path": str(out_path),
                    "citation_style": citation_style,
                    "preflight_warnings": preflight_warnings,
                }
        out_path.write_text(_markdown_to_ctex(md_text), encoding="utf-8")
        return {
            "ok": True,
            "engine": "native_ctex",
            "output_path": str(out_path),
            "citation_style": citation_style,
            "preflight_warnings": preflight_warnings,
        }

    if target_format == "docx":
        if pandoc_bin:
            cmd = [pandoc_bin, "-f", "markdown", "-t", "docx", "-o", str(out_path)]
            if tpl and tpl.is_file():
                cmd.extend(["--reference-doc", str(tpl)])
            proc = subprocess.run(cmd, input=md_text, text=True, encoding="utf-8", capture_output=True, check=False)
            if proc.returncode == 0:
                return {
                    "ok": True,
                    "engine": "pandoc",
                    "output_path": str(out_path),
                    "citation_style": citation_style,
                    "preflight_warnings": preflight_warnings,
                }
        try:
            _export_docx_native(md_text, out_path, tpl)
            return {
                "ok": True,
                "engine": "python-docx",
                "output_path": str(out_path),
                "citation_style": citation_style,
                "preflight_warnings": preflight_warnings,
            }
        except ImportError:
            return {"ok": False, "error": "缺少 python-docx 且未检测到 pandoc，请安装 `pip install python-docx` 后重试。"}

    if target_format == "pdf":
        xelatex_bin = shutil.which("xelatex")
        if pandoc_bin and xelatex_bin:
            cmd = [
                pandoc_bin,
                "-f",
                "markdown",
                "-o",
                str(out_path),
                "--pdf-engine=xelatex",
                "-V",
                "CJKmainfont=SimSun",
            ]
            proc = subprocess.run(cmd, input=md_text, text=True, encoding="utf-8", capture_output=True, check=False)
            if proc.returncode == 0:
                return {
                    "ok": True,
                    "engine": "pandoc+xelatex",
                    "output_path": str(out_path),
                    "preflight_warnings": preflight_warnings,
                }
            return {"ok": False, "error": f"PDF 编译失败：{proc.stderr[:500]}"}
        return {
            "ok": False,
            "error": "当前环境未同时安装 pandoc 与 xelatex，暂不支持直接导出 PDF；建议先导出 `.docx` 或 `.tex` 后转存 PDF。",
        }

    return {"ok": False, "error": f"不支持的导出格式：{target_format}"}
