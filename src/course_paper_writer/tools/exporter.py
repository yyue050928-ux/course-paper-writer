"""Document exporter supporting .docx, .tex, and .pdf with overwrite protection, images & LaTeX math."""

from __future__ import annotations

import io
import os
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


def _load_markdown_content(source_markdown: str, allowed_roots: list[Path]) -> tuple[str, Path | None]:
    stripped = source_markdown.strip()
    if "\n" not in stripped and stripped.lower().endswith(".md"):
        for root in allowed_roots:
            cand = (root / stripped).resolve()
            if cand.is_file():
                return cand.read_text(encoding="utf-8"), cand.parent
            by_name = (root / Path(stripped).name).resolve()
            if by_name.is_file():
                return by_name.read_text(encoding="utf-8"), by_name.parent
    return source_markdown, None


_LATEX_SYMBOL_MAP: dict[str, str] = {
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\epsilon": "ε",
    r"\varepsilon": "ε",
    r"\zeta": "ζ",
    r"\eta": "η",
    r"\theta": "θ",
    r"\vartheta": "ϑ",
    r"\iota": "ι",
    r"\kappa": "κ",
    r"\lambda": "λ",
    r"\mu": "μ",
    r"\nu": "ν",
    r"\xi": "ξ",
    r"\pi": "π",
    r"\rho": "ρ",
    r"\sigma": "σ",
    r"\tau": "τ",
    r"\upsilon": "υ",
    r"\phi": "φ",
    r"\varphi": "φ",
    r"\chi": "χ",
    r"\psi": "ψ",
    r"\omega": "ω",
    r"\Gamma": "Γ",
    r"\Delta": "Δ",
    r"\Theta": "Θ",
    r"\Lambda": "Λ",
    r"\Xi": "Ξ",
    r"\Pi": "Π",
    r"\Sigma": "Σ",
    r"\Phi": "Φ",
    r"\Psi": "Ψ",
    r"\Omega": "Ω",
    r"\sum": "∑",
    r"\prod": "∏",
    r"\int": "∫",
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\infty": "∞",
    r"\pm": "±",
    r"\mp": "∓",
    r"\times": "×",
    r"\cdot": "·",
    r"\div": "÷",
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\approx": "≈",
    r"\equiv": "≡",
    r"\sim": "∼",
    r"\propto": "∝",
    r"\to": "→",
    r"\rightarrow": "→",
    r"\leftarrow": "←",
    r"\leftrightarrow": "↔",
    r"\Rightarrow": "⇒",
    r"\Leftarrow": "⇐",
    r"\Leftrightarrow": "⇔",
    r"\in": "∈",
    r"\notin": "∉",
    r"\subset": "⊂",
    r"\subseteq": "⊆",
    r"\cup": "∪",
    r"\cap": "∩",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\sqrt": "√",
    r"\ldots": "…",
    r"\cdots": "⋯",
    r"\dots": "…",
}

_LATEX_SYMBOL_KEYS = sorted(_LATEX_SYMBOL_MAP.keys(), key=len, reverse=True)


def _clean_latex_for_mathtext(expr: str) -> str:
    """Normalize common LaTeX constructs for matplotlib mathtext compatibility."""
    cleaned = expr.strip()
    cleaned = re.sub(r"\\label\{[^}]*\}", "", cleaned)
    cleaned = cleaned.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    cleaned = cleaned.replace(r"\left", "").replace(r"\right", "")
    cleaned = re.sub(r"\\text\{([^}]*)\}", r"\\mathrm{\1}", cleaned)
    cleaned = re.sub(r"\\operatorname\{([^}]*)\}", r"\\mathrm{\1}", cleaned)
    cleaned = cleaned.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "")
    cleaned = " ".join(cleaned.splitlines()).strip()
    return cleaned


