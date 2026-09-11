"""Graph v2 단계 실행기와 결과 binding helper."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Iterable

from pydantic import ValidationError

from .backend_client import BackendError
from .contracts import validate_input_payload, validate_result_payload
from .models import ToolName, ToolOperation
from .task_plan import StepExecutionResult, StepStatus, TaskPlan, TaskStep


logger = logging.getLogger(__name__)


def find_ready_steps(plan: TaskPlan, statuses: dict[str, StepStatus | str]) -> list[TaskStep]:
    """모든 선행 단계가 성공한 pending 단계만 반환한다."""

    ready: list[TaskStep] = []
    for step in plan.steps:
        current = _status_value(statuses.get(step.id, step.status))
        if current != StepStatus.PENDING.value:
            continue
        dependency_statuses = [_status_value(statuses.get(dep, StepStatus.PENDING)) for dep in step.depends_on]
        if all(status == StepStatus.SUCCEEDED.value for status in dependency_statuses):
            ready.append(step.model_copy(update={"status": StepStatus.READY}))
    return ready


def bind_step_inputs(step: TaskStep, step_results: dict[str, dict[str, Any]]) -> TaskStep:
    """선행 단계 결과에서 값을 찾아 현재 단계 args에 주입한다."""

    args = dict(step.args)
    for binding in step.input_bindings:
        source = step_results.get(binding.source_step_id, {})
        value = _read_path(source, binding.source_path)
        if value is None:
            logger.info(
                "graph-v2-binding result=missing sourceStep=%s sourcePath=%s targetStep=%s targetArg=%s",
                binding.source_step_id,
                binding.source_path,
                step.id,
                binding.target_arg,
            )
            raise ValueError(
                f"binding source is missing: {binding.source_step_id}.{binding.source_path}"
            )
        args[binding.target_arg] = value
        logger.info(
            "graph-v2-binding result=success sourceStep=%s sourcePath=%s targetStep=%s targetArg=%s",
            binding.source_step_id,
            binding.source_path,
            step.id,
            binding.target_arg,
        )
    return step.model_copy(update={"args": args})


def normalize_tool_result(tool: ToolName, operation: ToolOperation, raw: Any) -> dict[str, Any]:
    """도구별 응답을 다음 단계가 사용할 표준 output path로 정규화한다."""

    if isinstance(raw, dict):
        output = dict(raw)
    else:
        output = {"value": raw}

    if tool is ToolName.ACADEMIC_SEARCH:
        notices = output.get("notices")
        if isinstance(notices, list) and len(notices) == 1 and isinstance(notices[0], dict):
            output.setdefault("selectedNotice", notices[0])
            output.setdefault("selectedNotice.id", notices[0].get("id") or notices[0].get("externalId"))
    elif tool is ToolName.ACADEMIC_DETAIL:
        output.setdefault("notice", dict(output))
        if isinstance(output.get("notice"), dict):
            output.setdefault("notice.id", output["notice"].get("id") or output["notice"].get("externalId"))
    elif tool is ToolName.PLANNER_QUERY:
        output.setdefault("plannerData", dict(output))
    elif tool is ToolName.TODO_RESOLVE:
        candidates = output.get("candidates")
        if isinstance(candidates, list) and len(candidates) == 1 and isinstance(candidates[0], dict):
            output.setdefault("selectedTodo", candidates[0])
            output.setdefault("selectedTodo.id", candidates[0].get("id") or candidates[0].get("itemId"))
    elif tool is ToolName.TODO_MUTATION:
        if operation is ToolOperation.DELETE:
            identifier = output.get("id") or output.get("itemId")
            if identifier is not None:
                output.setdefault("deletedTodoId", str(identifier))
        elif output.get("id") is not None:
            output.setdefault("todo", dict(output))
            output.setdefault("todo.id", output.get("id"))
    elif tool is ToolName.SCHEDULE_MUTATION:
        if operation is ToolOperation.REMOVE:
            if output.get("id") is not None:
                output.setdefault("todo", dict(output))
                output.setdefault("todo.id", output.get("id"))
        elif output.get("id") is not None:
            output.setdefault("schedule", dict(output))
            output.setdefault("schedule.id", output.get("id"))
    return output


class StepExecutor:
    """인증된 도구 catalog를 받아 TaskStep 하나 또는 ready wave를 실행한다."""

    def __init__(self, tools: Any):
        self.tools = tools

    async def execute_step(
        self,
        step: TaskStep,
        step_results: dict[str, dict[str, Any]],
    ) -> StepExecutionResult:
        """binding 후 도구 하나를 호출하고 공통 결과로 감싼다."""

        try:
            bound = bind_step_inputs(step, step_results) if step.input_bindings else step
            try:
                validate_input_payload(bound.tool, bound.operation, bound.args)
            except ValidationError as exc:
                return StepExecutionResult(
                    stepId=step.id,
                    status="failed",
                    errorCode="INVALID_TOOL_INPUT",
                    errorMessage=str(exc),
                )
            args = _tool_args(bound)
            logger.info(
                "graph-v2-tool stage=invoke stepId=%s tool=%s operation=%s",
                step.id,
                step.tool.value,
                step.operation.value,
            )
            tool = getattr(self.tools, step.tool.value)
            raw = await tool.ainvoke(args)
            try:
                output = validate_result_payload(bound.tool, bound.operation, raw)
            except ValidationError as exc:
                return StepExecutionResult(
                    stepId=step.id,
                    status="failed",
                    errorCode="INVALID_TOOL_RESULT",
                    errorMessage=str(exc),
                )
            return StepExecutionResult(
                stepId=step.id,
                status="succeeded",
                output=output,
            )
        except BackendError as exc:
            return StepExecutionResult(
                stepId=step.id,
                status="failed",
                errorCode=exc.code,
                errorMessage=str(exc),
            )
        except Exception as exc:
            return StepExecutionResult(
                stepId=step.id,
                status="failed",
                errorCode="AGENT_TOOL_ERROR",
                errorMessage=str(exc),
            )

    async def execute_ready_wave(
        self,
        steps: Iterable[TaskStep],
        step_results: dict[str, dict[str, Any]],
    ) -> list[StepExecutionResult]:
        """독립 ready read 단계는 한 wave에서 병렬 실행한다."""

        return list(
            await asyncio.gather(
                *(self.execute_step(step, step_results) for step in steps)
            )
        )


def _status_value(value: StepStatus | str) -> str:
    return value.value if isinstance(value, StepStatus) else str(value)


def _read_path(source: Any, path: str) -> Any:
    """점 표기 경로와 표준화된 direct key를 모두 지원한다."""

    if isinstance(source, dict) and path in source:
        return source[path]
    current = source
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if index < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current


def _tool_args(step: TaskStep) -> dict[str, Any]:
    """TaskStep 계약 필드를 LangChain tool의 camelCase 인자로 맞춘다."""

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


__all__ = [
    "StepExecutor",
    "bind_step_inputs",
    "find_ready_steps",
    "normalize_tool_result",
]
