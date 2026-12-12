"""Editable 16:9 academic defense PPTX generator with built-in XML QA audit.

Distilled from nature-paper2ppt and ppt-master principles:
- Restrained Blue · Violet · Pink · White academic slide theme
- 6 varied visual archetypes (cover / claim_led / figure_dominant / comparison / process / summary)
- Aspect-ratio-preserving embedded sandbox figures + native editable tables + speaker notes
- Deterministic post-export XML QA audit (bounds, text budget, AI-cliche phrases, notes presence)
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from course_paper_writer.tools.exporter import _resolve_output_path

SLIDE_W_IN = 13.333
SLIDE_H_IN = 7.5
EMU_PER_INCH = 914_400
SLIDE_W_EMU = int(SLIDE_W_IN * EMU_PER_INCH)
SLIDE_H_EMU = int(SLIDE_H_IN * EMU_PER_INCH)

# Restrained Blue · Violet · Pink · White academic presentation palette
COLOR_CANVAS = (251, 251, 255)      # #FBFBFF airy off-white
COLOR_INK = (30, 41, 59)            # #1E293B deep slate ink
COLOR_MUTED = (100, 116, 139)       # #64748B secondary caption slate
COLOR_VIOLET = (99, 102, 241)       # #6366F1 indigo-violet accent
COLOR_BLUE = (59, 130, 246)         # #3B82F6 crisp academic blue
COLOR_PINK = (236, 72, 153)         # #EC4899 subtle rose highlight
COLOR_CARD_BG = (255, 255, 255)     # pure white surface
COLOR_SOFT_TINT = (241, 245, 255)   # #F1F5FF light indigo tint
COLOR_PINK_TINT = (253, 242, 248)   # #FDF2F8 soft rose tint
COLOR_BORDER = (226, 232, 240)      # #E2E8F0 clean hairline

PPTX_NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}

AI_CLICHE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("一句话总结", re.compile(r"一句话总结")),
    ("最有价值的后续方向", re.compile(r"最有价值的后续方向")),
    ("不是……而是……", re.compile(r"不是.{0,18}而是")),
    ("不只是……更是……", re.compile(r"不只是.{0,18}更是")),
    ("值得注意的是", re.compile(r"值得注意的是")),
    ("总的来说", re.compile(r"总的来说")),
    ("从某种意义上", re.compile(r"从某种意义上")),
    ("提供了新的视角", re.compile(r"提供.{0,8}新的视角")),
    ("具有重要意义", re.compile(r"具有重要意义")),
    ("未来可以进一步探索", re.compile(r"未来可以进一步探索")),
    ("随着科技的飞速发展", re.compile(r"随着.{0,10}飞速发展")),
)


def _find_figure_file(figure_path: str, allowed_roots: list[Path]) -> Path | None:
    if not figure_path or not figure_path.strip():
        return None
    raw = Path(figure_path.strip())
    candidates = [raw.resolve()] if raw.is_absolute() else [(r / raw).resolve() for r in allowed_roots]
    # Also check by basename inside allowed_roots (e.g. sandbox/<sid>/fig1.png)
    if not raw.is_absolute():
        candidates.extend((r / raw.name).resolve() for r in allowed_roots)
    resolved_roots = [r.resolve() for r in allowed_roots]
    for cand in candidates:
        if not cand.is_file():
            continue
        if cand.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"}:
            continue
        if any(_is_within(cand, root) for root in resolved_roots):
            return cand
    return None


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _image_aspect_ratio(img_path: Path) -> float:
    """Return width/height ratio using Pillow if available, else PNG header fallback."""
    try:
        from PIL import Image

        with Image.open(img_path) as im:
            w, h = im.size
            if w > 0 and h > 0:
                return w / h
    except Exception:
        pass
    # Minimal PNG IHDR fallback
    try:
        data = img_path.read_bytes()
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            w = int.from_bytes(data[16:20], "big")
            h = int.from_bytes(data[20:24], "big")
            if w > 0 and h > 0:
                return w / h
    except Exception:
        pass
    return 1.5


def audit_pptx_deck(pptx_path: Path) -> dict[str, Any]:
    """Lightweight deterministic XML QA audit on generated PPTX (bounds, text budget, clichés, notes)."""
    findings: list[dict[str, Any]] = []
    slide_count = 0
    notes_count = 0
    media_count = 0

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = zf.namelist()
        slide_files = sorted(
            [n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
            key=lambda s: int(re.search(r"(\d+)\.xml$", s).group(1)),  # type: ignore[union-attr]
        )
        slide_count = len(slide_files)
        notes_count = sum(1 for n in names if re.match(r"^ppt/notesSlides/notesSlide\d+\.xml$", n))
        media_count = sum(1 for n in names if n.startswith("ppt/media/"))

        slide_cx, slide_cy = SLIDE_W_EMU, SLIDE_H_EMU
        if "ppt/presentation.xml" in names:
            pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            sz = pres_root.find(".//p:sldSz", PPTX_NS)
            if sz is not None:
                slide_cx = int(sz.get("cx", slide_cx))
                slide_cy = int(sz.get("cy", slide_cy))

        for s_idx, sf in enumerate(slide_files, 1):
            root = ET.fromstring(zf.read(sf))
            slide_texts: list[str] = []

            for sp in root.findall(".//p:sp", PPTX_NS) + root.findall(".//p:pic", PPTX_NS):
                xfrm = sp.find(".//a:xfrm", PPTX_NS)
                if xfrm is not None:
                    off = xfrm.find("a:off", PPTX_NS)
                    ext = xfrm.find("a:ext", PPTX_NS)
                    if off is not None and ext is not None:
                        x = int(off.get("x", 0))
                        y = int(off.get("y", 0))
                        cx = int(ext.get("cx", 0))
                        cy = int(ext.get("cy", 0))
                        tol = int(0.05 * EMU_PER_INCH)
                        if x < -tol or y < -tol or x + cx > slide_cx + tol or y + cy > slide_cy + tol:
                            findings.append(
                                {
                                    "severity": "high",
                                    "slide": s_idx,
                                    "code": "shape_out_of_bounds",
                                    "message": f"第 {s_idx} 页存在超出画布边界的元素。",
                                }
                            )

                txt = "".join(t.text or "" for t in sp.findall(".//a:t", PPTX_NS)).strip()
                if txt:
                    slide_texts.append(txt)

            full_text = "\n".join(slide_texts)
            for label, pat in AI_CLICHE_PATTERNS:
                if pat.search(full_text):
                    findings.append(
                        {
                            "severity": "medium",
                            "slide": s_idx,
                            "code": "ai_cliche_phrase",
                            "message": f"第 {s_idx} 页出现模板化套话「{label}」，建议替换为基于数据/方法的具体表述。",
                        }
                    )

            # Check on-slide text budget (excluding cover slide)
            if s_idx > 1 and len(full_text) > 260:
                findings.append(
                    {
                        "severity": "medium",
                        "slide": s_idx,
                        "code": "slide_text_dense",
                        "message": f"第 {s_idx} 页页面文字偏密（{len(full_text)} 字符），建议精简要点并将长解释放入演讲者备注。",
                    }
                )

    high_count = sum(1 for f in findings if f["severity"] == "high")
    return {
        "ok": high_count == 0,
        "slide_count": slide_count,
        "notes_count": notes_count,
        "media_count": media_count,
        "high_severity_count": high_count,
        "findings": findings,
    }


def export_defense_pptx(
    *,
    deck_title: str,
    slides: list[dict[str, Any]],
    output_path: str,
    exports_dir: Path,
    allowed_roots: list[Path],
    subtitle: str = "",
    overwrite_confirmed: bool = False,
) -> dict[str, Any]:
    """Build a 16:9 editable academic defense PPTX deck with built-in QA."""
    out_path = _resolve_output_path(output_path or "defense_slides.pptx", exports_dir)
    if out_path.suffix.lower() != ".pptx":
        out_path = out_path.with_suffix(".pptx")

    if out_path.exists() and not overwrite_confirmed:
        return {
            "ok": False,
            "needs_confirmation": True,
            "output_path": str(out_path),
            "error": (
                f"目标答辩 PPT 文件 `{out_path.name}` 已存在。根据安全规范，覆盖前必须先向用户确认；"
                "获用户同意后请重新调用并传入 overwrite_confirmed=true。"
            ),
        }

    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
        from pptx.util import Inches, Pt
    except ImportError:
        return {
            "ok": False,
            "error": "缺少 python-pptx 依赖，无法生成 .pptx 文件。请安装 `pip install python-pptx` 后重试。",
        }

    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W_IN)
    prs.slide_height = Inches(SLIDE_H_IN)
    blank_layout = prs.slide_layouts[6]

    font_name = "Microsoft YaHei"

    def rgb(tup: tuple[int, int, int]) -> Any:
        return RGBColor(tup[0], tup[1], tup[2])

    def set_bg(slide: Any, color: tuple[int, int, int] = COLOR_CANVAS) -> None:
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = rgb(color)

    def add_textbox(
        slide: Any,
        left: float,
        top: float,
        width: float,
        height: float,
        text: str,
        *,
        size_pt: float = 16,
        bold: bool = False,
        color: tuple[int, int, int] = COLOR_INK,
        align: Any = PP_ALIGN.LEFT,
        valign: Any = MSO_ANCHOR.TOP,
    ) -> Any:
        tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = valign
        tf.margin_left = Inches(0.06)
        tf.margin_right = Inches(0.06)
        tf.margin_top = Inches(0.04)
        tf.margin_bottom = Inches(0.04)
        p = tf.paragraphs[0]
        p.alignment = align
        run = p.add_run()
        run.text = text
        run.font.name = font_name
        run.font.size = Pt(size_pt)
        run.font.bold = bold
        run.font.color.rgb = rgb(color)
        return tb

    def add_header(slide: Any, *, kicker: str, title: str, page_num: int, total_pages: int) -> None:
        # Subtle top accent bar (Blue -> Violet -> Pink segmented hairlines)
        for seg_idx, (seg_x, seg_w, seg_col) in enumerate(
            [(0.0, 4.44, COLOR_BLUE), (4.44, 4.45, COLOR_VIOLET), (8.89, 4.443, COLOR_PINK)]
        ):
            bar = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(seg_x), Inches(0.0), Inches(seg_w), Inches(0.06)
            )
            bar.fill.solid()
            bar.fill.fore_color.rgb = rgb(seg_col)
            bar.line.fill.background()

        if kicker:
            add_textbox(
                slide,
                0.7,
                0.32,
                9.5,
                0.32,
                kicker,
                size_pt=11,
                bold=True,
                color=COLOR_VIOLET,
            )
        add_textbox(
            slide,
            0.7,
            0.64 if kicker else 0.42,
            11.2,
            0.72,
            title,
            size_pt=24,
            bold=True,
            color=COLOR_INK,
        )
        # Clean divider line
        div = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(0.7), Inches(1.42), Inches(11.93), Inches(0.015)
        )
        div.fill.solid()
        div.fill.fore_color.rgb = rgb(COLOR_BORDER)
        div.line.fill.background()

        # Quiet page number footer
        add_textbox(
            slide,
            11.5,
            7.02,
            1.15,
            0.3,
            f"{page_num} / {total_pages}",
            size_pt=10,
            color=COLOR_MUTED,
            align=PP_ALIGN.RIGHT,
        )

    def add_takeaway_strip(slide: Any, takeaway: str) -> None:
        if not takeaway:
            return
        strip = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(6.28), Inches(11.93), Inches(0.56)
        )
        strip.fill.solid()
        strip.fill.fore_color.rgb = rgb(COLOR_SOFT_TINT)
        strip.line.color.rgb = rgb(COLOR_BORDER)
        strip.line.width = Pt(0.75)
        add_textbox(
            slide,
            0.9,
            6.34,
            11.5,
            0.44,
            takeaway,
            size_pt=13,
            bold=True,
            color=COLOR_VIOLET,
            valign=MSO_ANCHOR.MIDDLE,
        )

    def add_bullets_box(
        slide: Any,
        left: float,
        top: float,
        width: float,
        height: float,
        bullets: list[str],
        *,
        size_pt: float = 15,
    ) -> None:
        if not bullets:
            return
        tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.08)
        tf.margin_right = Inches(0.08)
        for idx, b in enumerate(bullets[:4]):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.space_after = Pt(12)
            p.line_spacing = 1.25
            r_dot = p.add_run()
            r_dot.text = "▪  "
            r_dot.font.name = font_name
            r_dot.font.size = Pt(size_pt)
            r_dot.font.bold = True
            r_dot.font.color.rgb = rgb(COLOR_PINK if idx % 2 else COLOR_VIOLET)

            r_txt = p.add_run()
            r_txt.text = str(b).strip()
            r_txt.font.name = font_name
            r_txt.font.size = Pt(size_pt)
            r_txt.font.color.rgb = rgb(COLOR_INK)

    def set_notes(slide: Any, text: str) -> None:
        if not text:
            return
        notes_slide = slide.notes_slide
        notes_slide.notes_text_frame.text = text

    total_pages = 1 + len(slides)
    embedded_figures: list[str] = []
    missing_figures: list[str] = []

    # === Slide 1: Cover Slide (Restrained typographic hero, zero dashboard clutter) ===
    cover = prs.slides.add_slide(blank_layout)
    set_bg(cover, COLOR_CANVAS)
    # Minimal left vertical gradient-inspired bar (3 clean stacked accent segments)
    for seg_y, seg_h, seg_col in [(0.0, 2.5, COLOR_BLUE), (2.5, 2.5, COLOR_VIOLET), (5.0, 2.5, COLOR_PINK)]:
        sbar = cover.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.0), Inches(seg_y), Inches(0.22), Inches(seg_h))
        sbar.fill.solid()
        sbar.fill.fore_color.rgb = rgb(seg_col)
        sbar.line.fill.background()

    add_textbox(
        cover,
        1.1,
        1.75,
        8.5,
        0.4,
        "本科课程学术答辩与成果汇报",
        size_pt=13,
        bold=True,
        color=COLOR_VIOLET,
    )
    add_textbox(
        cover,
        1.1,
        2.3,
        11.0,
        1.9,
        deck_title.strip(),
        size_pt=36,
        bold=True,
        color=COLOR_INK,
    )
    if subtitle:
        add_textbox(
            cover,
            1.1,
            4.45,
            10.5,
            0.9,
            subtitle.strip(),
            size_pt=16,
            color=COLOR_MUTED,
        )
    add_textbox(
        cover,
        1.1,
        6.35,
        10.5,
        0.45,
        "汇报人：[姓名]   |   学号：[学号]   |   指导教师：[教师姓名]",
        size_pt=12,
        color=COLOR_MUTED,
    )
    set_notes(cover, f"开场白：各位老师、同学大家好，今天我汇报的题目是《{deck_title.strip()}》。预计用时约 5-8 分钟。")

    # === Content Slides ===
    for idx, spec in enumerate(slides, start=2):
        slide = prs.slides.add_slide(blank_layout)
        set_bg(slide, COLOR_CANVAS)

        layout = str(spec.get("layout") or "claim_led")
        title = str(spec.get("title") or f"第 {idx} 页").strip()
        kicker = str(spec.get("kicker") or "").strip()
        lead_claim = str(spec.get("lead_claim") or "").strip()
        bullets = [str(x).strip() for x in (spec.get("bullets") or []) if str(x).strip()]
        takeaway = str(spec.get("takeaway") or "").strip()
        notes = str(spec.get("speaker_notes") or "").strip()

        add_header(slide, kicker=kicker, title=title, page_num=idx, total_pages=total_pages)

        if layout == "figure_dominant":
            fig_ref = str(spec.get("figure_path") or "").strip()
            fig_caption = str(spec.get("figure_caption") or "").strip()
            fig_file = _find_figure_file(fig_ref, allowed_roots)

            # 68/32 asymmetric hero figure left + narrow interpretation rail right
            frame_l, frame_t, frame_w, frame_h = 0.7, 1.68, 7.85, 4.15
            box = slide.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE,
                Inches(frame_l),
                Inches(frame_t),
                Inches(frame_w),
                Inches(frame_h),
            )
            box.fill.solid()
            box.fill.fore_color.rgb = rgb(COLOR_CARD_BG)
            box.line.color.rgb = rgb(COLOR_BORDER)
            box.line.width = Pt(1.0)

            if fig_file is not None:
                ar = _image_aspect_ratio(fig_file)
                pad = 0.16
                max_w = frame_w - 2 * pad
                max_h = frame_h - 2 * pad
                if max_w / max_h > ar:
                    img_h = max_h
                    img_w = img_h * ar
                else:
                    img_w = max_w
                    img_h = img_w / ar
                img_l = frame_l + (frame_w - img_w) / 2
                img_t = frame_t + (frame_h - img_h) / 2
                slide.shapes.add_picture(
                    str(fig_file), Inches(img_l), Inches(img_t), width=Inches(img_w), height=Inches(img_h)
                )
                embedded_figures.append(fig_file.name)
            else:
                if fig_ref:
                    missing_figures.append(fig_ref)
                add_textbox(
                    slide,
                    frame_l + 0.4,
                    frame_t + 1.5,
                    frame_w - 0.8,
                    1.1,
                    f"[待插入图表：{fig_ref or '请放报告核心实验图/架构图'}]",
                    size_pt=14,
                    color=COLOR_MUTED,
                    align=PP_ALIGN.CENTER,
                    valign=MSO_ANCHOR.MIDDLE,
                )

            if fig_caption:
                add_textbox(slide, frame_l, 5.88, frame_w, 0.34, fig_caption, size_pt=10.5, color=COLOR_MUTED)

            # Right narrow interpretation rail
            rail_l, rail_w = 8.82, 3.81
            if lead_claim:
                accent_card = slide.shapes.add_shape(
                    MSO_SHAPE.ROUNDED_RECTANGLE, Inches(rail_l), Inches(1.68), Inches(rail_w), Inches(1.25)
                )
                accent_card.fill.solid()
                accent_card.fill.fore_color.rgb = rgb(COLOR_SOFT_TINT)
                accent_card.line.color.rgb = rgb(COLOR_BORDER)
                add_textbox(
                    slide,
                    rail_l + 0.14,
                    1.78,
                    rail_w - 0.28,
                    1.05,
                    lead_claim,
                    size_pt=13.5,
                    bold=True,
                    color=COLOR_INK,
                    valign=MSO_ANCHOR.MIDDLE,
                )
                add_bullets_box(slide, rail_l, 3.12, rail_w, 2.9, bullets, size_pt=13.5)
            else:
                add_bullets_box(slide, rail_l, 1.72, rail_w, 4.3, bullets, size_pt=14)

            add_takeaway_strip(slide, takeaway)

        elif layout == "comparison":
            headers = [str(h) for h in (spec.get("table_headers") or [])]
            rows = [[str(c) for c in r] for r in (spec.get("table_rows") or [])]
            if lead_claim:
                add_textbox(slide, 0.7, 1.62, 11.93, 0.52, lead_claim, size_pt=15, bold=True, color=COLOR_VIOLET)
            table_top = 2.24 if lead_claim else 1.72
            if headers and rows:
                n_rows = 1 + min(len(rows), 7)
                n_cols = len(headers)
                tbl_h = min(3.85, 0.52 * n_rows)
                tbl_shape = slide.shapes.add_table(
                    n_rows, n_cols, Inches(0.7), Inches(table_top), Inches(11.93), Inches(tbl_h)
                )
                tbl = tbl_shape.table
                for c_idx, h_text in enumerate(headers):
                    cell = tbl.cell(0, c_idx)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = rgb(COLOR_VIOLET)
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    p = cell.text_frame.paragraphs[0]
                    p.alignment = PP_ALIGN.CENTER
                    r = p.add_run()
                    r.text = h_text
                    r.font.name = font_name
                    r.font.size = Pt(13)
                    r.font.bold = True
                    r.font.color.rgb = rgb((255, 255, 255))
                for r_idx, row in enumerate(rows[:7], start=1):
                    bg = COLOR_CARD_BG if r_idx % 2 == 1 else COLOR_SOFT_TINT
                    for c_idx in range(n_cols):
                        val = row[c_idx] if c_idx < len(row) else ""
                        cell = tbl.cell(r_idx, c_idx)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = rgb(bg)
                        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                        p = cell.text_frame.paragraphs[0]
                        p.alignment = PP_ALIGN.LEFT if c_idx == 0 else PP_ALIGN.CENTER
                        r = p.add_run()
                        r.text = val
                        r.font.name = font_name
                        r.font.size = Pt(12.5)
                        r.font.bold = c_idx == 0
                        r.font.color.rgb = rgb(COLOR_INK)
            else:
                add_bullets_box(slide, 0.7, table_top, 11.93, 3.8, bullets, size_pt=15)
            add_takeaway_strip(slide, takeaway)

        elif layout == "process":
            steps = spec.get("steps") or []
            if lead_claim:
                add_textbox(slide, 0.7, 1.65, 11.93, 0.55, lead_claim, size_pt=15, bold=True, color=COLOR_INK)
            if steps:
                capped = steps[:5]
                n = len(capped)
                gap = 0.24
                total_w = 11.93
                card_w = (total_w - gap * (n - 1)) / n
                card_top = 2.42 if lead_claim else 2.05
                card_h = 3.25
                step_colors = [COLOR_BLUE, COLOR_VIOLET, COLOR_PINK, COLOR_BLUE, COLOR_VIOLET]
                for s_i, st in enumerate(capped):
                    cx = 0.7 + s_i * (card_w + gap)
                    card = slide.shapes.add_shape(
                        MSO_SHAPE.ROUNDED_RECTANGLE,
                        Inches(cx),
                        Inches(card_top),
                        Inches(card_w),
                        Inches(card_h),
                    )
                    card.fill.solid()
                    card.fill.fore_color.rgb = rgb(COLOR_CARD_BG)
                    card.line.color.rgb = rgb(COLOR_BORDER)
                    card.line.width = Pt(1.0)

                    # Top step pill accent
                    pill = slide.shapes.add_shape(
                        MSO_SHAPE.ROUNDED_RECTANGLE,
                        Inches(cx + 0.16),
                        Inches(card_top + 0.18),
                        Inches(0.54),
                        Inches(0.32),
                    )
                    pill.fill.solid()
                    pill.fill.fore_color.rgb = rgb(step_colors[s_i % len(step_colors)])
                    pill.line.fill.background()
                    add_textbox(
                        slide,
                        cx + 0.16,
                        card_top + 0.18,
                        0.54,
                        0.32,
                        f"0{s_i + 1}",
                        size_pt=11,
                        bold=True,
                        color=(255, 255, 255),
                        align=PP_ALIGN.CENTER,
                        valign=MSO_ANCHOR.MIDDLE,
                    )
                    add_textbox(
                        slide,
                        cx + 0.16,
                        card_top + 0.65,
                        card_w - 0.32,
                        0.68,
                        str(st.get("step") or ""),
                        size_pt=14.5,
                        bold=True,
                        color=COLOR_INK,
                    )
                    add_textbox(
                        slide,
                        cx + 0.16,
                        card_top + 1.4,
                        card_w - 0.32,
                        1.65,
                        str(st.get("detail") or ""),
                        size_pt=12.5,
                        color=COLOR_MUTED,
                    )
            else:
                add_bullets_box(slide, 0.7, 2.2, 11.93, 3.8, bullets, size_pt=15)
            add_takeaway_strip(slide, takeaway)

        elif layout == "summary":
            # Open discussion/conclusion composition without fake equal cards
            if lead_claim:
                quote_bar = slide.shapes.add_shape(
                    MSO_SHAPE.RECTANGLE, Inches(0.7), Inches(1.8), Inches(0.08), Inches(1.1)
                )
                quote_bar.fill.solid()
                quote_bar.fill.fore_color.rgb = rgb(COLOR_PINK)
                quote_bar.line.fill.background()
                add_textbox(
                    slide,
                    0.96,
                    1.8,
                    11.5,
                    1.15,
                    lead_claim,
                    size_pt=20,
                    bold=True,
                    color=COLOR_INK,
                    valign=MSO_ANCHOR.MIDDLE,
                )
                add_bullets_box(slide, 0.96, 3.25, 11.4, 2.85, bullets, size_pt=15.5)
            else:
                add_bullets_box(slide, 0.7, 1.9, 11.93, 4.1, bullets, size_pt=16)
            add_takeaway_strip(slide, takeaway)

        else:  # claim_led (default)
            if lead_claim:
                lead_box = slide.shapes.add_shape(
                    MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(1.75), Inches(11.93), Inches(1.22)
                )
                lead_box.fill.solid()
                lead_box.fill.fore_color.rgb = rgb(COLOR_SOFT_TINT)
                lead_box.line.color.rgb = rgb(COLOR_BORDER)
                add_textbox(
                    slide,
                    0.95,
                    1.85,
                    11.4,
                    1.02,
                    lead_claim,
                    size_pt=18,
                    bold=True,
                    color=COLOR_INK,
                    valign=MSO_ANCHOR.MIDDLE,
                )
                add_bullets_box(slide, 0.82, 3.28, 11.65, 2.82, bullets, size_pt=15.5)
            else:
                add_bullets_box(slide, 0.82, 1.85, 11.65, 4.2, bullets, size_pt=16)
            add_takeaway_strip(slide, takeaway)

        set_notes(slide, notes or f"本页核心：{title}。")

    prs.save(str(out_path))
    qa = audit_pptx_deck(out_path)
    return {
        "ok": True,
        "output_path": str(out_path),
        "slide_count": qa["slide_count"],
        "embedded_figures": embedded_figures,
        "missing_figures": missing_figures,
        "qa": qa,
    }
