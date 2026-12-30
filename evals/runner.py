"""Evaluation suite runner supporting staged execution and JSON report output."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals.metrics import EvalRunRecord, aggregate_metrics


@dataclass(slots=True)
class EvalCaseSpec:
    case_id: str
    category: str  # normal | fault_recovery | academic_quality
    title: str
    runner: Callable[[Path], EvalRunRecord]


class EvalSuiteRunner:
    """Runs registered evaluation cases in isolated temp workspaces and builds reports."""

    def __init__(self, cases: list[EvalCaseSpec] | None = None) -> None:
        self.cases: list[EvalCaseSpec] = list(cases or [])

    def register(self, spec: EvalCaseSpec) -> None:
        self.cases.append(spec)

    def run_all(self, workdir: Path, *, tag: str = "current") -> dict[str, Any]:
        workdir.mkdir(parents=True, exist_ok=True)
        records: list[EvalRunRecord] = []
        case_rows: list[dict[str, Any]] = []
        for idx, spec in enumerate(self.cases, start=1):
            case_dir = workdir / f"{idx:02d}_{spec.case_id}"
            case_dir.mkdir(parents=True, exist_ok=True)
            t0 = time.perf_counter()
            try:
                rec = spec.runner(case_dir)
                if rec.latency_ms <= 0:
                    rec.latency_ms = (time.perf_counter() - t0) * 1000.0
            except Exception as exc:
                rec = EvalRunRecord(
                    case_id=spec.case_id,
                    category=spec.category,
                    passed=False,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    notes=f"Exception: {exc}",
                )
            records.append(rec)
            case_rows.append(
                {
                    "case_id": rec.case_id,
                    "category": rec.category,
                    "title": spec.title,
                    "passed": rec.passed,
                    "latency_ms": round(rec.latency_ms, 2),
                    "notes": rec.notes,
                }
            )

        summary = aggregate_metrics(records)
        return {
            "tag": tag,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "cases": case_rows,
        }

    def save_report(self, report: dict[str, Any], out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return out_path
