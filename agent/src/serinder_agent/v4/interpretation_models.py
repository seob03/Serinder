"""모델 출력 전용 계약: 실행 Request의 서버 소유 필드는 포함하지 않는다."""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias, Union

from pydantic import Field, StrictStr

from .models import (
    ClearScheduleInputs, CreateTodoInputs, CreateTodosFromNoticesInputs,
    DeleteTodoInputs, ListNoticesInputs, ListScheduleInputs, ListTodosInputs,
    MoveScheduleInputs, ResizeScheduleInputs, SearchNoticesInputs,
    SetScheduleInputs, StrictModel, UpdateTodoInputs,
)


class ListTodosDraft(StrictModel):
    kind: Literal["list_todos"]
    inputs: ListTodosInputs


class ListScheduleDraft(StrictModel):
    kind: Literal["list_schedule"]
    inputs: ListScheduleInputs


class ListNoticesDraft(StrictModel):
    kind: Literal["list_notices"]
    inputs: ListNoticesInputs


class SearchNoticesDraft(StrictModel):
    kind: Literal["search_notices"]
    inputs: SearchNoticesInputs


class CreateTodoDraft(StrictModel):
    kind: Literal["create_todo"]
    inputs: CreateTodoInputs


class UpdateTodoDraft(StrictModel):
    kind: Literal["update_todo"]
    inputs: UpdateTodoInputs


class DeleteTodoDraft(StrictModel):
    kind: Literal["delete_todo"]
    inputs: DeleteTodoInputs


class CreateTodosFromNoticesDraft(StrictModel):
    kind: Literal["create_todos_from_notices"]
    inputs: CreateTodosFromNoticesInputs


class SetScheduleDraft(StrictModel):
    kind: Literal["set_schedule"]
    inputs: SetScheduleInputs


class MoveScheduleDraft(StrictModel):
    kind: Literal["move_schedule"]
    inputs: MoveScheduleInputs


class ResizeScheduleDraft(StrictModel):
    kind: Literal["resize_schedule"]
    inputs: ResizeScheduleInputs


class ClearScheduleDraft(StrictModel):
    kind: Literal["clear_schedule"]
    inputs: ClearScheduleInputs


AtomicRequest: TypeAlias = Annotated[
    Union[
        ListTodosDraft, ListScheduleDraft, ListNoticesDraft, SearchNoticesDraft,
        CreateTodoDraft, UpdateTodoDraft, DeleteTodoDraft,
        CreateTodosFromNoticesDraft, SetScheduleDraft, MoveScheduleDraft,
        ResizeScheduleDraft, ClearScheduleDraft,
    ],
    Field(discriminator="kind"),
]


class ResolvedInterpretation(StrictModel):
    status: Literal["resolved"]
    operations: list[AtomicRequest] = Field(min_length=1, max_length=8)


class ClarificationNeeded(StrictModel):
    status: Literal["needs_clarification"]
    reason: Literal["ambiguous_intent", "unresolved_reference"]
    question: StrictStr = Field(min_length=1, max_length=300)


class UnsupportedInterpretation(StrictModel):
    status: Literal["unsupported"]
    category: Literal["out_of_scope", "unsupported_capability"]
    request_excerpt: StrictStr = Field(min_length=1, max_length=300)


class PartiallySupportedInterpretation(StrictModel):
    status: Literal["partially_supported"]
    supported_operations: list[AtomicRequest] = Field(min_length=1, max_length=8)
    unsupported_parts: list[UnsupportedInterpretation] = Field(min_length=1, max_length=8)


Interpretation: TypeAlias = Annotated[
    Union[
        ResolvedInterpretation, ClarificationNeeded,
        UnsupportedInterpretation, PartiallySupportedInterpretation,
    ],
    Field(discriminator="status"),
]


class InterpretationOutput(StrictModel):
    interpretation: Interpretation


__all__ = [
    "AtomicRequest", "ClarificationNeeded", "Interpretation", "InterpretationOutput",
    "PartiallySupportedInterpretation", "ResolvedInterpretation", "UnsupportedInterpretation",
]
