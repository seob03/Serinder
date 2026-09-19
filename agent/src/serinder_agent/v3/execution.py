"""v3가 컴파일한 단일 도구 호출의 내부 실행 계약."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..models import ToolName, ToolOperation


class ExecutionStep(BaseModel):
    """검증된 v3 action을 실제 도구 호출로 전달하는 최소 모델."""

    id: str
    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    input_bindings: list[dict[str, Any]] = Field(default_factory=list, alias="inputBindings")
    deferred_args: list[str] = Field(default_factory=list, alias="deferredArgs")
    requires_approval: bool = Field(default=False, alias="requiresApproval")

    model_config = ConfigDict(populate_by_name=True)


def tool_args(step: ExecutionStep) -> dict[str, Any]:
    """v3 실행 계약을 LangChain tool의 camelCase 인자로 변환한다."""

    source = dict(step.args)
    source.pop("_tool_candidates", None)
    if step.tool in {ToolName.ACADEMIC_LIST, ToolName.SYNC_STATUS}:
        return {}
    if step.tool is ToolName.ACADEMIC_SEARCH:
        return {key: source[key] for key in ("query", "courseId", "dateFrom", "dateTo", "topK") if key in source}
    if step.tool is ToolName.ACADEMIC_DETAIL:
        return {
            key: source[key]
            for key in ("noticeId", "externalId")
            if key in source and source[key] not in (None, "", "__pending_notice_id__")
        }
    if step.tool is ToolName.COURSE_CONTEXT:
        return {key: source[key] for key in ("courseId", "courseName") if key in source}
    if step.tool is ToolName.TODO_RESOLVE:
        return {
            key: source[key]
            for key in ("query", "targetQuery", "titleHint", "subjectHint", "dateHint", "folderHint", "itemId", "topK")
            if key in source
        }
    if step.tool is ToolName.PLANNER_QUERY:
        args = {key: source[key] for key in ("question", "includeCompleted", "courseIds", "todoQuery") if key in source}
        if "from" in source:
            args["fromDate"] = source["from"]
        if "to" in source:
            args["toDate"] = source["to"]
        return args
    if step.tool in {ToolName.DEADLINE_SUMMARY, ToolName.SCHEDULE_ANALYSIS}:
        args = {"plannerData": source.get("plannerData", {})}
        if "from" in source:
            args["fromDate"] = source["from"]
        if "to" in source:
            args["toDate"] = source["to"]
        for key in ("workingHours", "minSlotMinutes", "includeCompleted"):
            if key in source:
                args[key] = source[key]
        return args
    if step.tool is ToolName.TODO_MUTATION:
        args = {
            key: source[key]
            for key in ("title", "itemId", "subject", "dueDate", "endsAt", "allDay", "color", "important", "folderId", "completed")
            if key in source
        }
        args["operation"] = step.operation.value
        return args
    if step.tool is ToolName.SCHEDULE_MUTATION:
        args = {
            key: source[key]
            for key in ("todoId", "date", "start", "duration", "folderId", "displayOrder")
            if key in source
        }
        args["operation"] = step.operation.value
        return args
    return source
