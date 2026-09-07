"""도구별 입력 계약과 안전성 검증.

LLM은 ``IntentPlan``을 제안할 뿐 실행 권한을 갖지 않는다. 이 모듈의 계약표가
도구·작업별 필수 필드를 확인하므로, 누락된 값은 HITL로 보내고 허용되지 않은
작업은 백엔드 호출 전에 차단한다.
"""

from dataclasses import dataclass
from typing import Any

from .models import ToolCallSpec, ToolName, ToolOperation, ValidationResult


@dataclass(frozen=True)
class ToolContract:
    """Required fields and safety metadata for one fixed tool."""

    required_fields_by_operation: dict[ToolOperation, tuple[str, ...]]
    read_only: bool
    risk: str


TOOL_CONTRACTS: dict[ToolName, ToolContract] = {
    # 이 표가 Agent가 이해하는 고정 도구 카탈로그다. 필드를 추가할 때는
    # 도구 함수의 인자와 함께 여기의 작업별 요구사항도 갱신해야 한다.
    ToolName.ACADEMIC_LIST: ToolContract(
        required_fields_by_operation={ToolOperation.LIST: ()}, read_only=True, risk="low"
    ),
    ToolName.ACADEMIC_SEARCH: ToolContract(
        required_fields_by_operation={ToolOperation.SEARCH: ("query",)}, read_only=True, risk="low"
    ),
    ToolName.ACADEMIC_DETAIL: ToolContract(
        required_fields_by_operation={ToolOperation.DETAIL: ()}, read_only=True, risk="low"
    ),
    ToolName.COURSE_CONTEXT: ToolContract(
        required_fields_by_operation={ToolOperation.RESOLVE: ("courseId",)}, read_only=True, risk="low"
    ),
    ToolName.PLANNER_QUERY: ToolContract(
        required_fields_by_operation={ToolOperation.QUERY: ("from", "to")}, read_only=True, risk="low"
    ),
    ToolName.DEADLINE_SUMMARY: ToolContract(
        required_fields_by_operation={ToolOperation.SUMMARIZE: ("plannerData", "from", "to")},
        read_only=True,
        risk="low",
    ),
    ToolName.SCHEDULE_ANALYSIS: ToolContract(
        required_fields_by_operation={ToolOperation.ANALYZE: ("plannerData", "from", "to")},
        read_only=True,
        risk="low",
    ),
    ToolName.SYNC_STATUS: ToolContract(
        required_fields_by_operation={ToolOperation.STATUS: ()}, read_only=True, risk="low"
    ),
    ToolName.TODO_RESOLVE: ToolContract(
        required_fields_by_operation={ToolOperation.RESOLVE: ()}, read_only=True, risk="low"
    ),
    ToolName.TODO_MUTATION: ToolContract(
        required_fields_by_operation={
            ToolOperation.CREATE: ("title",),
            ToolOperation.UPDATE: ("itemId",),
            ToolOperation.DELETE: ("itemId",),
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
        read_only=False,
        risk="high",
    ),
}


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
            reason="required fields are missing",
        )
    return ValidationResult(allowed=True)


def _present(value: Any) -> bool:
    """빈 문자열과 ``None``을 제외한 실제 입력인지 판별한다."""

    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def _missing(value: Any) -> bool:
    """계약 검증 관점에서 값이 누락됐는지 확인하는 반대 조건 helper."""

    return not _present(value)
