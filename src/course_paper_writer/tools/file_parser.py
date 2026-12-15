"""Multi-format coursework file parser (PDF, PPTX, DOCX, CSV, XLSX, text/code)."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

MAX_CHARS = 18_000
IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})


def _truncate(text: str, limit: int = MAX_CHARS) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit] + f"\n\n...[内容已截断，共 {len(text)} 字符；建议改用 page_range 分段读取]", True


def _resolve_safe_path(file_path: str, allowed_roots: list[Path]) -> Path:
    raw = Path(file_path)
    candidates: list[Path] = []
    if raw.is_absolute():
        candidates.append(raw.resolve())
    else:
        for root in allowed_roots:
            candidates.append((root / raw).resolve())

    for cand in candidates:
        if not cand.is_file():
            continue
        for root in allowed_roots:
            try:
                cand.relative_to(root.resolve())
                return cand
            except ValueError:
                continue
        raise PermissionError(f"路径不在允许的会话/工作区目录内：{file_path}")

    raise FileNotFoundError(f"未找到文件：{file_path}")


def _rows_to_markdown(rows: list[list[Any]], max_rows: int = 40) -> str:
    if not rows:
        return "（空表）"
    clipped = rows[:max_rows]
    width = max(len(r) for r in clipped)
    norm = [[str(cell if cell is not None else "").replace("\n", " ").strip() for cell in r] + [""] * (width - len(r)) for r in clipped]
    header = norm[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for r in norm[1:]:
        lines.append("| " + " | ".join(r) + " |")
    if len(rows) > max_rows:
        lines.append(f"\n*（共 {len(rows)} 行，已展示前 {max_rows} 行）*")
    return "\n".join(lines)


def _parse_pdf(path: Path, mode: str, start_page: int | None, end_page: int | None) -> dict[str, Any]:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return {"ok": False, "error": "缺少依赖 pymupdf，请运行 `pip install pymupdf` 后重试。"}

    doc = fitz.open(path)
    total_pages = len(doc)
    try:
        sample_pages = min(total_pages, 5)
        sampled_chars = sum(len(re.sub(r"\s+", "", doc[i].get_text("text"))) for i in range(sample_pages))
        low_text_density = total_pages > 0 and (sampled_chars / max(sample_pages, 1)) < 25
        scan_warning = (
            "该 PDF 提取到的可复制文字极少，疑似扫描版或纯图片 PDF。若为课程任务书/评分标准，请调用 `parse_assignment_brief` 进行视觉/OCR 结构化提取。"
            if low_text_density
            else ""
        )

        if mode == "outline":
            toc = doc.get_toc()
            toc_lines = [f"{'  ' * max(lvl - 1, 0)}- {title} (p.{pg})" for lvl, title, pg in toc[:120]]
            preview_pages = min(2, total_pages)
            preview = "\n\n".join(f"--- Page {i + 1} ---\n{doc[i].get_text('text').strip()}" for i in range(preview_pages))
            content = (
                f"PDF 总页数：{total_pages}\n"
                + (f"⚠️ 提示：{scan_warning}\n" if scan_warning else "")
                + ("目录结构：\n" + "\n".join(toc_lines) if toc_lines else "目录结构：（PDF 未内嵌书签目录，以下附前 2 页文本预览）")
                + "\n\n"
                + preview
            )
            text, truncated = _truncate(content)
            out: dict[str, Any] = {
                "ok": True,
                "format": "pdf",
                "total_pages": total_pages,
                "low_text_density": low_text_density,
                "truncated": truncated,
                "content": text,
            }
            if scan_warning:
                out["warning"] = scan_warning
            return out

        s = max(1, start_page or 1)
        e = min(total_pages, end_page or (total_pages if mode == "full" else min(s + 9, total_pages)))
        chunks = [f"--- Page {p} ---\n{doc[p - 1].get_text('text').strip()}" for p in range(s, e + 1)]
        raw_body = ("\"⚠️ 提示：\" + scan_warning + \"\\n\\n\"" if False else (f"⚠️ 提示：{scan_warning}\n\n" if scan_warning else "")) + "\n\n".join(chunks)
        text, truncated = _truncate(raw_body)
        out = {
            "ok": True,
            "format": "pdf",
            "total_pages": total_pages,
            "page_range": [s, e],
            "low_text_density": low_text_density,
            "truncated": truncated,
            "content": text,
        }
        if scan_warning:
            out["warning"] = scan_warning
        return out
    finally:
        doc.close()


def _parse_pptx(path: Path, mode: str, start_page: int | None, end_page: int | None) -> dict[str, Any]:
    try:
        from pptx import Presentation
    except ImportError:
        return {"ok": False, "error": "缺少依赖 python-pptx，请运行 `pip install python-pptx` 后重试。"}

    prs = Presentation(path)
    total = len(prs.slides)

    def _slide_text(slide: Any) -> tuple[str, str]:
        title = ""
        body: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                if not txt:
                    continue
                if shape == slide.shapes.title and not title:
                    title = txt.replace("\n", " ")
                else:
                    body.append(txt)
            elif shape.has_table:
                rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                body.append(_rows_to_markdown(rows, max_rows=20))
        return title or "（无标题页）", "\n".join(body)

    if mode == "outline":
        lines = [f"PPTX 总页数：{total}"]
        for idx, slide in enumerate(prs.slides, start=1):
            title, _ = _slide_text(slide)
            lines.append(f"- Slide {idx}: {title}")
        text, truncated = _truncate("\n".join(lines))
        return {"ok": True, "format": "pptx", "total_slides": total, "truncated": truncated, "content": text}

    s = max(1, start_page or 1)
    e = min(total, end_page or total)
    chunks: list[str] = []
    for idx in range(s, e + 1):
        title, body = _slide_text(prs.slides[idx - 1])
        chunks.append(f"### Slide {idx}: {title}\n{body}".strip())
    text, truncated = _truncate("\n\n".join(chunks))
    return {"ok": True, "format": "pptx", "total_slides": total, "slide_range": [s, e], "truncated": truncated, "content": text}


def _parse_docx(path: Path, mode: str) -> dict[str, Any]:
    try:
        from docx import Document
    except ImportError:
        return {"ok": False, "error": "缺少依赖 python-docx，请运行 `pip install python-docx` 后重试。"}

    doc = Document(path)
    tables_md = [
        f"#### 表格 {idx}\n" + _rows_to_markdown([[c.text.strip() for c in r.cells] for r in tbl.rows])
        for idx, tbl in enumerate(doc.tables, start=1)
    ]

    if mode == "table_extract":
        content = "\n\n".join(tables_md) if tables_md else "文档中未检测到表格。"
        text, truncated = _truncate(content)
        return {"ok": True, "format": "docx", "table_count": len(doc.tables), "truncated": truncated, "content": text}

    if mode == "outline":
        headings = [
            f"- [{p.style.name}] {p.text.strip()}"
            for p in doc.paragraphs
            if p.text.strip() and p.style and "heading" in p.style.name.lower()
        ]
        preview = "\n".join(p.text.strip() for p in doc.paragraphs[:25] if p.text.strip())
        content = (
            f"DOCX 段落数：{len(doc.paragraphs)}，表格数：{len(doc.tables)}\n"
            + ("标题大纲：\n" + "\n".join(headings) if headings else "标题大纲：（未检测到 Heading 样式）")
            + f"\n\n前段预览：\n{preview}"
        )
        text, truncated = _truncate(content)
        return {"ok": True, "format": "docx", "truncated": truncated, "content": text}

    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    content = "\n\n".join(paras)
    if tables_md:
        content += "\n\n---\n### 文档附带表格\n" + "\n\n".join(tables_md)
    text, truncated = _truncate(content)
    return {"ok": True, "format": "docx", "table_count": len(doc.tables), "truncated": truncated, "content": text}


def _parse_csv(path: Path, mode: str) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
        rows = list(csv.reader(f, delimiter=delimiter))
    max_rows = 15 if mode == "outline" else 80
    md = _rows_to_markdown(rows, max_rows=max_rows)
    text, truncated = _truncate(f"CSV 总行数：{len(rows)}\n\n{md}")
    return {"ok": True, "format": "csv", "row_count": len(rows), "truncated": truncated, "content": text}


def _parse_xlsx(path: Path, mode: str) -> dict[str, Any]:
    try:
        import openpyxl
    except ImportError:
        return {"ok": False, "error": "缺少依赖 openpyxl，请运行 `pip install openpyxl` 后重试。"}

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        chunks: list[str] = [f"工作表列表：{', '.join(wb.sheetnames)}"]
        max_rows = 12 if mode == "outline" else 50
        for name in wb.sheetnames[:8]:
            ws = wb[name]
            rows = [list(r) for r in ws.iter_rows(max_row=max_rows + 1, values_only=True)]
            chunks.append(f"### Sheet: {name}\n{_rows_to_markdown(rows, max_rows=max_rows)}")
        text, truncated = _truncate("\n\n".join(chunks))
        return {"ok": True, "format": "xlsx", "sheets": wb.sheetnames, "truncated": truncated, "content": text}
    finally:
        wb.close()


def _parse_text_or_code(path: Path, mode: str, start_page: int | None, end_page: int | None) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines()
    total_lines = len(lines)

    if mode == "outline" and total_lines > 80:
        sig_re = re.compile(r"^\s*(#{1,4}\s+|def\s+|async\s+def\s+|class\s+|CREATE\s+TABLE|function\s+|export\s+)", re.IGNORECASE)
        hits = [f"L{idx}: {line}" for idx, line in enumerate(lines, start=1) if sig_re.search(line)]
        head = "\n".join(f"L{idx}: {line}" for idx, line in enumerate(lines[:35], start=1))
        content = f"文本/源码总行数：{total_lines}\n"
        if hits:
            content += "关键结构符号：\n" + "\n".join(hits[:80]) + "\n\n"
        content += f"前 35 行预览：\n{head}"
        text, truncated = _truncate(content)
        return {"ok": True, "format": path.suffix.lstrip(".") or "text", "total_lines": total_lines, "truncated": truncated, "content": text}

    if mode == "page_range" and (start_page or end_page):
        # Interpret page_range on plain text as 100-line pages
        s_line = max(1, ((start_page or 1) - 1) * 100 + 1)
        e_line = min(total_lines, (end_page or (start_page or 1)) * 100)
        body = "\n".join(f"L{i}: {lines[i - 1]}" for i in range(s_line, e_line + 1))
        text, truncated = _truncate(body)
        return {"ok": True, "format": "text", "line_range": [s_line, e_line], "total_lines": total_lines, "truncated": truncated, "content": text}

    numbered = "\n".join(f"L{i}: {line}" for i, line in enumerate(lines, start=1))
    text, truncated = _truncate(numbered)
    return {"ok": True, "format": path.suffix.lstrip(".") or "text", "total_lines": total_lines, "truncated": truncated, "content": text}


def _probe_image_dimensions(raw: bytes) -> tuple[int | None, int | None]:
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
    if len(raw) >= 4 and raw[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h = int.from_bytes(raw[i + 5 : i + 7], "big")
                w = int.from_bytes(raw[i + 7 : i + 9], "big")
                return w, h
            if marker in (0xD8, 0xD9):
                i += 2
                continue
            seg_len = int.from_bytes(raw[i + 2 : i + 4], "big")
            if seg_len < 2:
                break
            i += 2 + seg_len
    return None, None


def _parse_image(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    w, h = _probe_image_dimensions(raw)
    dim_str = f"{w}×{h} px" if (w and h) else "未知尺寸"
    size_kb = round(len(raw) / 1024.0, 1)
    note = (
        f"图片文件：{path.name}（格式：{path.suffix.lstrip('.').upper()}，尺寸：{dim_str}，大小：{size_kb} KB）。\n"
        "若该图片为课程任务书、作业通知或评分标准截图，请调用 `parse_assignment_brief(file_paths=[...])` 提取结构化要求与采分点。"
    )
    return {
        "ok": True,
        "format": "image",
        "width": w,
        "height": h,
        "size_bytes": len(raw),
        "truncated": False,
        "content": note,
    }


def parse_file(
    *,
    file_path: str,
    allowed_roots: list[Path],
    mode: str = "outline",
    start_page: int | None = None,
    end_page: int | None = None,
) -> dict[str, Any]:
    """Parse a coursework file safely within allowed_roots."""
    try:
        resolved = _resolve_safe_path(file_path, allowed_roots)
    except (FileNotFoundError, PermissionError) as exc:
        return {"ok": False, "error": str(exc)}

    ext = resolved.suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        res = _parse_image(resolved)
    elif ext == ".pdf":
        res = _parse_pdf(resolved, mode, start_page, end_page)
    elif ext == ".pptx":
        res = _parse_pptx(resolved, mode, start_page, end_page)
    elif ext == ".docx":
        res = _parse_docx(resolved, mode)
    elif ext in {".csv", ".tsv"}:
        res = _parse_csv(resolved, mode)
    elif ext in {".xlsx", ".xlsm"}:
        res = _parse_xlsx(resolved, mode)
    else:
        res = _parse_text_or_code(resolved, mode, start_page, end_page)

    res["file_name"] = resolved.name
    return res
