"""도구별 입력 계약과 안전성 검증.

LLM은 ``IntentPlan``을 제안할 뿐 실행 권한을 갖지 않는다. 이 모듈의 계약표가
도구·작업별 필수 필드를 확인하므로, 누락된 값은 HITL로 보내고 허용되지 않은
작업은 백엔드 호출 전에 차단한다.
"""

from dataclasses import dataclass
import re
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from .models import ToolCallSpec, ToolName, ToolOperation, ValidationResult


class ContractInputModel(BaseModel):
    """Graph v2 LLM 입력 계약의 공통 strict base."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    def __getitem__(self, key: str) -> Any:
        """기존 fixture의 dict-style 읽기를 typed 모델에서도 지원한다."""

        if key in type(self).model_fields:
            return getattr(self, key)
        return self.model_dump(mode="python", by_alias=True)[key]


class AcademicListInput(ContractInputModel):
    """전체 공지 목록 조회 입력."""

    date_from: StrictStr | None = Field(default=None, alias="dateFrom")
    date_to: StrictStr | None = Field(default=None, alias="dateTo")


class AcademicSearchInput(ContractInputModel):
    """공지 검색 입력."""

    query: StrictStr = Field(min_length=1, max_length=200)
    course_id: StrictStr | None = Field(default=None, alias="courseId")
    date_from: StrictStr | None = Field(default=None, alias="dateFrom")
    date_to: StrictStr | None = Field(default=None, alias="dateTo")
    top_k: StrictInt = Field(default=6, ge=1, le=20, alias="topK")


class AcademicDetailInput(ContractInputModel):
    """공지 상세 조회 입력. ID는 binding으로 나중에 공급될 수 있다."""

    notice_id: StrictStr | None = Field(default=None, alias="noticeId")
    external_id: StrictStr | None = Field(default=None, alias="externalId")


class CourseContextInput(ContractInputModel):
    """과목 context 조회 입력."""

    course_id: StrictStr | None = Field(default=None, alias="courseId")
    course_name: StrictStr | None = Field(default=None, alias="courseName")


class PlannerQueryInput(ContractInputModel):
    """시간표·Todo snapshot 조회 입력."""

    question: StrictStr = ""
    from_date: StrictStr | None = Field(
        default=None,
        alias="from",
        validation_alias=AliasChoices("from", "fromDate", "from_date"),
    )
    to_date: StrictStr | None = Field(
        default=None,
        alias="to",
        validation_alias=AliasChoices("to", "toDate", "to_date"),
    )
    include_completed: StrictBool = Field(default=True, alias="includeCompleted")
    course_ids: list[StrictStr] | None = Field(default=None, alias="courseIds")
    todo_query: StrictStr | None = Field(default=None, alias="todoQuery")


class DeadlineSummaryInput(ContractInputModel):
    """Planner snapshot의 마감 집계 입력."""

    planner_data: dict[str, Any] | None = Field(default=None, alias="plannerData")
    from_date: StrictStr | None = Field(
        default=None,
        alias="from",
        validation_alias=AliasChoices("from", "fromDate", "from_date"),
    )
    to_date: StrictStr | None = Field(
        default=None,
        alias="to",
        validation_alias=AliasChoices("to", "toDate", "to_date"),
    )
    include_completed: StrictBool = Field(default=True, alias="includeCompleted")


class ScheduleAnalysisInput(ContractInputModel):
    """Planner snapshot의 충돌·빈 시간 분석 입력."""

    planner_data: dict[str, Any] | None = Field(default=None, alias="plannerData")
    from_date: StrictStr | None = Field(
        default=None,
        alias="from",
        validation_alias=AliasChoices("from", "fromDate", "from_date"),
    )
    to_date: StrictStr | None = Field(
        default=None,
        alias="to",
        validation_alias=AliasChoices("to", "toDate", "to_date"),
    )
    working_hours: dict[str, StrictStr] | None = Field(default=None, alias="workingHours")
    min_slot_minutes: StrictInt = Field(default=30, ge=30, le=1440, alias="minSlotMinutes")


class SyncStatusInput(ContractInputModel):
    """공지 동기화 상태 조회 입력."""


class TodoResolveInput(ContractInputModel):
    """Todo 후보 검색 입력."""

    query: StrictStr | None = None
    target_query: StrictStr | None = Field(default=None, alias="targetQuery")
    title_hint: StrictStr | None = Field(default=None, alias="titleHint")
    subject_hint: StrictStr | None = Field(default=None, alias="subjectHint")
    date_hint: StrictStr | None = Field(default=None, alias="dateHint")
    folder_hint: StrictStr | None = Field(default=None, alias="folderHint")
    item_id: StrictStr | None = Field(default=None, alias="itemId")
    top_k: StrictInt = Field(default=20, ge=1, le=50, alias="topK")


class TodoCreateInput(ContractInputModel):
    """Todo 원본 생성 입력."""

    title: StrictStr = Field(min_length=1, max_length=200)
    subject: StrictStr | None = None
    due_date: StrictStr | None = Field(default=None, alias="dueDate")
    ends_at: StrictStr | None = Field(default=None, alias="endsAt")
    all_day: StrictBool | None = Field(default=None, alias="allDay")
    color: StrictStr | None = None
    important: StrictBool | None = None
    folder_id: StrictStr | None = Field(default=None, alias="folderId")
    completed: StrictBool | None = None


class TodoUpdateInput(ContractInputModel):
    """기존 Todo 원본 수정 입력."""

    item_id: StrictStr | None = Field(default=None, alias="itemId")
    title: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    subject: StrictStr | None = None
    due_date: StrictStr | None = Field(default=None, alias="dueDate")
    ends_at: StrictStr | None = Field(default=None, alias="endsAt")
    all_day: StrictBool | None = Field(default=None, alias="allDay")
    color: StrictStr | None = None
    important: StrictBool | None = None
    folder_id: StrictStr | None = Field(default=None, alias="folderId")
    completed: StrictBool | None = None


class TodoDeleteInput(ContractInputModel):
    """기존 Todo 삭제 입력."""

    item_id: StrictStr | None = Field(default=None, alias="itemId")


class SchedulePlaceInput(ContractInputModel):
    """미배치 Todo를 시간표에 배치하는 입력."""

    todo_id: StrictStr | None = Field(default=None, alias="todoId")
    date: StrictStr | None = None
    start: StrictStr | None = None
    duration: StrictInt | None = Field(default=None, ge=30, le=1440, multiple_of=30)
    folder_id: StrictStr | None = Field(default=None, alias="folderId")
    display_order: StrictInt = Field(default=0, alias="displayOrder")


class ScheduleMoveInput(ContractInputModel):
    """배치된 Todo의 날짜·시간 이동 입력."""

    todo_id: StrictStr | None = Field(default=None, alias="todoId")
    date: StrictStr | None = None
    start: StrictStr | None = None
    duration: StrictInt | None = Field(default=None, ge=30, le=1440, multiple_of=30)
    folder_id: StrictStr | None = Field(default=None, alias="folderId")
    display_order: StrictInt = Field(default=0, alias="displayOrder")


class ScheduleResizeInput(ContractInputModel):
    """기존 시작 시각을 유지한 소요 시간 변경 입력."""

    todo_id: StrictStr | None = Field(default=None, alias="todoId")
    duration: StrictInt | None = Field(default=None, ge=30, le=1440, multiple_of=30)


class ScheduleRemoveInput(ContractInputModel):
    """시간표 배치 해제 입력."""

    todo_id: StrictStr | None = Field(default=None, alias="todoId")


class ContractResultModel(BaseModel):
    """Graph v2 도구 결과 envelope의 공통 strict base."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class AcademicListResult(ContractResultModel):
    candidates: list[dict[str, Any]]


