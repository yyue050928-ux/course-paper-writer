"""Async approval registry for suspending and resuming SSE agent turns on user confirmation."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any, Literal

PendingKind = Literal["tool_approve", "confirm_step"]


@dataclass(slots=True)
class PendingRequest:
    request_id: str
    user_id: str
    session_id: str
    kind: PendingKind
    future: asyncio.Future[dict[str, Any]]


class ApprovalRegistry:
    """In-memory coordinator matching interactive UI approval clicks to suspended agent coroutines."""

    def __init__(self, timeout_sec: float = 300.0) -> None:
        self.timeout_sec = timeout_sec
        self._pending: dict[str, PendingRequest] = {}

    def create(self, *, user_id: str, session_id: str, kind: PendingKind) -> PendingRequest:
        loop = asyncio.get_running_loop()
        req = PendingRequest(
            request_id=uuid.uuid4().hex[:14],
            user_id=user_id,
            session_id=session_id,
            kind=kind,
            future=loop.create_future(),
        )
        self._pending[req.request_id] = req
        return req

    async def wait(self, req: PendingRequest) -> dict[str, Any]:
        try:
            return await asyncio.wait_for(req.future, timeout=self.timeout_sec)
        finally:
            self._pending.pop(req.request_id, None)

    def resolve(self, request_id: str, *, user_id: str, payload: dict[str, Any]) -> bool:
        req = self._pending.get(request_id)
        if req is None or req.user_id != user_id:
            return False
        if not req.future.done():
            req.future.set_result(payload)
        self._pending.pop(request_id, None)
        return True

    def cancel_session(self, session_id: str) -> None:
        to_remove = [rid for rid, req in self._pending.items() if req.session_id == session_id]
        for rid in to_remove:
            req = self._pending.pop(rid, None)
            if req and not req.future.done():
                req.future.cancel()
