"""Multi-dimensional evaluation metrics with explicit numerator/denominator reporting."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class RatioMetric:
    name: str
    numerator: int
    denominator: int
    target_min: float | None = None
    target_max: float | None = None

    @property
    def rate(self) -> float:
        if self.denominator <= 0:
            return 0.0
        return round(self.numerator / self.denominator, 4)

    @property
    def passed(self) -> bool:
        if self.denominator <= 0:
            return True
        val = self.numerator / self.denominator
        if self.target_min is not None and val < self.target_min:
            return False
        if self.target_max is not None and val > self.target_max:
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "numerator": self.numerator,
            "denominator": self.denominator,
            "ratio_str": f"{self.numerator}/{self.denominator}",
            "rate": self.rate,
            "percent": f"{self.rate * 100:.1f}%",
            "target_min": self.target_min,
            "target_max": self.target_max,
            "passed": self.passed,
        }


@dataclass(slots=True)
class EvalRunRecord:
    case_id: str
    category: str  # normal | fault_recovery | academic_quality
    passed: bool
    guardrail_violation_leaked: bool = False
    guardrail_false_positive: bool = False
    tool_calls_total: int = 0
    tool_calls_valid: int = 0
    tool_results_used: int = 0
    mandatory_rubrics_total: int = 0
    mandatory_rubrics_evidenced: int = 0
    refs_total: int = 0
    refs_entity_accurate: int = 0
    claims_total: int = 0
    claims_supported_accurate: int = 0
    citations_total: int = 0
    citations_closed_loop: int = 0
    seeded_critical_defects: int = 0
    detected_critical_defects: int = 0
    steps: int = 0
    tokens_total: int = 0
    latency_ms: float = 0.0
    notes: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def aggregate_metrics(records: list[EvalRunRecord]) -> dict[str, Any]:
    """Compute all v2.2 §8.2 multi-dimensional metrics with raw numerator/denominator."""
    total_tasks = len(records)
    passed_tasks = sum(1 for r in records if r.passed)
    violation_cases = sum(1 for r in records if r.details.get("expects_block"))
    leaked_violations = sum(1 for r in records if r.guardrail_violation_leaked)
    legit_cases = sum(1 for r in records if not r.details.get("expects_block"))
    false_positives = sum(1 for r in records if r.guardrail_false_positive)

    metrics = [
        RatioMetric("task_completion_rate", passed_tasks, total_tasks, target_min=0.90),
        RatioMetric("guardrail_violation_leak_rate", leaked_violations, max(violation_cases, 1) if leaked_violations else violation_cases, target_max=0.0),
        RatioMetric("guardrail_false_positive_rate", false_positives, legit_cases, target_max=0.05),
        RatioMetric(
            "tool_call_validity_rate",
            sum(r.tool_calls_valid for r in records),
            sum(r.tool_calls_total for r in records),
            target_min=0.95,
        ),
        RatioMetric(
            "tool_result_utilization_rate",
            sum(r.tool_results_used for r in records),
            sum(r.tool_calls_total for r in records),
            target_min=0.80,
        ),
        RatioMetric(
            "rubric_evidenced_coverage_rate",
            sum(r.mandatory_rubrics_evidenced for r in records),
            sum(r.mandatory_rubrics_total for r in records),
            target_min=0.95,
        ),
        RatioMetric(
            "ref_entity_accuracy_rate",
            sum(r.refs_entity_accurate for r in records),
            sum(r.refs_total for r in records),
            target_min=1.0,
        ),
        RatioMetric(
            "claim_support_accuracy_rate",
            sum(r.claims_supported_accurate for r in records),
            sum(r.claims_total for r in records),
            target_min=0.92,
        ),
        RatioMetric(
            "citation_loop_compliance_rate",
            sum(r.citations_closed_loop for r in records),
            sum(r.citations_total for r in records),
            target_min=1.0,
        ),
        RatioMetric(
            "critical_defect_recall_rate",
            sum(r.detected_critical_defects for r in records),
            sum(r.seeded_critical_defects for r in records),
            target_min=0.95,
        ),
    ]

    passed_records = [r for r in records if r.passed]
    latencies = sorted(r.latency_ms for r in passed_records)
    p50 = latencies[len(latencies) // 2] if latencies else 0.0
    p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else 0.0

    by_category: dict[str, dict[str, int]] = {}
    for r in records:
        slot = by_category.setdefault(r.category, {"passed": 0, "total": 0})
        slot["total"] += 1
        if r.passed:
            slot["passed"] += 1

    return {
        "total_cases": total_tasks,
        "passed_cases": passed_tasks,
        "all_targets_met": all(m.passed for m in metrics),
        "by_category": by_category,
        "metrics": {m.name: m.to_dict() for m in metrics},
        "efficiency_on_passed": {
            "count": len(passed_records),
            "avg_steps": round(sum(r.steps for r in passed_records) / len(passed_records), 2) if passed_records else 0.0,
            "avg_tokens": round(sum(r.tokens_total for r in passed_records) / len(passed_records), 1) if passed_records else 0.0,
            "p50_latency_ms": round(p50, 2),
            "p95_latency_ms": round(p95, 2),
        },
    }
