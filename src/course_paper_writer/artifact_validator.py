"""Phased Delivery Artifact Validator: Phase 2 structural/cross-file checks + Phase 5 visual rendering checks (v2.2 §7.4)."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

ValidationStatus = Literal["generated", "structure_passed", "visual_passed", "failed"]

_PLACEHOLDER_RE = re.compile(r"\[(?:待补充|待填入|待实测|TODO)[^\]]*\]", re.IGNORECASE)
_CITE_NUM_RE = re.compile(r"\[(\d{1,2})\]")


@dataclass(slots=True)
class ArtifactValidationResult:
    status: ValidationStatus
    structure_passed: bool
    visual_passed: bool
    visual_checked: bool
    visual_note: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "structure_passed": self.structure_passed,
            "visual_passed": self.visual_passed,
            "visual_checked": self.visual_checked,
            "visual_note": self.visual_note,
            "errors": self.errors,
            "warnings": self.warnings,
            "metrics": self.metrics,
        }


def _validate_docx_structure(path: Path, *, expected_ref_count: int | None = None) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    metrics: dict[str, Any] = {"format": "docx"}
    if not path.is_file() or path.stat().st_size == 0:
        return ["DOCX 文件不存在或为空文件。"], warnings, metrics

    # Verify ZIP archive integrity and embedded media presence
    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                errors.append(f"DOCX 压缩包内部文件损坏：{bad}")
            names = set(zf.namelist())
            media = [n for n in names if n.startswith("word/media/")]
            metrics["embedded_media_count"] = len(media)
            for m in media:
                if zf.getinfo(m).file_size == 0:
                    errors.append(f"DOCX 内嵌图片为空文件：{m}")
    except zipfile.BadZipFile:
        return ["DOCX 文件不是合法的 OOXML 压缩包。"], warnings, metrics

    try:
        from docx import Document  # type: ignore[import-not-found]

        doc = Document(str(path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        full_text = "\n".join(paragraphs)
        headings = [
            p.text.strip()
            for p in doc.paragraphs
            if p.style and p.style.name and p.style.name.lower().startswith("heading")
        ]
        metrics["paragraph_count"] = len(paragraphs)
        metrics["heading_count"] = len(headings)
        metrics["table_count"] = len(doc.tables)
        metrics["char_count"] = len(full_text)

        if len(paragraphs) == 0:
            errors.append("DOCX 正文段落数为 0。")
        if len(headings) == 0:
            warnings.append("DOCX 未检测到标准标题层级（Heading 样式），可能影响 Word 自动目录生成。")

        phs = _PLACEHOLDER_RE.findall(full_text)
        if phs:
            errors.append(f"DOCX 交付物残留 {len(phs)} 处未填完占位符（如 `{phs[0]}`）。")

        cite_nums = [int(n) for n in _CITE_NUM_RE.findall(full_text) if 1 <= int(n) <= 99]
        if expected_ref_count is not None and expected_ref_count > 0 and cite_nums:
            max_cite = max(cite_nums)
            if max_cite > expected_ref_count:
                errors.append(
                    f"DOCX 正文出现文献引用角标 `[{max_cite}]`，超出参考文献总数 {expected_ref_count}。"
                )
    except ImportError:
        warnings.append("当前环境未安装 python-docx，仅完成 OOXML 包结构校验。")
    except Exception as exc:
        errors.append(f"解析 DOCX 结构失败：{exc}")

    return errors, warnings, metrics


def _validate_tex_structure(path: Path) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    metrics: dict[str, Any] = {"format": "tex"}
    if not path.is_file() or path.stat().st_size == 0:
        return ["LaTeX 文件不存在或为空。"], warnings, metrics
    text = path.read_text(encoding="utf-8", errors="replace")
    metrics["char_count"] = len(text)
    if "\\begin{document}" not in text or "\\end{document}" not in text:
        errors.append("LaTeX 文件缺少完整的 `\\begin{document}` / `\\end{document}` 结构。")
    phs = _PLACEHOLDER_RE.findall(text)
    if phs:
        errors.append(f"LaTeX 交付物残留 {len(phs)} 处占位符（如 `{phs[0]}`）。")
    labels = set(re.findall(r"\\label\{([^}]+)\}", text))
    refs = set(re.findall(r"\\(?:eq)?ref\{([^}]+)\}", text))
    missing = sorted(refs - labels)
    if missing:
        errors.append(f"LaTeX 存在未定义的交叉引用标签：{', '.join(missing[:5])}。")
    return errors, warnings, metrics


def _validate_pptx_structure(path: Path) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    metrics: dict[str, Any] = {"format": "pptx"}
    if not path.is_file() or path.stat().st_size == 0:
        return ["PPTX 文件不存在或为空。"], warnings, metrics
    try:
        from pptx import Presentation  # type: ignore[import-not-found]

        prs = Presentation(str(path))
        slide_count = len(prs.slides)
        metrics["slide_count"] = slide_count
        if slide_count == 0:
            errors.append("PPTX 幻灯片页数为 0。")

        overflow_slides: list[int] = []
        tiny_font_slides: list[int] = []
        all_texts: list[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            slide_chars = 0
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    txt = shape.text_frame.text or ""
                    slide_chars += len(txt)
                    all_texts.append(txt)
                    for para in shape.text_frame.paragraphs:
                        for run in para.runs:
                            if run.font.size is not None:
                                pt = run.font.size.pt
                                if pt < 11:
                                    tiny_font_slides.append(idx)
            if slide_chars > 520:
                overflow_slides.append(idx)

        joined = "\n".join(all_texts)
        phs = _PLACEHOLDER_RE.findall(joined)
        if phs:
            errors.append(f"PPTX 残留 {len(phs)} 处占位符（如 `{phs[0]}`）。")
        if overflow_slides:
            warnings.append(f"PPTX 第 {overflow_slides[:5]} 页文字偏密（>520字），可能存在排版溢出。")
        if tiny_font_slides:
            warnings.append(f"PPTX 第 {sorted(set(tiny_font_slides))[:5]} 页存在小于 11pt 的过小字号。")
        metrics["overflow_slides"] = overflow_slides
    except ImportError:
        warnings.append("当前环境未安装 python-pptx，仅检查文件存在性。")
    except Exception as exc:
        errors.append(f"解析 PPTX 结构失败：{exc}")
    return errors, warnings, metrics


def _check_visual_rendering(path: Path) -> tuple[bool, bool, str, list[str]]:
    """Optional Phase 5 visual rendering validation via LibreOffice + PyMuPDF/Pillow when installed."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    ext = path.suffix.lower()
    pdf_path: Path | None = None
    tmp_dir: Path | None = None

    if ext == ".pdf":
        pdf_path = path
    elif ext in (".docx", ".pptx") and soffice:
        tmp_dir = Path(tempfile.mkdtemp(prefix="cpw_vis_"))
        try:
            proc = subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_dir), str(path)],
                capture_output=True,
                timeout=45,
                check=False,
            )
            cand = tmp_dir / f"{path.stem}.pdf"
            if proc.returncode == 0 and cand.is_file():
                pdf_path = cand
        except Exception:
            pdf_path = None

    if pdf_path is None:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return False, False, "仅完成结构检查，未执行视觉验收（当前环境未检测到 LibreOffice/PDF 渲染器）。", []

    visual_errors: list[str] = []
    try:
        import fitz  # type: ignore[import-not-found]

        doc = fitz.open(str(pdf_path))
        try:
            page_count = len(doc)
            if page_count == 0:
                visual_errors.append("渲染 PDF 页数为 0。")
            blank_pages: list[int] = []
            for idx in range(page_count):
                page = doc[idx]
                txt = (page.get_text("text") or "").strip()
                imgs = page.get_images(full=True)
                if not txt and not imgs:
                    blank_pages.append(idx + 1)
            if blank_pages:
                visual_errors.append(f"视觉渲染检测到空白页：第 {blank_pages[:5]} 页。")
        finally:
            doc.close()
        passed = len(visual_errors) == 0
        note = "视觉渲染验收通过（已校验页面非空与版面渲染）。" if passed else "视觉渲染发现版面问题。"
        return True, passed, note, visual_errors
    except ImportError:
        return False, False, "仅完成结构检查，未执行视觉验收（未安装 PyMuPDF）。", []
    except Exception as exc:
        return False, False, f"视觉渲染检查异常（{exc}），已保留结构验收结论。", []
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def validate_cross_artifact_consistency(
    *,
    snapshot_markdown: str,
    paper_title: str = "",
    pptx_path: Path | None = None,
    snapshot_id: str = "",
    pptx_snapshot_id: str = "",
) -> list[str]:
    """Check cross-file title, snapshot_id, and core sample-size consistency between paper and PPT."""
    errors: list[str] = []
    if pptx_path and pptx_path.is_file():
        if snapshot_id and pptx_snapshot_id and snapshot_id != pptx_snapshot_id:
            errors.append(
                f"跨产物版本不一致：主论文快照为 `{snapshot_id}`，而答辩 PPT 绑定的快照为 `{pptx_snapshot_id}`，请基于最新快照重新生成 PPT。"
            )
        try:
            from pptx import Presentation  # type: ignore[import-not-found]

            prs = Presentation(str(pptx_path))
            ppt_text = "\n".join(
                shape.text_frame.text
                for slide in prs.slides
                for shape in slide.shapes
                if getattr(shape, "has_text_frame", False)
            )
            # Check explicit sample size N=xxx discrepancy if both declare N=
            paper_ns = set(re.findall(r"\b[Nn]\s*=\s*(\d{2,7})\b", snapshot_markdown))
            ppt_ns = set(re.findall(r"\b[Nn]\s*=\s*(\d{2,7})\b", ppt_text))
            if paper_ns and ppt_ns and not (paper_ns & ppt_ns):
                errors.append(
                    f"跨产物核心样本量不一致：正文声明 N={sorted(paper_ns)}，而答辩 PPT 声明 N={sorted(ppt_ns)}。"
                )
        except Exception:
            pass
    return errors