class AcademicSearchResult(ContractResultModel):
    candidates: list[dict[str, Any]]
    selected_notice: dict[str, Any] | None = Field(default=None, alias="selectedNotice")


class AcademicDetailResult(ContractResultModel):
    notice: dict[str, Any]


class CourseContextResult(ContractResultModel):
    course: dict[str, Any] | None = None
    notices: list[dict[str, Any]] = Field(default_factory=list)


class PlannerQueryResult(ContractResultModel):
    planner_data: dict[str, Any] = Field(alias="plannerData")
    scheduled: list[dict[str, Any]] = Field(default_factory=list)
    unplaced_todos: list[dict[str, Any]] = Field(default_factory=list)


class DeadlineSummaryResult(ContractResultModel):
    deadlines: list[dict[str, Any]]


class ScheduleAnalysisResult(ContractResultModel):
    conflicts: list[dict[str, Any]]
    free_slots: list[dict[str, Any]]


class SyncStatusResult(ContractResultModel):
    last_synced_at: str | None = Field(default=None, alias="lastSyncedAt")
    notice_count: StrictInt = Field(default=0, ge=0, alias="noticeCount")


class TodoResolveResult(ContractResultModel):
    candidates: list[dict[str, Any]]
    selected_todo: dict[str, Any] | None = Field(default=None, alias="selectedTodo")