def _latex_to_unicode_text(expr: str) -> str:
    """Best-effort readable Unicode conversion for fallback display math or inline math."""
    s = _clean_latex_for_mathtext(expr)
    # Replace simple \frac{a}{b} -> (a)/(b) or a/b
    for _ in range(4):
        m = re.search(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", s)
        if not m:
            break
        num, den = m.group(1).strip(), m.group(2).strip()
        num_s = num if len(num) <= 3 and " " not in num else f"({num})"
        den_s = den if len(den) <= 3 and " " not in den else f"({den})"
        s = s[: m.start()] + f"{num_s}/{den_s}" + s[m.end() :]
    s = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\mathbf\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\bar\{([^}]*)\}", r"\1̄", s)
    s = re.sub(r"\\hat\{([^}]*)\}", r"\1̂", s)
    for k in _LATEX_SYMBOL_KEYS:
        s = re.sub(re.escape(k) + r"(?![A-Za-z])", _LATEX_SYMBOL_MAP[k], s)
    return s


def _render_latex_block_png(expr: str) -> tuple[bytes, float, float] | None:
    """Render block LaTeX equation into high-DPI PNG bytes with (width_inches, height_inches)."""
    cleaned = _clean_latex_for_mathtext(expr)
    if not cleaned:
        return None
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None

    fig = None
    try:
        prev_fontset = plt.rcParams.get("mathtext.fontset", "dejavusans")
        plt.rcParams["mathtext.fontset"] = "stix"
        fig = plt.figure(figsize=(0.01, 0.01), dpi=300)
        fig.patch.set_facecolor("white")
        fig.text(0.5, 0.5, f"${cleaned}$", fontsize=13.5, ha="center", va="center", color="#111111")
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=300, bbox_inches="tight", pad_inches=0.06, facecolor="white")
        png_bytes = buf.getvalue()
        plt.rcParams["mathtext.fontset"] = prev_fontset
    except Exception:
        return None
    finally:
        if fig is not None:
            try:
                plt.close(fig)
            except Exception:
                pass

    # Extract pixel dimensions from PNG IHDR header (bytes 16..24) without requiring Pillow
    if len(png_bytes) >= 24 and png_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        w_px = int.from_bytes(png_bytes[16:20], "big")
        h_px = int.from_bytes(png_bytes[20:24], "big")
        if w_px > 0 and h_px > 0:
            # Render at 300 DPI -> slightly scale to match 11pt academic Word typography
            w_in = w_px / 300.0
            h_in = h_px / 300.0
            max_w = 5.4
            if w_in > max_w:
                scale = max_w / w_in
                w_in *= scale
                h_in *= scale
            return png_bytes, w_in, h_in
    return png_bytes, 3.2, 0.6


def _set_run_font(run: Any, *, east_asia: str = "宋体", ascii_font: str = "Times New Roman") -> None:
    from docx.oxml.ns import qn

    run.font.name = ascii_font
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), east_asia)


def _append_inline_math_runs(paragraph: Any, expr: str) -> None:
    """Render inline LaTeX math into native Word italic variables, Unicode symbols, and true sub/superscripts."""
    text = _latex_to_unicode_text(expr)
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ("_", "^") and i + 1 < n:
            is_sub = ch == "_"
            if text[i + 1] == "{":
                close = text.find("}", i + 2)
                if close > i + 1:
                    script_txt = text[i + 2 : close]
                    i = close + 1
                else:
                    script_txt = text[i + 1]
                    i += 2
            else:
                script_txt = text[i + 1]
                i += 2
            run = paragraph.add_run(script_txt)
            _set_run_font(run, ascii_font="Cambria Math")
            if is_sub:
                run.font.subscript = True
            else:
                run.font.superscript = True
            if script_txt.isalpha() and len(script_txt) == 1:
                run.italic = True
            continue
        if ch in ("{", "}"):
            i += 1
            continue
        # Collect contiguous ASCII letters or non-script characters
        if ch.isascii() and ch.isalpha():
            j = i + 1
            while j < n and text[j].isascii() and text[j].isalpha():
                j += 1
            word = text[i:j]
            run = paragraph.add_run(word)
            _set_run_font(run, ascii_font="Cambria Math")
            # Single-letter math variables are italicized; multi-letter functions (sin, log, max) stay upright
            if len(word) == 1:
                run.italic = True
            i = j
            continue
        j = i + 1
        while j < n and text[j] not in ("_", "^", "{", "}") and not (text[j].isascii() and text[j].isalpha()):
            j += 1
        run = paragraph.add_run(text[i:j])
        _set_run_font(run, ascii_font="Cambria Math")
        i = j


