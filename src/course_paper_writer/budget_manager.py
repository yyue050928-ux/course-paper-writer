"""Global multi-role Budget Manager (tokens, wall-clock, steps, network, subagent depth/concurrency) (v2.2 §6.3)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


class BudgetExceededError(RuntimeError):
    """Raised when a hard global execution budget is exhausted."""

    def __init__(self, reason: str, *, dimension: str, snapshot: dict[str, Any]) -> None:
        super().__init__(reason)
        self.dimension = dimension
        self.snapshot = snapshot


@dataclass(slots=True)
class BudgetManager:
    max_total_tokens: int = 200_000
    max_wall_clock_sec: float = 600.0
    max_tool_steps: int = 30
    max_network_calls: int = 25
    max_subagent_concurrency: int = 3
    max_subagent_depth: int = 1
    max_cost_usd: float | None = None

    # Consumed counters (serializable across pause/resume)
    tokens_by_role: dict[str, int] = field(
        default_factory=lambda: {"main": 0, "compaction": 0, "reviewer": 0, "subagent": 0}
    )
    tool_steps_used: int = 0
    network_calls_used: int = 0
    elapsed_before_resume_sec: float = 0.0
    cost_usd_used: float = 0.0
    _started_at: float = field(default_factory=time.monotonic, repr=False)

    @property
    def total_tokens_used(self) -> int:
        return sum(self.tokens_by_role.values())

    @property
    def wall_clock_sec(self) -> float:
        return self.elapsed_before_resume_sec + max(0.0, time.monotonic() - self._started_at)

    def charge_tokens(self, role: str, tokens: int, *, cost_usd: float = 0.0) -> None:
        bucket = role if role in self.tokens_by_role else "main"
        self.tokens_by_role[bucket] += max(0, int(tokens))
        self.cost_usd_used += max(0.0, float(cost_usd))
        self.assert_within_budget()

    def charge_tool_step(self, *, network: bool = False) -> None:
        self.tool_steps_used += 1
        if network:
            self.network_calls_used += 1
        self.assert_within_budget()

    def check_subagent_spawn(self, *, active_count: int, depth: int) -> None:
        if depth > self.max_subagent_depth:
            raise BudgetExceededError(
                f"子代理嵌套深度超限（depth={depth} > max_depth={self.max_subagent_depth}）。",
                dimension="subagent_depth",
                snapshot=self.to_dict(),
            )
        if active_count >= self.max_subagent_concurrency:
            raise BudgetExceededError(
                f"子代理并发数超限（active={active_count} >= {self.max_subagent_concurrency}）。",
                dimension="subagent_concurrency",
                snapshot=self.to_dict(),
            )

    def assert_within_budget(self) -> None:
        if self.total_tokens_used > self.max_total_tokens:
            raise BudgetExceededError(
                f"全局 Token 预算耗尽（已用 {self.total_tokens_used} / 上限 {self.max_total_tokens}）。",
                dimension="tokens",
                snapshot=self.to_dict(),
            )
        if self.wall_clock_sec > self.max_wall_clock_sec:
            raise BudgetExceededError(
                f"全局运行时间预算耗尽（已用 {self.wall_clock_sec:.1f}s / 上限 {self.max_wall_clock_sec:.1f}s）。",
                dimension="wall_clock",
                snapshot=self.to_dict(),
            )
        if self.tool_steps_used > self.max_tool_steps:
            raise BudgetExceededError(
                f"全局工具调用步数耗尽（已用 {self.tool_steps_used} / 上限 {self.max_tool_steps}）。",
                dimension="tool_steps",
                snapshot=self.to_dict(),
            )
        if self.network_calls_used > self.max_network_calls:
            raise BudgetExceededError(
                f"外部网络请求次数耗尽（已用 {self.network_calls_used} / 上限 {self.max_network_calls}）。",
                dimension="network_calls",
                snapshot=self.to_dict(),
            )
        if self.max_cost_usd is not None and self.cost_usd_used > self.max_cost_usd:
            raise BudgetExceededError(
                f"费用预算耗尽（${self.cost_usd_used:.4f} / ${self.max_cost_usd:.4f}）。",
                dimension="cost_usd",
                snapshot=self.to_dict(),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_total_tokens": self.max_total_tokens,
            "max_wall_clock_sec": self.max_wall_clock_sec,
            "max_tool_steps": self.max_tool_steps,
            "max_network_calls": self.max_network_calls,
            "max_subagent_concurrency": self.max_subagent_concurrency,
            "max_subagent_depth": self.max_subagent_depth,
            "max_cost_usd": self.max_cost_usd,
            "tokens_by_role": dict(self.tokens_by_role),
            "total_tokens_used": self.total_tokens_used,
            "tool_steps_used": self.tool_steps_used,
            "network_calls_used": self.network_calls_used,
            "elapsed_sec": round(self.wall_clock_sec, 2),
            "cost_usd_used": round(self.cost_usd_used, 6),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BudgetManager":
        if not data:
            return cls()
        mgr = cls(
            max_total_tokens=int(data.get("max_total_tokens") or 200_000),
            max_wall_clock_sec=float(data.get("max_wall_clock_sec") or 600.0),
            max_tool_steps=int(data.get("max_tool_steps") or 30),
            max_network_calls=int(data.get("max_network_calls") or 25),
            max_subagent_concurrency=int(data.get("max_subagent_concurrency") or 3),
            max_subagent_depth=int(data.get("max_subagent_depth") or 1),
            max_cost_usd=data.get("max_cost_usd"),
            tokens_by_role=dict(data.get("tokens_by_role") or {"main": 0, "compaction": 0, "reviewer": 0, "subagent": 0}),
            tool_steps_used=int(data.get("tool_steps_used") or 0),
            network_calls_used=int(data.get("network_calls_used") or 0),
            elapsed_before_resume_sec=float(data.get("elapsed_sec") or 0.0),
            cost_usd_used=float(data.get("cost_usd_used") or 0.0),
        )
        return mgr
