"""해석 결과를 검증된 단일 v4 workflow 입구에 연결한다."""

from __future__ import annotations

from typing import Any, Literal
from uuid import uuid4

from pydantic import StrictStr

from .interpretation_models import (
    AtomicRequest, ClarificationNeeded, Interpretation,
    PartiallySupportedInterpretation, ResolvedInterpretation,
    UnsupportedInterpretation,
)
from .models import REQUEST_ADAPTER, Request, StrictModel
from .registry import WORKFLOWS


# 등록된 타입과 실제 gather/prepare 경로는 다를 수 있다.
CONNECTED_KINDS = frozenset({
    "list_todos", "list_schedule", "list_notices", "search_notices",
    "create_todo", "update_todo", "delete_todo", "set_schedule",
    "move_schedule", "resize_schedule", "clear_schedule",
})


class InterpretationDecision(StrictModel):
    action: Literal["dispatch_single", "clarify", "confirm_scope", "reject"]
    reason: StrictStr | None = None
    operation: AtomicRequest | None = None


def decide_interpretation(interpretation: Interpretation) -> InterpretationDecision:
    if isinstance(interpretation, ClarificationNeeded):
        return InterpretationDecision(action="clarify", reason=interpretation.reason)
    if isinstance(interpretation, UnsupportedInterpretation):
        return InterpretationDecision(action="reject", reason=interpretation.category)
    if isinstance(interpretation, PartiallySupportedInterpretation):
        if not all(_connected(item.kind) for item in interpretation.supported_operations):
            return InterpretationDecision(action="reject", reason="UNCONNECTED_CAPABILITY")
        return InterpretationDecision(action="confirm_scope")
    if isinstance(interpretation, ResolvedInterpretation):
        if len(interpretation.operations) != 1:
            return InterpretationDecision(action="reject", reason="COMPOSITION_NOT_ENABLED")
        operation = interpretation.operations[0]
        if not _connected(operation.kind):
            return InterpretationDecision(action="reject", reason="UNCONNECTED_CAPABILITY")
        return InterpretationDecision(action="dispatch_single", operation=operation)
    raise TypeError("unrecognized interpretation")


def _connected(kind: str) -> bool:
    return kind in WORKFLOWS and kind in CONNECTED_KINDS


def to_legacy_request(operation: AtomicRequest, context: dict[str, Any]) -> Request:
    payload = operation.model_dump(mode="python")
    payload.update({
        "request_id": str(uuid4()), "revision": 1, "status": "draft",
        "timezone": context["timezone"], "reference_now": context["reference_now"],
    })
    return REQUEST_ADAPTER.validate_python(payload)


__all__ = ["InterpretationDecision", "decide_interpretation", "to_legacy_request"]