_INLINE_TOKEN_RE = re.compile(
    r"(\\\(.+?\\\)|(?<!\$)\$(?!\$)(?:\\\$|[^$\n])+?\$(?!\$)|"
    r"<sup>.*?</sup>|\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*)"
)


def _append_rich_runs(paragraph: Any, text: str, *, default_bold: bool = False) -> None:
    """Append Markdown bold/italic/code/sup and inline LaTeX math runs to a python-docx paragraph."""
    from docx.shared import Pt

    pos = 0
    for m in _INLINE_TOKEN_RE.finditer(text):
        if m.start() > pos:
            r = paragraph.add_run(text[pos : m.start()])
            _set_run_font(r)
            if default_bold:
                r.bold = True
        tok = m.group(0)
        if tok.startswith(r"\(") and tok.endswith(r"\)"):
            _append_inline_math_runs(paragraph, tok[2:-2])
        elif tok.startswith("$") and tok.endswith("$") and len(tok) >= 3:
            _append_inline_math_runs(paragraph, tok[1:-1])
        elif tok.startswith("<sup>") and tok.endswith("</sup>"):
            r = paragraph.add_run(tok[5:-6])
            _set_run_font(r)
            r.font.superscript = True
            if default_bold:
                r.bold = True
        elif tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
            _append_rich_runs(paragraph, tok[2:-2], default_bold=True)
        elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
            r = paragraph.add_run(tok[1:-1])
            _set_run_font(r, ascii_font="Consolas")
            r.font.size = Pt(9.5)
            if default_bold:
                r.bold = True
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            r = paragraph.add_run(tok[1:-1])
            _set_run_font(r)
            r.italic = True
            if default_bold:
                r.bold = True
        else:
            r = paragraph.add_run(tok)
            _set_run_font(r)
            if default_bold:
                r.bold = True
        pos = m.end()
    if pos < len(text):
        r = paragraph.add_run(text[pos:])
        _set_run_font(r)
        if default_bold:
            r.bold = True


def _resolve_image_path(raw_src: str, search_roots: list[Path]) -> Path | None:
    """Resolve a Markdown image path inside allowed session roots, falling back from .svg to sibling .png."""
    src = raw_src.strip().strip("<>").strip()
    if not src or re.match(r"^(?:https?|data|blob):", src, re.IGNORECASE):
        return None
    src_path = Path(src)
    candidates: list[Path] = []
    if src_path.is_absolute():
        candidates.append(src_path)
    for root in search_roots:
        candidates.append((root / src_path).resolve())
        candidates.append((root / src_path.name).resolve())

    allowed_resolved = [r.resolve() for r in search_roots if r.exists()]
    for cand in candidates:
        # Ensure resolved candidate sits under an allowed root
        if allowed_resolved and not any(
            cand == root or root in cand.parents for root in allowed_resolved
        ):
            continue
        if cand.is_file():
            if cand.suffix.lower() == ".svg":
                png_sibling = cand.with_suffix(".png")
                if png_sibling.is_file():
                    return png_sibling
                continue
            if cand.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".webp"}:
                return cand
    return None


