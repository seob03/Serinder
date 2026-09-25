"""v4 공유 계약.

자연어 모델은 이 모듈의 제한된 의미 값만 제안한다. 워크플로우, API 인자,
승인 상태와 백엔드 식별자는 그래프와 executor가 소유한다.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, TypeAlias, Union
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    TypeAdapter,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DefaultValue(StrictModel):
    field: StrictStr = Field(min_length=1)
    value: Union[StrictStr, StrictInt, StrictBool]


class Deadline(StrictModel):
    value: StrictStr = Field(min_length=1)
    source: Literal["user", "academic_notice", "conversation"]
    evidence_ref: StrictStr | None = None


class UnscheduledTiming(StrictModel):
    kind: Literal["unscheduled"]


class DatedTiming(StrictModel):
    kind: Literal["dated"]
    date: StrictStr | None = None
    end_date: StrictStr | None = None


class ScheduledTiming(StrictModel):
    kind: Literal["scheduled"]
    date: StrictStr | None = None
    start: StrictStr | None = None
    duration_minutes: StrictInt | None = Field(default=None, ge=30, le=1440)


TimingValue: TypeAlias = Annotated[
    Union[UnscheduledTiming, DatedTiming, ScheduledTiming],
    Field(discriminator="kind"),
]
Timing = TypeAdapter(TimingValue)


class ListTodosInputs(StrictModel):
    period: StrictStr | None = None
    completion_filter: Literal[
        "incomplete_only", "completed_only", "all"
    ] = Field(
        default="incomplete_only",
        description=(
            "incomplete_only는 미완료만, completed_only는 완료만, all은 모두 조회"
        ),
    )
    course_query: StrictStr | None = None
    title_query: StrictStr | None = None
    include_undated: StrictBool = True


class ListScheduleInputs(StrictModel):
    period: StrictStr | None = None
    course_query: StrictStr | None = None


class ListNoticesInputs(StrictModel):
    period: StrictStr | None = None
    course_query: StrictStr | None = None


class SearchNoticesInputs(StrictModel):
    query: StrictStr | None = None
    period: StrictStr | None = None
    course_query: StrictStr | None = None


class CreateTodoInputs(StrictModel):
    title: StrictStr | None = None
    subject: StrictStr | None = None
    timing: TimingValue = Field(default_factory=lambda: UnscheduledTiming(kind="unscheduled"))
    deadline: Deadline | None = None


class UpdateTodoInputs(StrictModel):
    target_query: StrictStr | None = None
    title: StrictStr | None = None
    subject: StrictStr | None = None
    date: StrictStr | None = None
    date_role: Literal["deadline", "placement"] | None = None
    completed: StrictBool | None = None


class DeleteTodoInputs(StrictModel):
    target_query: StrictStr | None = None


class CreateTodosFromNoticesInputs(StrictModel):
    course_query: StrictStr | None = None
    notice_query: StrictStr | None = None
    period: StrictStr | None = None
    requested_title: StrictStr | None = None


class SetScheduleInputs(StrictModel):
    target_query: StrictStr | None = None
    date: StrictStr | None = None
    start: StrictStr | None = None
    duration_minutes: StrictInt | None = Field(default=None, ge=30, le=1440)


class MoveScheduleInputs(SetScheduleInputs):
    pass


class ResizeScheduleInputs(StrictModel):
    target_query: StrictStr | None = None
    duration_minutes: StrictInt | None = Field(default=None, ge=30, le=1440)


class ClearScheduleInputs(StrictModel):
    target_query: StrictStr | None = None
    mode: Literal["time_only", "move_to_library"] | None = None


class CompoundInputs(StrictModel):
    summary: StrictStr = Field(min_length=1)


class UnsupportedInputs(StrictModel):
    reason: StrictStr = Field(min_length=1)


class RequestBase(StrictModel):
    request_id: StrictStr = Field(default_factory=lambda: str(uuid4()), min_length=1)
    revision: StrictInt = Field(default=1, ge=1)
    status: Literal["draft", "needs_input", "ready", "unsupported", "cancelled"] = "draft"
    defaults: list[DefaultValue] = Field(default_factory=list)
    timezone: StrictStr = "Asia/Seoul"
    reference_now: datetime | None = None


class ListTodosRequest(RequestBase):
    kind: Literal["list_todos"]
    inputs: ListTodosInputs


class ListScheduleRequest(RequestBase):
    kind: Literal["list_schedule"]
    inputs: ListScheduleInputs


class ListNoticesRequest(RequestBase):
    kind: Literal["list_notices"]
    inputs: ListNoticesInputs


class SearchNoticesRequest(RequestBase):
    kind: Literal["search_notices"]
    inputs: SearchNoticesInputs


class CreateTodoRequest(RequestBase):
    kind: Literal["create_todo"]
    inputs: CreateTodoInputs


class UpdateTodoRequest(RequestBase):
    kind: Literal["update_todo"]
    inputs: UpdateTodoInputs


class DeleteTodoRequest(RequestBase):
    kind: Literal["delete_todo"]
    inputs: DeleteTodoInputs


class CreateTodosFromNoticesRequest(RequestBase):
    kind: Literal["create_todos_from_notices"]
    inputs: CreateTodosFromNoticesInputs


class SetScheduleRequest(RequestBase):
    kind: Literal["set_schedule"]
    inputs: SetScheduleInputs


class MoveScheduleRequest(RequestBase):
    kind: Literal["move_schedule"]
    inputs: MoveScheduleInputs


class ResizeScheduleRequest(RequestBase):
    kind: Literal["resize_schedule"]
    inputs: ResizeScheduleInputs


class ClearScheduleRequest(RequestBase):
    kind: Literal["clear_schedule"]
    inputs: ClearScheduleInputs


class CompoundRequest(RequestBase):
    kind: Literal["compound"]
    inputs: CompoundInputs


class UnsupportedRequest(RequestBase):
    kind: Literal["unsupported"]
    inputs: UnsupportedInputs
    status: Literal["unsupported"] = "unsupported"


Request: TypeAlias = Annotated[
    Union[
        ListTodosRequest,
        ListScheduleRequest,
        ListNoticesRequest,
        SearchNoticesRequest,
        CreateTodoRequest,
        UpdateTodoRequest,
        DeleteTodoRequest,
        CreateTodosFromNoticesRequest,
        SetScheduleRequest,
        MoveScheduleRequest,
        ResizeScheduleRequest,
        ClearScheduleRequest,
        CompoundRequest,
        UnsupportedRequest,
    ],
    Field(discriminator="kind"),
]
REQUEST_ADAPTER = TypeAdapter(Request)

SCHEDULE_CHANGE_REQUEST_TYPES = (
    SetScheduleRequest,
    MoveScheduleRequest,
    ResizeScheduleRequest,
    ClearScheduleRequest,
)
TARGETED_TODO_CHANGE_REQUEST_TYPES = (
    UpdateTodoRequest,
    DeleteTodoRequest,
    *SCHEDULE_CHANGE_REQUEST_TYPES,
)
CONNECTED_CHANGE_REQUEST_TYPES = (
    CreateTodoRequest,
    *TARGETED_TODO_CHANGE_REQUEST_TYPES,
)


class RequestOutput(StrictModel):
    """OpenAI function schema가 object root를 유지하도록 Request를 감싼다."""

    request: Request


class RouteDecision(StrictModel):
    route: Literal["fixed", "compose", "needs_input", "unsupported"]
    workflow_id: Literal[
        "list_todos",
        "list_schedule",
        "list_notices",
        "search_notices",
        "create_todo",
        "update_todo",
        "delete_todo",
        "create_todos_from_notices",
        "set_schedule",
        "move_schedule",
        "resize_schedule",
        "clear_schedule",
    ] | None = None
    missing_fields: list[StrictStr] = Field(default_factory=list)


__all__ = [
    "ClearScheduleRequest",
    "CONNECTED_CHANGE_REQUEST_TYPES",
    "CompoundRequest",
    "CreateTodoRequest",
    "CreateTodosFromNoticesRequest",
    "Deadline",
    "DeleteTodoRequest",
    "DatedTiming",
    "ListNoticesRequest",
    "ListScheduleRequest",
    "ListTodosRequest",
    "MoveScheduleRequest",
    "REQUEST_ADAPTER",
    "Request",
    "RequestOutput",
    "ResizeScheduleRequest",
    "RouteDecision",
    "SCHEDULE_CHANGE_REQUEST_TYPES",
    "ScheduledTiming",
    "SearchNoticesRequest",
    "SetScheduleRequest",
    "Timing",
    "TARGETED_TODO_CHANGE_REQUEST_TYPES",
    "UnscheduledTiming",
    "UnsupportedRequest",
    "UpdateTodoRequest",
]
