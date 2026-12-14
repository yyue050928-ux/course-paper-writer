"""Isolated Python sandbox supporting hardened Docker containers (production) and local subprocess (dev)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

MAX_OUTPUT_CHARS = 8_000
HELPER_MODULE_NAME = "cpw_plot_style.py"

_PLOT_STYLE_HELPER_CODE = '''"""Auto-injected academic plotting style, multi-panel alignment & layout QA helper."""

from __future__ import annotations

import json
import string
from pathlib import Path

OKABE_ITO = [
    "#0072B2",  # Blue
    "#E69F00",  # Orange
    "#009E73",  # Bluish green
    "#CC79A7",  # Reddish purple
    "#56B4E9",  # Sky blue
    "#D55E00",  # Vermilion
    "#F0E442",  # Yellow
    "#333333",  # Dark gray
]

ACADEMIC_PALETTES = {
    "okabe_ito": OKABE_ITO,
    "nature_npg": [
        "#E64B35",  # Coral Red
        "#4DBBD5",  # Cyan Blue
        "#00A087",  # Emerald Teal
        "#3C5488",  # Deep Navy
        "#F39B7F",  # Soft Salmon
        "#8491B4",  # Slate Blue
        "#91D1C2",  # Mint
        "#7E6148",  # Earth Brown
    ],
    "science_aaas": [
        "#3B4992",  # AAAS Blue
        "#EE0000",  # Vivid Red
        "#008B45",  # Forest Green
        "#631879",  # Royal Purple
        "#008280",  # Deep Teal
        "#BB0021",  # Crimson
        "#5F559B",  # Indigo
        "#808180",  # Neutral Gray
    ],
    "academic_blue_violet": [
        "#3B82F6",  # Glacier Blue
        "#7C3AED",  # Lilac Violet
        "#EC4899",  # Velvet Pink
        "#0EA5E9",  # Sky Cyan
        "#14B8A6",  # Academic Teal
        "#6366F1",  # Indigo
        "#F59E0B",  # Warm Amber
        "#475569",  # Slate
    ],
    "muted_morandi": [
        "#4E79A7",  # Steel Blue
        "#F28E2B",  # Muted Orange
        "#59A14F",  # Sage Green
        "#B07AA1",  # Dusty Plum
        "#76B7B2",  # Soft Teal
        "#E15759",  # Muted Coral
        "#EDC948",  # Ochre
        "#79706E",  # Warm Gray
    ],
    "grayscale_print": [
        "#111111",  # Ink Black
        "#525252",  # Dark Gray
        "#878787",  # Mid Gray
        "#BDBDBD",  # Light Gray
        "#333333",  # Charcoal
        "#737373",  # Stone Gray
    ],
    "p2_cool_research": [
        "#1565C0",  # Research Blue
        "#3949AB",  # Deep Periwinkle
        "#006F65",  # Research Teal
        "#5C6BC0",  # Soft Indigo
        "#26A69A",  # Mint Teal
        "#78909C",  # Cool Slate
    ],
    "p1_warm_ml": [
        "#A93636",  # Warm Crimson
        "#146C61",  # Deep Jade
        "#6A5ACD",  # Soft SlateBlue
        "#2F7430",  # Leaf Green
        "#D97706",  # Warm Amber
        "#3B82F6",  # Sky Blue
    ],
    "i1_illustrated_zones": [
        "#2E6B9E",  # I1 Blue Accent
        "#4E8D36",  # I1 Green Accent
        "#C65A22",  # I1 Peach Accent
        "#8B3B83",  # I1 Purple Accent
        "#2F81A8",  # I1 Cyan Accent
        "#9B7B1C",  # I1 Gold Accent
        "#C94D42",  # I1 Coral Accent
    ],
    "blue_monochrome": [
        "#1B3A5C",  # Deep Navy
        "#2E6B9E",  # Nature Blue
        "#42A5F5",  # Bright Blue
        "#5BA0D0",  # Mid Blue
        "#90CAF9",  # Soft Sky
        "#607D8B",  # Blue Slate
    ],
    "purple_green": [
        "#6A1B9A",  # Deep Purple
        "#2E7D32",  # Deep Green
        "#AB47BC",  # Orchid Purple
        "#66BB6A",  # Fresh Green
        "#7B1FA2",  # Violet
        "#4A148C",  # Indigo Purple
    ],
    "teal_amber": [
        "#00897B",  # ICLR Teal
        "#FFB300",  # Vivid Amber
        "#26A69A",  # Light Teal
        "#37474F",  # Dark Slate
        "#607D8B",  # Cool Gray
        "#00695C",  # Deep Teal
    ],
    "navy_coral": [
        "#1A3A5C",  # Journal Navy
        "#E05A47",  # Warm Coral
        "#5B7890",  # Muted Steel
        "#D97757",  # Terracotta
        "#334155",  # Slate Charcoal
        "#B8860B",  # Antique Gold
    ],
    "forest_gold": [
        "#2E7D32",  # Forest Green
        "#C49A00",  # Burnished Gold
        "#4E8D36",  # Meadow Green
        "#6D8B6F",  # Sage Slate
        "#33691E",  # Moss Dark
        "#8D6E63",  # Warm Earth
    ],
}


def get_palette(name: str = "okabe_ito") -> list[str]:
    """Return a copy of the named publication-grade color palette."""
    return list(ACADEMIC_PALETTES.get(name, OKABE_ITO))

JOURNAL_PRESETS = {
    "course": {"single_w": 4.5, "double_w": 6.8, "font_size": 9.5, "line_w": 1.2, "panel_style": "paren", "closed_box": False},
    "zh_core": {"single_w": 3.15, "double_w": 6.7, "font_size": 8.5, "line_w": 1.0, "panel_style": "paren", "closed_box": True},
    "nature": {"single_w": 3.5, "double_w": 7.2, "font_size": 7.0, "line_w": 0.75, "panel_style": "nature", "closed_box": False},
    "science": {"single_w": 3.5, "double_w": 7.2, "font_size": 7.0, "line_w": 0.8, "panel_style": "science", "closed_box": False},
    "ieee": {"single_w": 3.5, "double_w": 7.16, "font_size": 8.5, "line_w": 1.0, "panel_style": "paren", "closed_box": True},
    "elsevier": {"single_w": 3.54, "double_w": 7.48, "font_size": 8.0, "line_w": 0.9, "panel_style": "upper_paren", "closed_box": True},
    # Diagram / visual grammar presets (compatible with setup_academic_style)
    "pastel_airy": {"single_w": 6.0, "double_w": 7.6, "font_size": 9.5, "line_w": 1.3, "panel_style": "paren", "closed_box": False},
    "modern_technical": {"single_w": 5.8, "double_w": 7.6, "font_size": 8.5, "line_w": 1.0, "panel_style": "paren", "closed_box": True},
    "illustrated_modular": {"single_w": 6.2, "double_w": 8.0, "font_size": 9.5, "line_w": 1.4, "panel_style": "paren", "closed_box": False},
    "semantic_zones": {"single_w": 6.2, "double_w": 7.8, "font_size": 9.0, "line_w": 1.25, "panel_style": "paren", "closed_box": False},
    "contrast_ablation": {"single_w": 5.6, "double_w": 7.4, "font_size": 8.5, "line_w": 1.15, "panel_style": "paren", "closed_box": False},
    "dual_fidelity_loop": {"single_w": 6.0, "double_w": 7.8, "font_size": 9.0, "line_w": 1.2, "panel_style": "paren", "closed_box": False},
}

PANEL_STYLES = {
    "nature": lambda s: s,
    "science": lambda s: s.upper(),
    "ieee": lambda s: f"({s})",
    "paren": lambda s: f"({s})",
    "upper": lambda s: s.upper(),
    "upper_paren": lambda s: f"({s.upper()})",
}


def setup_academic_style(
    lang: str = "zh",
    serif_zh: bool = False,
    journal: str = "course",
    palette: str = "okabe_ito",
) -> dict:
    """Configure publication-grade Matplotlib styling with CJK font auto-detection, journal presets & named palettes."""
    import matplotlib as mpl
    from matplotlib import font_manager

    preset = JOURNAL_PRESETS.get(journal, JOURNAL_PRESETS["course"])
    resolved_palette = palette if palette in ACADEMIC_PALETTES else "okabe_ito"
    palette_colors = list(ACADEMIC_PALETTES[resolved_palette])
    use_serif_zh = bool(serif_zh or journal == "zh_core")

    available = {f.name for f in font_manager.fontManager.ttflist}
    chosen_font = "DejaVu Sans"
    if lang == "zh":
        candidates = (
            ["Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", "SimSun", "STSong"]
            if use_serif_zh
            else [
                "Noto Sans CJK SC",
                "Source Han Sans SC",
                "Microsoft YaHei",
                "PingFang SC",
                "SimHei",
                "Heiti SC",
                "STHeiti",
                "WenQuanYi Zen Hei",
            ]
        )
        for name in candidates:
            if name in available:
                chosen_font = name
                break
        mpl.rcParams["font.sans-serif"] = [chosen_font, "DejaVu Sans"]
        if use_serif_zh:
            mpl.rcParams["font.serif"] = ["Times New Roman", chosen_font, "DejaVu Serif"]
            mpl.rcParams["font.family"] = "serif"
    else:
        if journal == "ieee":
            mpl.rcParams["font.serif"] = ["Times New Roman", "DejaVu Serif"]
            mpl.rcParams["font.family"] = "serif"
            chosen_font = "Times New Roman"
        else:
            mpl.rcParams["font.sans-serif"] = ["Arial", "Helvetica", "DejaVu Sans"]
            chosen_font = "Arial"

    base_fs = preset["font_size"]
    mpl.rcParams["axes.unicode_minus"] = False
    mpl.rcParams["axes.prop_cycle"] = mpl.cycler(color=palette_colors)
    mpl.rcParams["axes.spines.top"] = bool(preset.get("closed_box", False))
    mpl.rcParams["axes.spines.right"] = bool(preset.get("closed_box", False))
    mpl.rcParams["axes.grid"] = True
    mpl.rcParams["grid.alpha"] = 0.25
    mpl.rcParams["grid.linestyle"] = "--"
    mpl.rcParams["lines.linewidth"] = preset["line_w"]
    mpl.rcParams["font.size"] = base_fs
    mpl.rcParams["axes.labelsize"] = base_fs + 0.5
    mpl.rcParams["axes.titlesize"] = base_fs + 1.0
    mpl.rcParams["xtick.labelsize"] = max(6.0, base_fs - 1.0)
    mpl.rcParams["ytick.labelsize"] = max(6.0, base_fs - 1.0)
    mpl.rcParams["legend.fontsize"] = max(6.0, base_fs - 1.0)
    mpl.rcParams["legend.frameon"] = False
    mpl.rcParams["figure.dpi"] = 150
    mpl.rcParams["figure.constrained_layout.use"] = True
    mpl.rcParams["savefig.dpi"] = 300
    mpl.rcParams["savefig.bbox"] = "tight"
    return {
        "font": chosen_font,
        "journal": journal,
        "palette": resolved_palette,
        "palette_colors": palette_colors,
        "available_palettes": list(ACADEMIC_PALETTES.keys()),
        "single_col_in": preset["single_w"],
        "double_col_in": preset["double_w"],
        "cjk_ready": chosen_font != "DejaVu Sans" or lang != "zh",
    }


def add_panel_labels(
    fig,
    axes=None,
    labels=None,
    style: str = "paren",
    fontsize=None,
    fontweight: str = "bold",
    x_offset_pt: float = -22.0,
    y_offset_pt: float = 4.0,
):
    """Add horizontally & vertically aligned (a)/(b)/(c) or a/b/c labels to multi-panel subplots."""
    import matplotlib as mpl

    if axes is None:
        data_axes = [ax for ax in fig.axes if ax.get_subplotspec() is not None]
        axes = sorted(
            data_axes,
            key=lambda ax: (-round(ax.get_position().y1, 3), round(ax.get_position().x0, 3)),
        )
    axes = list(axes)
    if not axes:
        return []

    fmt = PANEL_STYLES.get(style, PANEL_STYLES["paren"])
    if labels is None:
        letters = string.ascii_lowercase
        labels = [fmt(letters[i] if i < 26 else letters[i // 26 - 1] + letters[i % 26]) for i in range(len(axes))]

    fs = fontsize or (mpl.rcParams.get("axes.labelsize", 10) + 0.5)
    placed = []
    for ax, lbl in zip(axes, labels):
        ann = ax.annotate(
            lbl,
            xy=(0.0, 1.0),
            xycoords="axes fraction",
            xytext=(x_offset_pt, y_offset_pt),
            textcoords="offset points",
            ha="right",
            va="bottom",
            fontsize=fs,
            fontweight=fontweight,
            color="#111111",
            annotation_clip=False,
        )
        placed.append(ann)
    return placed


def save_figure_bundle(
    fig,
    stem: str,
    formats: tuple[str, ...] = ("png", "svg"),
    dpi: int = 300,
    grayscale_preview: bool = False,
) -> list[str]:
    """Export publication-grade PNG + vector SVG/PDF and optional grayscale legibility preview."""
    base = Path(stem)
    if base.suffix.lower() in {".png", ".svg", ".pdf"}:
        base = base.with_suffix("")
    saved: list[str] = []
    png_path = None
    for fmt in formats:
        ext = fmt.lstrip(".").lower()
        target = base.with_suffix(f".{ext}")
        fig.savefig(str(target), dpi=dpi, bbox_inches="tight")
        saved.append(str(target))
        if ext == "png":
            png_path = target

    if grayscale_preview and png_path and png_path.is_file():
        try:
            from PIL import Image

            gray_target = base.with_name(f"{base.name}_grayscale.png")
            with Image.open(png_path) as im:
                im.convert("L").save(gray_target)
            saved.append(str(gray_target))
        except Exception:
            pass
    return saved


def audit_figure(fig) -> dict:
    """Inspect rendered Matplotlib figure for clipped text, tick overlaps & multi-panel alignment."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_bbox = fig.get_window_extent(renderer=renderer)
    dpi = float(fig.dpi or 150.0)
    pt_per_px = 72.0 / dpi
    issues = []

    data_axes = [ax for ax in fig.axes if ax.get_subplotspec() is not None]
    for idx, ax in enumerate(fig.axes, 1):
        # Check tick label overlaps on X axis
        x_boxes = []
        for lbl in ax.get_xticklabels():
            if lbl.get_visible() and lbl.get_text().strip():
                bb = lbl.get_window_extent(renderer=renderer)
                if bb.width > 0 and bb.height > 0:
                    x_boxes.append(bb)
        for i in range(len(x_boxes) - 1):
            if x_boxes[i].overlaps(x_boxes[i + 1]):
                issues.append(f"axes[{idx}] X-axis tick labels overlap; rotate labels or widen figsize.")
                break

        # Check text clipping outside figure canvas
        for txt in [ax.title, ax.xaxis.label, ax.yaxis.label]:
            if txt.get_visible() and txt.get_text().strip():
                bb = txt.get_window_extent(renderer=renderer)
                if bb.x0 < fig_bbox.x0 - 2 or bb.x1 > fig_bbox.x1 + 2 or bb.y0 < fig_bbox.y0 - 2 or bb.y1 > fig_bbox.y1 + 2:
                    issues.append(f"axes[{idx}] text clipped near canvas edge: {txt.get_text()[:24]!r}")

    # Check multi-panel row top/bottom alignment within 2.5 pt tolerance
    if len(data_axes) >= 2:
        row_groups: dict[int, list] = {}
        for ax in data_axes:
            ss = ax.get_subplotspec()
            if ss is not None:
                row_key = ss.rowspan.start
                row_groups.setdefault(row_key, []).append(ax.get_window_extent(renderer=renderer))
        for r_key, boxes in row_groups.items():
            if len(boxes) >= 2:
                y1s = [b.y1 for b in boxes]
                drift_pt = (max(y1s) - min(y1s)) * pt_per_px
                if drift_pt > 2.5:
                    issues.append(f"row[{r_key}] panel top edges misaligned by {drift_pt:.1f} pt (>2.5 pt).")

    report = {"ok": len(issues) == 0, "panel_count": len(data_axes), "issues": issues}
    print("[FIGURE_QA] " + json.dumps(report, ensure_ascii=False))
    return report