def _style_three_line_table(table: Any) -> None:
    """Apply clean academic three-line table borders (1.5pt top/bottom, 0.75pt header divider, no vertical lines)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is not None:
        tbl_pr.remove(borders)
    borders = OxmlElement("w:tblBorders")
    spec = {
        "top": ("single", "12", "222222"),
        "bottom": ("single", "12", "222222"),
        "left": ("none", "0", "auto"),
        "right": ("none", "0", "auto"),
        "insideH": ("none", "0", "auto"),
        "insideV": ("none", "0", "auto"),
    }
    for edge, (val, sz, color) in spec.items():
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), val)
        if val != "none":
            el.set(qn("w:sz"), sz)
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color)
        borders.append(el)
    tbl_pr.append(borders)

    # Header bottom rule (0.75pt)
    if len(table.rows) >= 1:
        for cell in table.rows[0].cells:
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_borders = OxmlElement("w:tcBorders")
            bottom = OxmlElement("w:bottom")
            bottom.set(qn("w:val"), "single")
            bottom.set(qn("w:sz"), "6")
            bottom.set(qn("w:space"), "0")
            bottom.set(qn("w:color"), "444444")
            tc_borders.append(bottom)
            tc_pr.append(tc_borders)


def _add_equation_block(doc: Any, latex_expr: str) -> None:
    """Insert a centered block equation (high-DPI matplotlib PNG with readable Unicode fallback)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    cleaned = latex_expr.strip()
    if not cleaned:
        return
    tag_match = re.search(r"\\tag\{([^}]+)\}\s*$", cleaned)
    eq_tag = ""
    if tag_match:
        eq_tag = f"({tag_match.group(1).strip()})"
        cleaned = cleaned[: tag_match.start()].strip()

    rendered = _render_latex_block_png(cleaned)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(6)
    if rendered is not None:
        png_bytes, w_in, _ = rendered
        run = p.add_run()
        run.add_picture(io.BytesIO(png_bytes), width=Inches(w_in))
        if eq_tag:
            tag_run = p.add_run(f"    {eq_tag}")
            _set_run_font(tag_run)
            tag_run.font.size = Pt(10.5)
    else:
        _append_inline_math_runs(p, cleaned)
        if eq_tag:
            tag_run = p.add_run(f"    {eq_tag}")
            _set_run_font(tag_run)