class TodoMutationResult(ContractResultModel):
    todo: dict[str, Any] | None = None
    status: Literal["created", "updated", "deleted"]


class ScheduleMutationResult(ContractResultModel):
    schedule: dict[str, Any] | None = None
    todo: dict[str, Any] | None = None
    status: Literal["placed", "moved", "resized", "removed"]


@dataclass(frozen=True)
class ToolContract:
    """Required fields and safety metadata for one fixed tool."""

    required_fields_by_operation: dict[ToolOperation, tuple[str, ...]]
    read_only: bool
    risk: str
    output_fields_by_operation: dict[ToolOperation, tuple[str, ...]] | None = None
    input_models_by_operation: dict[ToolOperation, type[BaseModel]] | None = None
    result_models_by_operation: dict[ToolOperation, type[BaseModel]] | None = None

    def __post_init__(self) -> None:
        """기존 계약 선언과의 호환을 위해 output 표를 빈 dict로 정규화한다."""

        if self.output_fields_by_operation is None:
            object.__setattr__(self, "output_fields_by_operation", {})
        if self.input_models_by_operation is None:
            object.__setattr__(self, "input_models_by_operation", {})
        if self.result_models_by_operation is None:
            object.__setattr__(self, "result_models_by_operation", {})


TOOL_CONTRACTS: dict[ToolName, ToolContract] = {
    # 이 표가 Agent가 이해하는 고정 도구 카탈로그다. 필드를 추가할 때는
    # 도구 함수의 인자와 함께 여기의 작업별 요구사항도 갱신해야 한다.
    ToolName.ACADEMIC_LIST: ToolContract(
        required_fields_by_operation={ToolOperation.LIST: ()},
        output_fields_by_operation={ToolOperation.LIST: ("candidates",)},
        input_models_by_operation={ToolOperation.LIST: AcademicListInput},
        result_models_by_operation={ToolOperation.LIST: AcademicListResult},
        read_only=True,
        risk="low",
    ),
    ToolName.ACADEMIC_SEARCH: ToolContract(
        required_fields_by_operation={ToolOperation.SEARCH: ("query",)},
        output_fields_by_operation={ToolOperation.SEARCH: ("candidates", "selectedNotice.id")},
        input_models_by_operation={ToolOperation.SEARCH: AcademicSearchInput},
        result_models_by_operation={ToolOperation.SEARCH: AcademicSearchResult},
        read_only=True,
        risk="low",
    ),
    ToolName.ACADEMIC_DETAIL: ToolContract(
        required_fields_by_operation={ToolOperation.DETAIL: ()},
        output_fields_by_operation={ToolOperation.DETAIL: ("notice", "notice.id", "notice.title", "notice.content")},
        input_models_by_operation={ToolOperation.DETAIL: AcademicDetailInput},
        result_models_by_operation={ToolOperation.DETAIL: AcademicDetailResult},
        read_only=True,
        risk="low",
    ),
    ToolName.COURSE_CONTEXT: ToolContract(
        required_fields_by_operation={ToolOperation.RESOLVE: ("courseId",)},
        output_fields_by_operation={ToolOperation.RESOLVE: ("course", "notices")},
        input_models_by_operation={ToolOperation.RESOLVE: CourseContextInput},
        result_models_by_operation={ToolOperation.RESOLVE: CourseContextResult},
        read_only=True,
        risk="low",
    ),
    ToolName.PLANNER_QUERY: ToolContract(
        required_fields_by_operation={ToolOperation.QUERY: ("from", "to")},
        output_fields_by_operation={
            ToolOperation.QUERY: ("plannerData", "scheduled", "unplaced_todos"),
        },
        input_models_by_operation={ToolOperation.QUERY: PlannerQueryInput},
        result_models_by_operation={ToolOperation.QUERY: PlannerQueryResult},
        read_only=True,
        risk="low",
    ),
    ToolName.DEADLINE_SUMMARY: ToolContract(
        required_fields_by_operation={ToolOperation.SUMMARIZE: ("plannerData", "from", "to")},
        output_fields_by_operation={ToolOperation.SUMMARIZE: ("deadlines",)},
        input_models_by_operation={ToolOperation.SUMMARIZE: DeadlineSummaryInput},
        result_models_by_operation={ToolOperation.SUMMARIZE: DeadlineSummaryResult},
        read_only=True,
        risk="low",
    ),
    ToolName.SCHEDULE_ANALYSIS: ToolContract(
        required_fields_by_operation={ToolOperation.ANALYZE: ("plannerData", "from", "to")},
        output_fields_by_operation={ToolOperation.ANALYZE: ("conflicts", "free_slots")},
        input_models_by_operation={ToolOperation.ANALYZE: ScheduleAnalysisInput},
        result_models_by_operation={ToolOperation.ANALYZE: ScheduleAnalysisResult},
        read_only=True,
        risk="low",
    ),
    ToolName.SYNC_STATUS: ToolContract(
        required_fields_by_operation={ToolOperation.STATUS: ()},
        output_fields_by_operation={ToolOperation.STATUS: ("lastSyncedAt", "noticeCount")},
        input_models_by_operation={ToolOperation.STATUS: SyncStatusInput},
        result_models_by_operation={ToolOperation.STATUS: SyncStatusResult},
        read_only=True,
        risk="low",
    ),
    ToolName.TODO_RESOLVE: ToolContract(
        required_fields_by_operation={ToolOperation.RESOLVE: ()},
        output_fields_by_operation={ToolOperation.RESOLVE: ("candidates", "selectedTodo.id")},
        input_models_by_operation={ToolOperation.RESOLVE: TodoResolveInput},
        result_models_by_operation={ToolOperation.RESOLVE: TodoResolveResult},
        read_only=True,
        risk="low",
    ),
    ToolName.TODO_MUTATION: ToolContract(
        required_fields_by_operation={
            ToolOperation.CREATE: ("title",),
            ToolOperation.UPDATE: ("itemId",),
            ToolOperation.DELETE: ("itemId",),
        },
        output_fields_by_operation={
            ToolOperation.CREATE: ("todo", "todo.id", "status"),
            ToolOperation.UPDATE: ("todo", "todo.id", "status"),
            ToolOperation.DELETE: ("todo", "todo.id", "status"),
        },
        input_models_by_operation={
            ToolOperation.CREATE: TodoCreateInput,
            ToolOperation.UPDATE: TodoUpdateInput,
            ToolOperation.DELETE: TodoDeleteInput,
        },
        result_models_by_operation={
            ToolOperation.CREATE: TodoMutationResult,
            ToolOperation.UPDATE: TodoMutationResult,
            ToolOperation.DELETE: TodoMutationResult,
        },
        read_only=False,
        risk="high",
    ),
    ToolName.SCHEDULE_MUTATION: ToolContract(
        required_fields_by_operation={
            ToolOperation.PLACE: ("todoId", "date", "start", "duration"),
            # 날짜만 옮기는 미배치 Todo도 허용한다. 시작 시각이 함께 있으면
            # backend client가 schedule endpoint를 사용하고, 없으면 placement
            # endpoint가 같은 Todo의 scheduledDate만 갱신한다.
            ToolOperation.MOVE: ("todoId", "date"),
            ToolOperation.RESIZE: ("todoId", "duration"),
            ToolOperation.REMOVE: ("todoId",),
        },
        output_fields_by_operation={
            ToolOperation.PLACE: ("schedule", "schedule.id", "status"),
            ToolOperation.MOVE: ("schedule", "schedule.id", "status"),
            ToolOperation.RESIZE: ("schedule", "schedule.id", "status"),
            ToolOperation.REMOVE: ("todo", "todo.id", "status"),
        },
        input_models_by_operation={
            ToolOperation.PLACE: SchedulePlaceInput,
            ToolOperation.MOVE: ScheduleMoveInput,
            ToolOperation.RESIZE: ScheduleResizeInput,
            ToolOperation.REMOVE: ScheduleRemoveInput,
        },
        result_models_by_operation={
            ToolOperation.PLACE: ScheduleMutationResult,
            ToolOperation.MOVE: ScheduleMutationResult,
            ToolOperation.RESIZE: ScheduleMutationResult,
            ToolOperation.REMOVE: ScheduleMutationResult,
        },
        read_only=False,
        risk="high",
    ),
}