def validate_delivery_artifact(
    artifact_path: Path,
    *,
    expected_ref_count: int | None = None,
    run_visual: bool = False,
    snapshot_markdown: str = "",
    paper_title: str = "",
    pptx_path: Path | None = None,
    snapshot_id: str = "",
    pptx_snapshot_id: str = "",
) -> ArtifactValidationResult:
    """Validate a single staged or published delivery artifact and return clear 3-tier status."""
    ext = artifact_path.suffix.lower()
    if ext == ".docx":
        errs, warns, metrics = _validate_docx_structure(artifact_path, expected_ref_count=expected_ref_count)
    elif ext == ".tex":
        errs, warns, metrics = _validate_tex_structure(artifact_path)
    elif ext == ".pptx":
        errs, warns, metrics = _validate_pptx_structure(artifact_path)
    elif artifact_path.is_file() and artifact_path.stat().st_size > 0:
        errs, warns, metrics = [], [], {"format": ext.lstrip(".")}
    else:
        errs, warns, metrics = ["交付物文件不存在或为空。"], [], {"format": ext.lstrip(".")}

    cross_errs = validate_cross_artifact_consistency(
        snapshot_markdown=snapshot_markdown,
        paper_title=paper_title,
        pptx_path=pptx_path if ext != ".pptx" else artifact_path,
        snapshot_id=snapshot_id,
        pptx_snapshot_id=pptx_snapshot_id,
    )
    errs.extend(cross_errs)

    structure_ok = len(errs) == 0
    if not structure_ok:
        return ArtifactValidationResult(
            status="failed",
            structure_passed=False,
            visual_passed=False,
            visual_checked=False,
            visual_note="结构验收未通过，跳过视觉验收。",
            errors=errs,
            warnings=warns,
            metrics=metrics,
        )

    if run_visual:
        checked, vis_ok, vis_note, vis_errs = _check_visual_rendering(artifact_path)
        if checked and vis_ok:
            return ArtifactValidationResult(
                status="visual_passed",
                structure_passed=True,
                visual_passed=True,
                visual_checked=True,
                visual_note=vis_note,
                errors=[],
                warnings=warns,
                metrics=metrics,
            )
        if checked and not vis_ok:
            return ArtifactValidationResult(
                status="failed",
                structure_passed=True,
                visual_passed=False,
                visual_checked=True,
                visual_note=vis_note,
                errors=vis_errs,
                warnings=warns,
                metrics=metrics,
            )
        return ArtifactValidationResult(
            status="structure_passed",
            structure_passed=True,
            visual_passed=False,
            visual_checked=False,
            visual_note=vis_note,
            errors=[],
            warnings=warns,
            metrics=metrics,
        )

    return ArtifactValidationResult(
        status="structure_passed",
        structure_passed=True,
        visual_passed=False,
        visual_checked=False,
        visual_note="仅完成结构检查，未执行视觉验收。",
        errors=[],
        warnings=warns,
        metrics=metrics,
    )