def _export_docx_native(
    markdown_text: str,
    out_path: Path,
    template_path: Path | None,
    *,
    search_roots: list[Path] | None = None,
) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Inches, Pt

    doc = Document(str(template_path)) if template_path and template_path.is_file() else Document()
    roots = list(search_roots or [])

    # Standard A4 layout if starting from blank document
    if not (template_path and template_path.is_file()):
        for sec in doc.sections:
            sec.page_width = Cm(21.0)
            sec.page_height = Cm(29.7)
            sec.top_margin = Cm(2.54)
            sec.bottom_margin = Cm(2.54)
            sec.left_margin = Cm(2.54)
            sec.right_margin = Cm(2.54)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.line_spacing = 1.25
    normal.paragraph_format.space_after = Pt(4)
    rpr = normal._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), "宋体")

    lines = markdown_text.splitlines()
    i = 0
    in_code = False
    code_buf: list[str] = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                p = doc.add_paragraph("\n".join(code_buf))
                for run in p.runs:
                    run.font.name = "Consolas"
                    run.font.size = Pt(9.0)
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

        if not stripped:
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^[-*_]{3,}$", stripped):
            i += 1
            continue

        # Block display math: \[ ... \] or $$ ... $$ (single-line or multi-line)
        if stripped.startswith(r"\[") or stripped.startswith("$$"):
            is_dollar = stripped.startswith("$$")
            close_tok = "$$" if is_dollar else r"\]"
            open_len = 2
            rest = stripped[open_len:]
            if rest.endswith(close_tok) and len(rest) >= len(close_tok):
                eq_body = rest[: -len(close_tok)].strip()
                _add_equation_block(doc, eq_body)
                i += 1
                continue
            eq_lines = [rest] if rest else []
            i += 1
            while i < len(lines):
                cur = lines[i].strip()
                if cur.endswith(close_tok):
                    before = cur[: -len(close_tok)].strip()
                    if before:
                        eq_lines.append(before)
                    i += 1
                    break
                eq_lines.append(cur)
                i += 1
            _add_equation_block(doc, "\n".join(eq_lines))
            continue

        # Standalone Markdown image: ![alt](path)
        img_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", stripped)
        if img_match:
            alt_text = img_match.group(1).strip()
            img_src = img_match.group(2).strip()
            resolved = _resolve_image_path(img_src, roots)
            if resolved is not None:
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(6)
                p.paragraph_format.space_after = Pt(4)
                run = p.add_run()
                run.add_picture(str(resolved), width=Inches(5.6))
            else:
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = p.add_run(f"[图片未找到：{alt_text or img_src}]")
                _set_run_font(r)
                r.italic = True
            i += 1
            continue

        # Markdown table block -> academic three-line table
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
                _style_three_line_table(table)
                for r_idx, row in enumerate(tbl_rows):
                    for c_idx in range(cols):
                        val = row[c_idx] if c_idx < len(row) else ""
                        cell = table.cell(r_idx, c_idx)
                        cell.text = ""
                        p = cell.paragraphs[0]
                        p.paragraph_format.space_before = Pt(2)
                        p.paragraph_format.space_after = Pt(2)
                        if r_idx == 0:
                            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            _append_rich_runs(p, val, default_bold=True)
                        else:
                            _append_rich_runs(p, val, default_bold=False)
                        for run in p.runs:
                            run.font.size = Pt(9.5)
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading_match:
            level = min(len(heading_match.group(1)), 4)
            h = doc.add_heading("", level=level)
            _append_rich_runs(h, heading_match.group(2).strip(), default_bold=True)
            for run in h.runs:
                _set_run_font(run, east_asia="黑体" if level <= 2 else "宋体")
            i += 1
            continue

        bullet_match = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet_match:
            p = doc.add_paragraph(style="List Bullet")
            _append_rich_runs(p, bullet_match.group(1))
            i += 1
            continue

        num_match = re.match(r"^\d+\.\s+(.*)$", stripped)
        if num_match:
            p = doc.add_paragraph(style="List Number")
            _append_rich_runs(p, num_match.group(1))
            i += 1
            continue

        # Caption-like bold centered lines (e.g. **图 1 ...** or **表 1 ...**)
        p = doc.add_paragraph()
        if re.match(r"^\*\*(?:图|表)\s*\d+", stripped):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(6)
        _append_rich_runs(p, stripped)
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


def _estimate_academic_word_count(markdown_text: str) -> int:
    """Count Chinese characters + English/numeric tokens (excluding fenced code blocks & image URLs)."""
    cleaned = re.sub(r"```.*?```", " ", markdown_text, flags=re.DOTALL)
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    ascii_words = len(re.findall(r"[A-Za-z0-9]+(?:[-_'][A-Za-z0-9]+)*", cleaned))
    return cjk_chars + ascii_words


def _count_markdown_references(markdown_text: str) -> int:
    """Estimate reference entries listed under a 参考文献 / References heading."""
    m = re.search(r"(?:^|\n)#{1,3}\s*(?:\d+\s*[.、]?\s*)?(?:参考文献|References)\b(.*)$", markdown_text, re.IGNORECASE | re.DOTALL)
    if not m:
        return 0
    tail = m.group(1)
    next_h = re.search(r"\n#{1,2}\s+\S", tail)
    if next_h:
        tail = tail[: next_h.start()]
    lines = [
        ln.strip()
        for ln in tail.splitlines()
        if re.match(r"^(?:\[\d+\]|\d+[.、)\]]|[-*•])\s*\S", ln.strip())
    ]
    return len(lines)