def input_model_for(tool: ToolName, operation: ToolOperation) -> type[BaseModel] | None:
    """도구·operation에 연결된 typed 입력 모델을 반환한다."""

    contract = TOOL_CONTRACTS.get(tool)
    if contract is None:
        return None
    return (contract.input_models_by_operation or {}).get(operation)


def result_model_for(tool: ToolName, operation: ToolOperation) -> type[BaseModel] | None:
    """도구·operation에 연결된 typed 결과 모델을 반환한다."""

    contract = TOOL_CONTRACTS.get(tool)
    if contract is None:
        return None
    return (contract.result_models_by_operation or {}).get(operation)


def validate_input_payload(
    tool: ToolName,
    operation: ToolOperation,
    raw: Any,
) -> dict[str, Any]:
    """실행 직전 도구 입력을 operation별 strict 모델로 검증한다."""

    model = input_model_for(tool, operation)
    if model is None:
        raise ValueError(f"input model is not registered: {tool.value}.{operation.value}")
    payload = dict(raw) if isinstance(raw, dict) else {"value": raw}
    payload = {key: value for key, value in payload.items() if not key.startswith("_")}
    validated = model.model_validate(payload)
    return validated.model_dump(mode="python", by_alias=True, exclude_none=True)


def resolve_public_output_path(
    tool: ToolName,
    operation: ToolOperation,
    path: str,
) -> str | None:
    """registry가 공개한 결과 경로만 반환한다."""

    contract = TOOL_CONTRACTS.get(tool)
    if contract is None:
        return None
    paths = (contract.output_fields_by_operation or {}).get(operation, ())
    return path if path in paths else None


