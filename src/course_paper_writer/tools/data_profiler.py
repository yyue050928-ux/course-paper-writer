"""Read-only dataset profiler & chart-selection advisor (inspired by scipilot-figure-skill & nature-statistics)."""

from __future__ import annotations

import csv
import hashlib
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

MAX_PROFILE_ROWS = 20_000


def _sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _resolve_safe_path(file_path: str, allowed_roots: list[Path]) -> Path | None:
    raw = Path(file_path)
    candidates = [raw.resolve()] if raw.is_absolute() else [(r / raw).resolve() for r in allowed_roots]
    for cand in candidates:
        if cand.is_file() and any(_is_within(cand, r) for r in allowed_roots):
            return cand
    return None


def _try_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in {"na", "n/a", "nan", "null", "none", "-", "--"}:
        return None
    try:
        f = float(s)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except ValueError:
        return None


def _quantile(sorted_vals: list[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _skewness(vals: list[float], mean_v: float, std_v: float) -> float | None:
    n = len(vals)
    if n < 3 or std_v <= 0:
        return None
    m3 = sum(((x - mean_v) / std_v) ** 3 for x in vals)
    return round((n / ((n - 1) * (n - 2))) * m3, 3)


def _read_tabular_rows(
    path: Path, sheet_name: str | None = None
) -> tuple[list[str], list[list[Any]], bool, int, str, list[str]]:
    """Read tabular rows with exact total_rows counting and strict Excel sheet validation (fixes D8)."""
    ext = path.suffix.lower()
    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = csv.reader(fh, delimiter=delim)
            headers: list[str] = []
            data_rows: list[list[Any]] = []
            truncated = False
            total_data_rows = 0
            for idx, row in enumerate(reader):
                if not any(cell.strip() for cell in row):
                    continue
                if not headers:
                    headers = [str(c).strip() or f"col_{i+1}" for i, c in enumerate(row)]
                    continue
                total_data_rows += 1
                if len(data_rows) < MAX_PROFILE_ROWS:
                    data_rows.append(row)
                else:
                    truncated = True
        return headers, data_rows, truncated, total_data_rows, "", []

    if ext == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            available = list(wb.sheetnames)
            if sheet_name:
                if sheet_name not in available:
                    raise ValueError(
                        f"指定的工作表 `{sheet_name}` 不存在。文件 `{path.name}` 中的真实工作表清单为：{', '.join(available)}。"
                    )
                ws = wb[sheet_name]
                actual_sheet = sheet_name
            else:
                ws = wb.active
                actual_sheet = ws.title if ws is not None else (available[0] if available else "")
            headers = []
            data_rows = []
            truncated = False
            total_data_rows = 0
            for row in ws.iter_rows(values_only=True):
                if not any(c is not None and str(c).strip() != "" for c in row):
                    continue
                if not headers:
                    headers = [str(c).strip() if c is not None else f"col_{i+1}" for i, c in enumerate(row)]
                    continue
                total_data_rows += 1
                if len(data_rows) < MAX_PROFILE_ROWS:
                    data_rows.append(list(row))
                else:
                    truncated = True
            return headers, data_rows, truncated, total_data_rows, actual_sheet, available
        finally:
            wb.close()

    raise ValueError(f"暂不支持的数据表格式 `{ext}`，请提供 .csv / .tsv / .xlsx 文件。")


def profile_dataset(
    *,
    file_path: str,
    allowed_roots: list[Path],
    group_by: str | None = None,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    """Inspect a tabular dataset and emit statistics, small-n warnings, and chart recommendations."""
    resolved = _resolve_safe_path(file_path, allowed_roots)
    if resolved is None:
        return {
            "ok": False,
            "error": f"未在当前会话允许目录中找到数据文件：`{file_path}`（请先上传文件）。",
        }

    try:
        headers, rows, truncated, total_rows, actual_sheet_name, available_sheets = _read_tabular_rows(
            resolved, sheet_name=sheet_name
        )
    except Exception as exc:
        return {"ok": False, "error": f"解析数据表失败：{exc}"}

    if not headers or not rows:
        return {"ok": False, "error": f"数据文件 `{resolved.name}` 为空或缺少有效数据行。"}

    file_sha256 = _sha256_path(resolved)
    n_rows = len(rows)
    n_cols = len(headers)
    calculation_scope = "sampled" if truncated else "full"
    range_sig = f"rows:1-{n_rows}/{total_rows};cols:{n_cols}"

    columns_summary: list[dict[str, Any]] = []
    numeric_cols: list[str] = []
    categorical_cols: list[str] = []
    warnings: list[str] = []

    col_raw_values: dict[str, list[Any]] = {}
    for col_idx, name in enumerate(headers):
        vals = [r[col_idx] if col_idx < len(r) else None for r in rows]
        col_raw_values[name] = vals
        non_empty = [v for v in vals if v is not None and str(v).strip() != ""]
        missing_count = n_rows - len(non_empty)
        missing_rate = round(missing_count / n_rows, 4) if n_rows else 0.0

        num_vals = [f for f in (_try_float(v) for v in non_empty) if f is not None]
        is_numeric = len(non_empty) > 0 and (len(num_vals) / len(non_empty)) >= 0.85

        lower_name = name.lower()
        distinct_count = len({str(v).strip() for v in non_empty})

        if is_numeric:
            is_id_like = (
                distinct_count == len(non_empty)
                and len(non_empty) >= 5
                and (
                    lower_name in {"id", "index", "idx", "no", "trial", "sample_id", "序号", "编号", "组号"}
                    or lower_name.endswith("_id")
                )
            )
            inferred = "id_like" if is_id_like else "numeric"
            sorted_v = sorted(num_vals)
            mean_v = statistics.fmean(sorted_v)
            std_v = statistics.stdev(sorted_v) if len(sorted_v) >= 2 else 0.0
            q1 = _quantile(sorted_v, 0.25)
            med = _quantile(sorted_v, 0.50)
            q3 = _quantile(sorted_v, 0.75)
            iqr = q3 - q1
            outliers = (
                sum(1 for x in sorted_v if x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr)
                if iqr > 0
                else 0
            )
            skew = _skewness(sorted_v, mean_v, std_v)
            entry: dict[str, Any] = {
                "name": name,
                "inferred_type": inferred,
                "non_null": len(num_vals),
                "missing_rate": missing_rate,
                "mean": round(mean_v, 6),
                "std": round(std_v, 6),
                "min": round(sorted_v[0], 6),
                "q1": round(q1, 6),
                "median": round(med, 6),
                "q3": round(q3, 6),
                "max": round(sorted_v[-1], 6),
                "iqr_outliers": outliers,
                "skewness": skew,
            }
            if inferred == "numeric":
                numeric_cols.append(name)
                if skew is not None and abs(skew) >= 1.5:
                    warnings.append(
                        f"列 `{name}` 偏度={skew}（显著偏态），建议报告中位数+IQR，绘图考虑箱线/小提琴叠加散点或对数坐标轴。"
                    )
                if outliers > 0:
                    warnings.append(
                        f"列 `{name}` 检测到 {outliers} 个 IQR 潜在异常值，请在误差/异常分析中核查实验记录，切勿无理由静默剔除。"
                    )
                if sorted_v[0] > 0 and sorted_v[-1] / sorted_v[0] >= 100:
                    warnings.append(f"列 `{name}` 跨越两个以上数量级，建议考虑对数坐标轴（log scale）。")
            columns_summary.append(entry)
        else:
            inferred = "empty" if not non_empty else "categorical"
            counts = Counter(str(v).strip() for v in non_empty)
            top_vals = dict(counts.most_common(12))
            if inferred == "categorical" and 2 <= distinct_count <= 15:
                categorical_cols.append(name)
            columns_summary.append(
                {
                    "name": name,
                    "inferred_type": inferred,
                    "non_null": len(non_empty),
                    "missing_rate": missing_rate,
                    "unique_values": distinct_count,
                    "top_counts": top_vals,
                }
            )

    # Group sample-size analysis (explicit group_by or first reasonable categorical column)
    active_group = group_by if (group_by and group_by in col_raw_values) else (categorical_cols[0] if categorical_cols else None)
    group_counts: dict[str, int] = {}
    small_sample_groups: list[str] = []
    if active_group:
        c = Counter(str(v).strip() for v in col_raw_values[active_group] if v is not None and str(v).strip() != "")
        group_counts = dict(c.most_common(20))
        small_sample_groups = [g for g, cnt in group_counts.items() if cnt < 10]
        if small_sample_groups:
            warnings.append(
                f"小样本拦截（P1）：按 `{active_group}` 分组后存在 n<10 的组（{', '.join(f'{g}: n={group_counts[g]}' for g in small_sample_groups[:6])}），严禁仅画均值柱状图，请改用 stripplot / 点图直接展示全部数据点。"
            )
        if len(group_counts) > 12:
            warnings.append(
                f"分组 `{active_group}` 共有 {len(group_counts)} 个类别（>12），建议拆分多子图或按主要维度筛选，避免单图拥挤。"
            )
    elif n_rows < 10:
        warnings.append(
            f"整体样本量较小（n={n_rows} < 10），建议直接展示原始数据点（散点/点图）并在图注写明样本量 n 与独立实验单元定义。"
        )

    # Chart-selection recommendations grounded in data shape
    recommendations: list[dict[str, Any]] = []
    if active_group and numeric_cols:
        if small_sample_groups:
            recommendations.append(
                {
                    "recommended": "Stripplot / 点图 + 均值/中位数横线",
                    "alternatives": ["配对连线点图（如为同一样本前后测）"],
                    "avoid": ["均值柱状图（n<10 掩盖分布）", "3D 柱状图", "饼图"],
                    "reason": f"分类变量 `{active_group}` 搭配连续变量 `{numeric_cols[0]}` 且每组样本量 n<10，直接列点最透明可信。",
                }
            )
        else:
            recommendations.append(
                {
                    "recommended": "箱线图 / 小提琴图 + stripplot 原始散点叠加",
                    "alternatives": ["误差棒点图（须标注 SD / SEM / 95% CI 与 n）"],
                    "avoid": ["仅画均值柱状图（隐瞒分布形态）", "分类 X 轴强行连折线"],
                    "reason": f"分类变量 `{active_group}` 搭配连续变量 `{numeric_cols[0]}` 且每组 n≥10，叠加原始点可兼顾统计摘要与分布真相。",
                }
            )
    elif len(numeric_cols) >= 2:
        recommendations.append(
            {
                "recommended": "散点图 + 拟合回归曲线（附方程、R² 与 95% 置信带）",
                "alternatives": ["有序自变量折线图 + 误差带（仅当 X 为时间/剂量等连续有序变量）", "相关性热力图（viridis / RdBu_r，>3 连续变量）"],
                "avoid": ["双 Y 轴展示无关变量", "rainbow / jet 色图"],
                "reason": f"检测到 {len(numeric_cols)} 个连续数值列（如 `{numeric_cols[0]}` 与 `{numeric_cols[1]}`），适合展示函数关系、拟合残差或相关性。",
            }
        )
    elif len(numeric_cols) == 1:
        recommendations.append(
            {
                "recommended": "直方图 + KDE 密度曲线（或箱线图 + 散点）",
                "alternatives": ["Q-Q 正态性检验图"],
                "avoid": ["饼图"],
                "reason": f"单连续变量 `{numeric_cols[0]}` 重点展示分布形态、中心趋势与离散程度。",
            }
        )
    elif categorical_cols:
        recommendations.append(
            {
                "recommended": "按频次降序排列的横向柱状图（Y/X 轴从 0 起）",
                "alternatives": ["分组堆叠柱状图"],
                "avoid": ["饼图 / 3D 饼图"],
                "reason": "分类计数/占比对比用横向有序柱状图读数准确度远高于饼图。",
            }
        )

    palette_recommendations: list[dict[str, Any]] = [
        {
            "key": "okabe_ito",
            "label": "Okabe-Ito 经典色盲友好配色（默认推荐）",
            "best_for": "通用实验报告、理工科对比曲线与多分组散点",
            "preview_hex": ["#0072B2", "#E69F00", "#009E73", "#CC79A7"],
        },
        {
            "key": "nature_npg",
            "label": "Nature NPG 顶刊冷暖对比配色",
            "best_for": "生命/化学/材料/交叉学科高区分度多面板图",
            "preview_hex": ["#E64B35", "#4DBBD5", "#00A087", "#3C5488"],
        },
        {
            "key": "academic_blue_violet",
            "label": "冰川蓝紫清雅配色",
            "best_for": "计算机/软件工程课设图表、现代风答辩 PPT 配图",
            "preview_hex": ["#3B82F6", "#7C3AED", "#EC4899", "#14B8A6"],
        },
        {
            "key": "muted_morandi",
            "label": "低饱和科研莫兰迪配色",
            "best_for": "经管社科实证图、中文核心期刊克制排版",
            "preview_hex": ["#4E79A7", "#F28E2B", "#59A14F", "#B07AA1"],
        },
        {
            "key": "grayscale_print",
            "label": "黑白打印高对比配色（叠加线型/标记）",
            "best_for": "需黑白纸质打印提交的实验报告或传统课程论文",
            "preview_hex": ["#111111", "#525252", "#878787", "#BDBDBD"],
        },
    ]

    if truncated:
        warnings.insert(
            0,
            f"抽样截断提示（D8）：文件 `{resolved.name}` 共有 {total_rows} 行，本次剖析仅读取前 {n_rows} 行（calculation_scope='sampled'），"
            "正文与图表绝不可将其描述为全量统计；如需全量分析请在 python_sandbox 中分块处理。",
        )

    return {
        "ok": True,
        "file_name": resolved.name,
        "sha256": file_sha256,
        "actual_sheet_name": actual_sheet_name,
        "available_sheets": available_sheets,
        "row_count": n_rows,
        "total_rows": total_rows,
        "processed_rows": n_rows,
        "column_count": n_cols,
        "truncated": truncated,
        "is_truncated": truncated,
        "calculation_scope": calculation_scope,
        "range_sig": range_sig,
        "numeric_columns": numeric_cols,
        "categorical_columns": categorical_cols,
        "group_column": active_group,
        "group_sample_sizes": group_counts,
        "columns": columns_summary,
        "warnings": warnings,
        "chart_recommendations": recommendations,
        "palette_recommendations": palette_recommendations,
        "plotting_reminder": (
            "调用 python_sandbox 正式绘图前，若用户未事先同时指定图型、视觉风格与配色，请先在回复中输出 ` ```visual-picker ` JSON 交互选项卡块"
            "（内含基于数据剖析的 ai_recommendation 智能推荐与理由、推荐/备选 chart_types、styles 如 course/zh_core/nature/science/ieee/elsevier 与配色 palettes 如 okabe_ito/nature_npg/academic_blue_violet/muted_morandi/science_aaas/grayscale_print），"
            "前端会自动渲染为带高清例图与全部 16 类图型/12 种风格/14 套色板预览的选项卡供用户自由搭配（API 模式可同时配合 confirm_step）；"
            "用户确认后再执行 `import cpw_plot_style as cps; cps.setup_academic_style(lang='zh', journal='<所选style>', palette='<所选palette>')` 并调用 `cps.audit_figure(fig)` 自检。"
        ),
    }