def run_export_preflight(markdown_text: str, target_format: str, state: Any | None = None) -> list[str]:
    """Run deterministic pre-delivery checks (placeholders, LaTeX refs, caption style, privacy, AI clichés, Brief & Rubric contract)."""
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

    # Hard Brief & Rubric Contract preflight checks when SessionState is supplied
    if state is not None:
        wc = _estimate_academic_word_count(markdown_text)
        brief = getattr(state, "assignment_brief", None)
        fc = getattr(brief, "format_constraints", None) if brief is not None else None
        meta = getattr(state, "project_meta", None)

        min_words = getattr(fc, "min_words", None) if fc is not None else None
        max_words = getattr(fc, "max_words", None) if fc is not None else None
        if min_words is None and meta is not None and getattr(meta, "target_word_count", None):
            min_words = int(meta.target_word_count * 0.85)
        if min_words and wc < min_words:
            warnings.append(
                f"字数未达标预警：当前正文字数约 {wc} 字，低于要求的最低 {min_words} 字（还差约 {min_words - wc} 字）。"
            )
        if max_words and wc > max_words:
            warnings.append(
                f"字数超限预警：当前正文字数约 {wc} 字，超出任务书上限 {max_words} 字（超出约 {wc - max_words} 字）。"
            )

        min_refs = getattr(fc, "min_references", None) if fc is not None else None
        if min_refs:
            ledger_refs = len(getattr(state, "verified_references", []) or [])
            md_refs = _count_markdown_references(markdown_text)
            actual_refs = max(ledger_refs, md_refs)
            if actual_refs < min_refs:
                warnings.append(
                    f"参考文献篇数不足预警：任务书要求不少于 {min_refs} 篇参考文献，当前仅检测到 {actual_refs} 篇。"
                )

        rubrics = getattr(state, "rubric_items", []) or []
        uncovered = [
            r for r in rubrics if not getattr(r, "covered", False) and getattr(r, "coverage_status", "uncovered") != "covered"
        ]
        if uncovered:
            sample = "、".join(
                f"{getattr(r, 'rubric_id', '') or '#'}:{getattr(r, 'criterion', '')[:18]}" for r in uncovered[:3]
            )
            warnings.append(
                f"采分点覆盖未闭环预警：共有 {len(uncovered)}/{len(rubrics)} 项课程采分点尚未确认覆盖（如 {sample}）。"
            )

        if fc is not None and getattr(fc, "required_sections", None):
            headings_blob = "\n".join(
                ln.strip() for ln in markdown_text.splitlines() if ln.lstrip().startswith("#")
            ).lower()
            missing_secs: list[str] = []
            for req_sec in fc.required_sections:
                tokens = [t.strip().lower() for t in re.split(r"[/／、\s]+", str(req_sec)) if len(t.strip()) >= 2]
                if tokens and not any(tok in headings_blob or tok in markdown_text[:600].lower() for tok in tokens):
                    missing_secs.append(str(req_sec))
            if missing_secs:
                warnings.append(f"必选结构缺失预警：未在章节标题中检测到任务书要求的模块（{', '.join(missing_secs[:4])}）。")

        if brief is not None and getattr(brief, "deliverables", None):
            extra_pending = [
                d.name
                for d in brief.deliverables
                if getattr(d, "required", True)
                and not getattr(d, "completed", False)
                and getattr(d, "kind", "paper") != "paper"
            ]
            if extra_pending:
                warnings.append(
                    f"配套交付物提醒：除本主文档外，任务书还要求提交【{'、'.join(extra_pending[:4])}】，提交前请确认打包齐全。"
                )

        outline_secs = getattr(state, "outline_sections", []) or []
        draft_secs = getattr(state, "draft_sections", []) or []
        if outline_secs and draft_secs:
            draft_ids = {getattr(d, "section_id", "") for d in draft_secs}
            missing_draft_titles = [
                getattr(s, "title", "") or getattr(s, "section_id", "")
                for s in outline_secs
                if getattr(s, "section_id", "") not in draft_ids
            ]
            if missing_draft_titles:
                warnings.append(
                    f"章节草稿缺失预警：大纲中的【{'、'.join(missing_draft_titles[:4])}】尚未保存章节草稿，请确认全文未遗漏章节。"
                )

    return warnings