def validate_result_payload(
    tool: ToolName,
    operation: ToolOperation,
    raw: Any,
) -> dict[str, Any]:
    """raw 도구 결과를 operation별 Result 모델로 검증·정규화한다."""

    model = result_model_for(tool, operation)
    if model is None:
        raise ValueError(f"result model is not registered: {tool.value}.{operation.value}")
    normalized = _normalize_result_payload(tool, operation, raw)
    validated = model.model_validate(normalized)
    output = validated.model_dump(mode="python", by_alias=True, exclude_none=True)
    _add_derived_output_paths(tool, operation, output)
    return output


def _normalize_result_payload(tool: ToolName, operation: ToolOperation, raw: Any) -> dict[str, Any]:
    """기존 backend/tool 응답을 typed Result 모델의 입력 shape로 맞춘다."""

    payload = dict(raw) if isinstance(raw, dict) else {"value": raw}
    if tool is ToolName.ACADEMIC_LIST:
        if "candidates" not in payload and "notices" not in payload:
            return payload
        return {"candidates": list(payload.get("candidates") or payload.get("notices") or [])}
    if tool is ToolName.ACADEMIC_SEARCH:
        if "candidates" not in payload and "notices" not in payload:
            return payload
        candidates = list(payload.get("candidates") or payload.get("notices") or [])
        selected = payload.get("selectedNotice")
        if selected is None and len(candidates) == 1:
            selected = candidates[0]
        return {"candidates": candidates, "selectedNotice": selected}
    if tool is ToolName.ACADEMIC_DETAIL:
        return {"notice": payload.get("notice") or payload}
    if tool is ToolName.COURSE_CONTEXT:
        return {
            "course": payload.get("course"),
            "notices": list(payload.get("notices") or []),
        }
    if tool is ToolName.PLANNER_QUERY:
        scheduled = list(payload.get("scheduled") or [])
        unplaced = list(
            payload.get("unplaced_todos")
            or payload.get("unplacedTodos")
            or payload.get("library")
            or []
        )
        return {
            "plannerData": payload.get("plannerData") or payload,
            "scheduled": scheduled,
            "unplaced_todos": unplaced,
        }
    if tool is ToolName.DEADLINE_SUMMARY:
        return {"deadlines": list(payload.get("deadlines") or [])}
    if tool is ToolName.SCHEDULE_ANALYSIS:
        return {
            "conflicts": list(payload.get("conflicts") or []),
            "free_slots": list(payload.get("free_slots") or payload.get("freeSlots") or []),
        }
    if tool is ToolName.SYNC_STATUS:
        return {
            "lastSyncedAt": payload.get("lastSyncedAt"),
            "noticeCount": payload.get("noticeCount", 0),
        }
    if tool is ToolName.TODO_RESOLVE:
        if "candidates" not in payload:
            return payload
        candidates = list(payload.get("candidates") or [])
        selected = payload.get("selectedTodo")
        if selected is None and len(candidates) == 1:
            selected = candidates[0]
        return {"candidates": candidates, "selectedTodo": selected}
    if tool is ToolName.TODO_MUTATION:
        status_by_operation = {
            ToolOperation.CREATE: "created",
            ToolOperation.UPDATE: "updated",
            ToolOperation.DELETE: "deleted",
        }
        todo = payload.get("todo")
        if todo is None and payload.get("id") is not None:
            todo = payload
        return {"todo": todo, "status": payload.get("status") or status_by_operation[operation]}
    if tool is ToolName.SCHEDULE_MUTATION:
        status_by_operation = {
            ToolOperation.PLACE: "placed",
            ToolOperation.MOVE: "moved",
            ToolOperation.RESIZE: "resized",
            ToolOperation.REMOVE: "removed",
        }
        schedule = payload.get("schedule")
        todo = payload.get("todo")
        if operation is ToolOperation.REMOVE and todo is None and payload.get("id") is not None:
            todo = payload
        if operation is not ToolOperation.REMOVE and schedule is None and payload.get("id") is not None:
            schedule = payload
        return {
            "schedule": schedule,
            "todo": todo,
            "status": payload.get("status") or status_by_operation[operation],
        }
    return payload


