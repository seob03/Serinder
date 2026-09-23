"""해석 결과를 검증된 단일 v4 workflow 입구에 연결한다."""

from __future__ import annotations

from typing import Any, Literal
from uuid import uuid4

from pydantic import StrictStr

from .interpretation_models import (
    AtomicRequest, ClarificationNeeded, Interpretation,
    MoveScheduleDraft,
    PartiallySupportedInterpretation, ResolvedInterpretation,
    SetScheduleDraft,
    UpdateTodoDraft,
    UnsupportedInterpretation,
)
from .models import REQUEST_ADAPTER, Request, StrictModel, UpdateTodoInputs
from .registry import WORKFLOWS


# 등록된 타입과 실제 gather/prepare 경로는 다를 수 있다.
CONNECTED_KINDS = frozenset(kind for kind, spec in WORKFLOWS.items() if spec.connected)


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
        operation = _single_semantic_operation(interpretation.operations)
        if operation is None:
            return InterpretationDecision(action="reject", reason="COMPOSITION_NOT_ENABLED")
        if not _connected(operation.kind):
            return InterpretationDecision(action="reject", reason="UNCONNECTED_CAPABILITY")
        return InterpretationDecision(action="dispatch_single", operation=operation)
    raise TypeError("unrecognized interpretation")


def _connected(kind: str) -> bool:
    return kind in WORKFLOWS and kind in CONNECTED_KINDS


def _single_semantic_operation(operations: list[AtomicRequest]) -> AtomicRequest | None:
    """Collapse one Todo edit that the model split into internal execution steps.

    General multi-goal composition stays disabled. The only accepted split is a
    property update plus a date-only timetable placement for the same Todo; the
    existing update workflow already owns both backend operations atomically.
    """

    if len(operations) == 1:
        return operations[0]
    if len(operations) != 2:
        return None

    update = next((item for item in operations if isinstance(item, UpdateTodoDraft)), None)
    placement = next((
        item for item in operations
        if isinstance(item, (SetScheduleDraft, MoveScheduleDraft))
    ), None)
    if update is None or placement is None:
        return None

    update_target = (update.inputs.target_query or "").strip()
    placement_target = (placement.inputs.target_query or "").strip()
    if not update_target or update_target != placement_target:
        return None
    if update.inputs.date is not None or update.inputs.date_role is not None:
        return None
    if (
        placement.inputs.date is None
        or placement.inputs.start is not None
        or placement.inputs.duration_minutes is not None
    ):
        return None

    merged_inputs = UpdateTodoInputs.model_validate({
        **update.inputs.model_dump(mode="python"),
        "date": placement.inputs.date,
        "date_role": "placement",
    })
    return UpdateTodoDraft(kind="update_todo", inputs=merged_inputs)


def to_legacy_request(operation: AtomicRequest, context: dict[str, Any]) -> Request:
    payload = operation.model_dump(mode="python")
    payload.update({
        "request_id": str(uuid4()), "revision": 1, "status": "draft",
        "timezone": context["timezone"], "reference_now": context["reference_now"],
    })
    return REQUEST_ADAPTER.validate_python(payload)


__all__ = ["InterpretationDecision", "decide_interpretation", "to_legacy_request"]