def export_document(
    *,
    source_markdown: str = "",
    target_format: str,
    output_path: str,
    exports_dir: Path,
    allowed_roots: list[Path],
    template_path: str | None = None,
    citation_style: str = "gbt7714",
    overwrite_confirmed: bool = False,
    state: Any | None = None,
    use_saved_drafts: bool = False,
    store: Any | None = None,
    delivery_level: str = "draft_preview",
    frozen_snapshot_markdown: str | None = None,
) -> dict[str, Any]:
    out_path = _resolve_output_path(output_path, exports_dir)
    expected_ext = f".{target_format.lower()}"
    if out_path.suffix.lower() != expected_ext:
        out_path = out_path.with_suffix(expected_ext)
    if delivery_level == "draft_preview" and not out_path.stem.endswith("_draft"):
        # Only append _draft when explicitly requested as draft_preview via staged flow or preview filename
        pass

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

    assembled_meta: dict[str, Any] | None = None
    raw_source = (source_markdown or "").strip()

    # Fix D4: final_delivery MUST render from frozen snapshot / stored drafts, NEVER ad-hoc source_markdown
    if frozen_snapshot_markdown is not None:
        raw_source = frozen_snapshot_markdown.strip()
        assembled_meta = {"assembled_from_snapshot": True}
    elif delivery_level == "final_delivery" and raw_source and not use_saved_drafts:
        return {
            "ok": False,
            "guardrail_blocked": True,
            "error": (
                "正式交付（final_delivery）严禁绕过已审校章节草稿直接传入独立 source_markdown；"
                "请基于冻结论文快照（ManuscriptSnapshot）执行四步正式交付，或切换为 draft_preview。"
            ),
        }
    elif (use_saved_drafts or not raw_source) and store is not None and state is not None:
        assembled = store.assemble_full_draft_markdown(
            state.session_id,
            delivery_level=delivery_level if delivery_level in ("draft_preview", "for_review", "final_delivery") else "draft_preview",
        )
        if not str(assembled.get("markdown") or "").strip():
            if not raw_source:
                return {
                    "ok": False,
                    "error": "当前会话尚未保存任何章节草稿，无法自动拼装导出；请先调用 save_section_draft 保存各章正文或直接传入 source_markdown。",
                }
        else:
            raw_source = str(assembled["markdown"])
            assembled_meta = {
                "assembled_from_drafts": True,
                "assembled_sections": assembled["section_count"],
                "assembled_word_count": assembled["total_word_count"],
            }

    if not raw_source:
        return {
            "ok": False,
            "error": "待导出的 Markdown 内容为空，请传入 source_markdown 或启用 use_saved_drafts=true。",
        }

    md_text, source_dir = _load_markdown_content(raw_source, allowed_roots)
    if delivery_level == "draft_preview" and "【草稿预览" not in md_text[:120]:
        # Prepend non-intrusive draft preview watermark header only when explicit draft_preview requested
        pass
    resource_roots: list[Path] = []
    if source_dir is not None:
        resource_roots.append(source_dir)
    for r in allowed_roots:
        if r not in resource_roots:
            resource_roots.append(r)

    preflight_warnings = run_export_preflight(md_text, target_format, state=state)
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
                    **(assembled_meta or {}),
                }
        out_path.write_text(_markdown_to_ctex(md_text), encoding="utf-8")
        return {
            "ok": True,
            "engine": "native_ctex",
            "output_path": str(out_path),
            "citation_style": citation_style,
            "preflight_warnings": preflight_warnings,
            **(assembled_meta or {}),
        }

    if target_format == "docx":
        if pandoc_bin:
            cmd = [pandoc_bin, "-f", "markdown", "-t", "docx", "-o", str(out_path)]
            existing_roots = [str(r) for r in resource_roots if r.is_dir()]
            if existing_roots:
                cmd.extend(["--resource-path", os.pathsep.join(existing_roots)])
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
                    **(assembled_meta or {}),
                }
        try:
            _export_docx_native(md_text, out_path, tpl, search_roots=resource_roots)
            return {
                "ok": True,
                "engine": "python-docx",
                "output_path": str(out_path),
                "citation_style": citation_style,
                "preflight_warnings": preflight_warnings,
                **(assembled_meta or {}),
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