'''


def build_docker_sandbox_command(
    *,
    work_dir: Path,
    script_name: str,
    docker_image: str,
    docker_bin: str = "docker",
) -> list[str]:
    """Build a hardened, network-disabled, resource-capped Docker container command."""
    return [
        docker_bin,
        "run",
        "--rm",
        "--network=none",
        "--cpus=1",
        "--memory=512m",
        "--pids-limit=64",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-e",
        "MPLBACKEND=Agg",
        "-e",
        "MPLCONFIGDIR=/tmp",
        "-e",
        "PYTHONIOENCODING=utf-8",
        "-e",
        "PYTHONUTF8=1",
        "-v",
        f"{work_dir.resolve()}:/workspace:rw",
        "-w",
        "/workspace",
        docker_image,
        "python",
        "-I",
        "-X",
        "utf8",
        f"/workspace/{script_name}",
    ]


def _docker_ready(docker_image: str) -> str | None:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return None
    try:
        probe = subprocess.run(
            [docker_bin, "image", "inspect", docker_image],
            capture_output=True,
            timeout=5,
            check=False,
        )
        return docker_bin if probe.returncode == 0 else None
    except Exception:
        return None


def _prepend_cwd_bootstrap(code: str) -> str:
    """Allow isolated (`python -I`) sandbox scripts to import work_dir helpers like cpw_plot_style."""
    bootstrap = (
        "import os as _cpw_os, sys as _cpw_sys; "
        "_cpw_sys.path.insert(0, _cpw_os.getcwd()) if _cpw_os.getcwd() not in _cpw_sys.path else None\n"
    )
    lines = code.splitlines(keepends=True)
    insert_at = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("from __future__ import "):
            insert_at = idx + 1
        else:
            break
    return "".join(lines[:insert_at]) + bootstrap + "".join(lines[insert_at:])


def run_python_sandbox(
    *,
    code: str,
    purpose: str,
    sandbox_root: Path,
    session_id: str,
    input_files: list[str] | None = None,
    allowed_input_roots: list[Path] | None = None,
    timeout_sec: int = 20,
    backend: str = "auto",
    docker_image: str = "course-paper-sandbox:latest",
) -> dict[str, Any]:
    """Execute Python code inside a hardened Docker container (prod) or isolated subprocess (dev)."""
    timeout = max(5, min(int(timeout_sec), 60))
    work_dir = (sandbox_root / session_id).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    # Resolve backend securely: explicit "docker" NEVER downgrades to host subprocess
    effective_backend = backend.lower().strip() or "auto"
    docker_bin: str | None = None
    if effective_backend == "docker":
        docker_bin = _docker_ready(docker_image)
        if not docker_bin:
            return {
                "ok": False,
                "purpose": purpose,
                "sandbox_backend": "docker",
                "error": (
                    f"生产模式强制要求 Docker 隔离沙箱（镜像 `{docker_image}`），"
                    "但当前环境未检测到可用的 Docker 引擎或沙箱镜像。请先构建 docker/sandbox.Dockerfile。"
                ),
            }
    elif effective_backend == "auto":
        docker_bin = _docker_ready(docker_image)
        effective_backend = "docker" if docker_bin else "local"
    else:
        effective_backend = "local"

    mounted: list[str] = []
    if input_files and allowed_input_roots:
        inputs_dir = work_dir / "inputs"
        inputs_dir.mkdir(exist_ok=True)
        for fp in input_files:
            raw = Path(fp)
            candidates = [raw.resolve()] if raw.is_absolute() else [(r / raw).resolve() for r in allowed_input_roots]
            for cand in candidates:
                if cand.is_file() and any(_is_within(cand, r.resolve()) for r in allowed_input_roots):
                    dest = inputs_dir / cand.name
                    shutil.copy2(cand, dest)
                    mounted.append(str(Path("inputs") / cand.name))
                    break

    before_files = {p.name: p.stat().st_mtime_ns for p in work_dir.iterdir() if p.is_file()}

    helper_path = work_dir / HELPER_MODULE_NAME
    helper_path.write_text(_PLOT_STYLE_HELPER_CODE, encoding="utf-8")

    script_name = f"_run_{int(time.time() * 1000)}.py"
    script_path = work_dir / script_name
    script_path.write_text(_prepend_cwd_bootstrap(code), encoding="utf-8")

    try:
        if effective_backend == "docker" and docker_bin:
            cmd = build_docker_sandbox_command(
                work_dir=work_dir,
                script_name=script_name,
                docker_image=docker_image,
                docker_bin=docker_bin,
            )
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        else:
            env = os.environ.copy()
            env["MPLBACKEND"] = "Agg"
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            if getattr(sys, "frozen", False):
                local_cmd = [sys.executable, "--internal-sandbox-exec", str(script_path)]
            else:
                local_cmd = [sys.executable, "-I", "-X", "utf8", str(script_path)]
            proc = subprocess.run(
                local_cmd,
                cwd=str(work_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "purpose": purpose,
            "sandbox_backend": effective_backend,
            "error": f"脚本执行超过 {timeout} 秒被强制终止，请检查是否存在死循环或过大计算量。",
        }
    finally:
        script_path.unlink(missing_ok=True)
        helper_path.unlink(missing_ok=True)
        shutil.rmtree(work_dir / "__pycache__", ignore_errors=True)

    generated: list[str] = []
    for p in sorted(work_dir.iterdir()):
        if not p.is_file() or p.name.startswith("_run_") or p.name == HELPER_MODULE_NAME:
            continue
        prev = before_files.get(p.name)
        if prev is None or p.stat().st_mtime_ns > prev:
            generated.append(str(p))

    return {
        "ok": proc.returncode == 0,
        "purpose": purpose,
        "sandbox_backend": effective_backend,
        "exit_code": proc.returncode,
        "mounted_inputs": mounted,
        "stdout": proc.stdout[:MAX_OUTPUT_CHARS],
        "stderr": proc.stderr[:MAX_OUTPUT_CHARS],
        "generated_files": generated,
    }


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