def _add_derived_output_paths(
    tool: ToolName,
    operation: ToolOperation,
    output: dict[str, Any],
) -> None:
    """typed envelope에서 registry가 허용한 scalar binding 경로를 파생한다."""

    if tool is ToolName.ACADEMIC_SEARCH:
        selected = output.get("selectedNotice")
        if isinstance(selected, dict):
            output["selectedNotice.id"] = selected.get("id") or selected.get("externalId")
    elif tool is ToolName.ACADEMIC_DETAIL:
        notice = output.get("notice")
        if isinstance(notice, dict):
            output["notice.id"] = notice.get("id") or notice.get("externalId")
            if "title" in notice:
                output["notice.title"] = notice["title"]
            if "content" in notice:
                output["notice.content"] = notice["content"]
    elif tool is ToolName.TODO_RESOLVE:
        selected = output.get("selectedTodo")
        if isinstance(selected, dict):
            output["selectedTodo.id"] = selected.get("id") or selected.get("itemId")
    elif tool is ToolName.TODO_MUTATION:
        todo = output.get("todo")
        if isinstance(todo, dict):
            output["todo.id"] = todo.get("id") or todo.get("itemId")
    elif tool is ToolName.SCHEDULE_MUTATION:
        schedule = output.get("schedule")
        todo = output.get("todo")
        if isinstance(schedule, dict):
            output["schedule.id"] = schedule.get("id") or schedule.get("itemId")
        if isinstance(todo, dict):
            output["todo.id"] = todo.get("id") or todo.get("itemId")


