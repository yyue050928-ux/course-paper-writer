"""Persistent + async approval registry for suspending/resuming SSE turns and surviving restarts (v2.2 §3)."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from course_paper_writer.session_runtime import SessionRuntimeStore

PendingKind = Literal["tool_approve", "confirm_step", "batch_tool_approve", "guardrail_waiver"]


@dataclass(slots=True)
class PendingRequest:
    request_id: str
    user_id: str
    session_id: str
    kind: PendingKind
    future: asyncio.Future[dict[str, Any]]
    tool_name: str = ""
    args: dict[str, Any] = field(default_factory=dict)


class ApprovalRegistry:
    """Coordinator matching interactive UI approval clicks to suspended coroutines, backed by SQLite `approval_requests`."""

    def __init__(self, timeout_sec: float = 300.0, *, db_path: Path | None = None) -> None:
        self.timeout_sec = timeout_sec
        self._pending: dict[str, PendingRequest] = {}
        self._store: SessionRuntimeStore | None = SessionRuntimeStore(db_path) if db_path is not None else None

    def create(
        self,
        *,
        user_id: str,
        session_id: str,
        kind: PendingKind,
        run_id: str = "",
        tool_name: str = "",
        args: dict[str, Any] | None = None,
        approved_scope: dict[str, Any] | None = None,
    ) -> PendingRequest:
        loop = asyncio.get_running_loop()
        req = PendingRequest(
            request_id=uuid.uuid4().hex[:14],
            user_id=user_id,
            session_id=session_id,
            kind=kind,
            future=loop.create_future(),
            tool_name=tool_name,
            args=dict(args or {}),
        )
        self._pending[req.request_id] = req
        if self._store is not None:
            self._store.create_approval_request(
                request_id=req.request_id,
                run_id=run_id,
                session_id=session_id,
                user_id=user_id,
                kind=kind,
                tool_name=tool_name,
                args=args,
                approved_scope=approved_scope,
                ttl_sec=max(self.timeout_sec, 3600.0),
            )
        return req

    async def wait(self, req: PendingRequest) -> dict[str, Any]:
        try:
            return await asyncio.wait_for(req.future, timeout=self.timeout_sec)
        except asyncio.TimeoutError:
            if self._store is not None:
                self._store.resolve_approval_request(
                    req.request_id,
                    user_id=req.user_id,
                    status="expired",
                    decision_payload={"reason": "timeout"},
                )
            raise
        finally:
            self._pending.pop(req.request_id, None)

    def resolve(self, request_id: str, *, user_id: str, payload: dict[str, Any]) -> bool:
        req = self._pending.get(request_id)
        decision = str(payload.get("decision") or "")
        confirmed = payload.get("confirmed")
        db_status: Literal["approved", "rejected"] = (
            "rejected" if (decision == "reject" or confirmed is False) else "approved"
        )
        if req is not None:
            if req.user_id != user_id:
                return False
            if self._store is not None:
                self._store.resolve_approval_request(
                    request_id,
                    user_id=user_id,
                    status=db_status,
                    decision_payload=payload,
                )
            if not req.future.done():
                req.future.set_result(payload)
            self._pending.pop(request_id, None)
            return True

        # Fallback: resolve a persisted approval that survived a backend restart
        if self._store is not None:
            return self._store.resolve_approval_request(
                request_id,
                user_id=user_id,
                status=db_status,
                decision_payload=payload,
            )
        return False

    def list_pending(self, session_id: str, *, user_id: str | None = None) -> list[dict[str, Any]]:
        if self._store is not None:
            return self._store.list_pending_approvals(session_id, user_id=user_id)
        return [
            {
                "request_id": r.request_id,
                "session_id": r.session_id,
                "user_id": r.user_id,
                "kind": r.kind,
                "tool_name": r.tool_name,
                "args": r.args,
                "status": "pending",
            }
            for r in self._pending.values()
            if r.session_id == session_id and (user_id is None or r.user_id == user_id)
        ]

    def cancel_session(self, session_id: str) -> None:
        to_remove = [rid for rid, req in self._pending.items() if req.session_id == session_id]
        for rid in to_remove:
            req = self._pending.pop(rid, None)
            if req and not req.future.done():
                req.future.cancel()
        if self._store is not None:
            self._store.cancel_session_approvals(session_id)