def validate_tool_call(spec: ToolCallSpec) -> ValidationResult:
    """모델·백엔드를 호출하지 않고 계획 한 건의 필수 필드와 작업을 검증한다."""

    contract = TOOL_CONTRACTS.get(spec.tool)
    if contract is None:
        return ValidationResult(allowed=False, reason=f"unknown tool: {spec.tool.value}")
    required = contract.required_fields_by_operation.get(spec.operation)
    if required is None:
        return ValidationResult(
            allowed=False,
            reason=f"unsupported operation: {spec.tool.value}.{spec.operation.value}",
        )

    missing = [field for field in required if _missing(spec.args.get(field))]
    invalid_reason: str | None = None
    if spec.tool is ToolName.SCHEDULE_MUTATION and _present(spec.args.get("duration")):
        duration = _coerce_duration(spec.args.get("duration"))
        if duration is None or duration < 30 or duration % 30 != 0:
            # Java 시간표 API와 화면 격자는 모두 30분 단위만 저장할 수 있다.
            # 잘못된 값은 승인 단계나 백엔드까지 보내지 않고 다시 입력받는다.
            missing.append("duration")
            invalid_reason = "시간표 소요 시간은 30분 단위로 입력해 주세요. 예: 30, 60, 90"
    if spec.tool is ToolName.ACADEMIC_DETAIL and not (
        _present(spec.args.get("noticeId")) or _present(spec.args.get("externalId"))
    ):
        missing.append("noticeId or externalId")
    # A resolver without a clue intentionally returns the first candidate page.
    # This lets every update/delete request enter the same explicit selection
    # step instead of asking the user for an internal identifier first.
    if spec.tool is ToolName.TODO_MUTATION and spec.operation is ToolOperation.UPDATE:
        changed_fields = {
            key for key in spec.args if key in {
                "title", "subject", "dueDate", "endsAt", "allDay", "color", "important", "folderId", "completed"
            } and spec.args[key] is not None
        }
        pending_target = spec.args.get("itemId") == "__pending_todo_id__"
        if not changed_fields and not pending_target:
            missing.append("changes")

    if missing:
        return ValidationResult(
            allowed=False,
            missing_fields=list(dict.fromkeys(missing)),
            reason=invalid_reason or "required fields are missing",
        )
    return ValidationResult(allowed=True)


_PLACEHOLDER_PATTERN = re.compile(
    r"^(?:<[^>]+>|\[[^\]]+\]|예\s*[:：].*|예시\s*[:：].*)$",
    re.IGNORECASE,
)


def _present(value: Any) -> bool:
    """빈 문자열과 ``None``을 제외한 실제 입력인지 판별한다."""

    if value is None:
        return False
    if not isinstance(value, str):
        return True
    normalized = value.strip()
    # 모델이 프롬프트 예시(<검색어>, 예: 60분)를 실제 인자로 복사하면
    # 백엔드에 의미 없는 값이 전달되므로 누락으로 처리해 HITL로 보낸다.
    return bool(normalized) and _PLACEHOLDER_PATTERN.fullmatch(normalized) is None


def _missing(value: Any) -> bool:
    """계약 검증 관점에서 값이 누락됐는지 확인하는 반대 조건 helper."""

    return not _present(value)


def _coerce_duration(value: Any) -> int | None:
    """분 단위 입력을 계약 검증용 정수로 변환한다."""

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "").strip().lower()
    if not text:
        return None
    minutes = re.fullmatch(r"(\d+)\s*분?", text)
    if minutes:
        return int(minutes.group(1))
    hours = re.fullmatch(r"(\d+(?:\.\d+)?)\s*시간", text)
    if hours:
        return int(float(hours.group(1)) * 60)
    return None
