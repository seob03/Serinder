"""Tool-CRAG selection and dependency construction.

The selector is intentionally deterministic. An LLM may propose tool
candidates, but only this module can turn them into executable ToolCallSpec
values.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from .contracts import validate_tool_call
from .models import (
    AgentIntent,
    IntentPlan,
    ToolCallSpec,
    ToolName,
    ToolOperation,
    ToolPlan,
)


class ToolPlanDecision(BaseModel):
    """Decision made after relevance, field, and safety checks."""

    status: Literal["allow", "clarify", "deny"]
    tool_plan: ToolPlan = Field(default_factory=ToolPlan)
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    reason: str | None = None


def select_tools(plan: IntentPlan, state: dict[str, Any] | None = None) -> ToolPlanDecision:
    """Convert an intent plan into a validated, dependency-aware tool plan."""

    tool_candidates = [candidate.strip() for candidate in plan.tool_candidates if candidate.strip()]
    if any(candidate == "assessment_dates" for candidate in tool_candidates):
        return ToolPlanDecision(
            status="deny",
            reason="assessment_dates는 강의계획서 범위 제외 도구입니다.",
        )
    if not tool_candidates:
        return ToolPlanDecision(status="deny", reason="실행할 도구가 없습니다.")

    slots = dict(plan.slots)
    slots["_tool_candidates"] = tool_candidates
    todo_action: ToolOperation | None = None
    if "todo_mutation" in tool_candidates:
        todo_action, operation_issue = _resolve_todo_operation(plan, slots)
        if operation_issue == "missing":
            return ToolPlanDecision(
                status="clarify",
                missing_fields=["operation"],
                reason="todo_mutation 작업 유형이 필요합니다.",
            )
        if operation_issue:
            return ToolPlanDecision(status="deny", reason=operation_issue)
        # Keep the normalized action available to dependent schedule calls.
        slots["_todo_operation"] = todo_action.value
    calls: list[ToolCallSpec] = []
    for tool_candidate in tool_candidates:
        spec = _spec_for_tool(
            tool_candidate,
            slots,
            todo_action=todo_action,
            plan_operation=plan.operation,
        )
        if spec is None:
            return ToolPlanDecision(status="deny", reason=f"지원하지 않는 도구: {tool_candidate}")
        validation = validate_tool_call(_selection_args(spec, slots))
        if not validation.allowed:
            return ToolPlanDecision(
                status="clarify" if validation.missing_fields else "deny",
                missing_fields=validation.missing_fields,
                ambiguous_fields=validation.ambiguous_fields,
                reason=validation.reason,
            )
        calls.append(spec)

    if state:
        calls = _merge_state_slots(calls, state)
    return ToolPlanDecision(status="allow", tool_plan=ToolPlan(calls=calls))


def _spec_for_tool(
    tool_candidate: str,
    slots: dict[str, Any],
    *,
    todo_action: ToolOperation | None = None,
    plan_operation: ToolOperation | None = None,
) -> ToolCallSpec | None:
    direct: dict[str, tuple[ToolName, ToolOperation]] = {
        "academic_list": (ToolName.ACADEMIC_LIST, ToolOperation.LIST),
        "academic_search": (ToolName.ACADEMIC_SEARCH, ToolOperation.SEARCH),
        "academic_detail": (ToolName.ACADEMIC_DETAIL, ToolOperation.DETAIL),
        "course_context": (ToolName.COURSE_CONTEXT, ToolOperation.RESOLVE),
        "planner_query": (ToolName.PLANNER_QUERY, ToolOperation.QUERY),
        "deadline_summary": (ToolName.DEADLINE_SUMMARY, ToolOperation.SUMMARIZE),
        "schedule_analysis": (ToolName.SCHEDULE_ANALYSIS, ToolOperation.ANALYZE),
        "sync_status": (ToolName.SYNC_STATUS, ToolOperation.STATUS),
    }
    if tool_candidate in direct:
        tool_name, tool_operation = direct[tool_candidate]
        args = dict(slots)
        dependencies: list[str] = []
        if tool_candidate == "academic_detail":
            args = {key: slots[key] for key in ("noticeId", "externalId") if key in slots}
            dependencies = ["academic_search"] if "academic_search" in slots.get("_tool_candidates", []) else []
        elif tool_candidate in {"deadline_summary", "schedule_analysis"}:
            dependencies = ["planner_query"]
        return ToolCallSpec(tool=tool_name, operation=tool_operation, args=args, depends_on=dependencies)

    if tool_candidate == "todo_mutation":
        # The action was resolved from the explicit LLM field or intent before
        # reaching this point. Never fall back to create for an absent action.
        if todo_action is None:
            return None
        return ToolCallSpec(tool=ToolName.TODO_MUTATION, operation=todo_action, args=dict(slots))
    if tool_candidate == "schedule_mutation":
        value = slots.get("scheduleOperation", slots.get("operation"))
        if value is None and plan_operation in {
            ToolOperation.PLACE,
            ToolOperation.MOVE,
            ToolOperation.RESIZE,
            ToolOperation.REMOVE,
        }:
            value = plan_operation
        action = _operation_value(
            value,
            ToolOperation.PLACE,
            {ToolOperation.PLACE, ToolOperation.MOVE, ToolOperation.RESIZE, ToolOperation.REMOVE},
        )
        dependencies = []
        # A create→place plan receives the generated Todo ID during apply.
        if action in {ToolOperation.PLACE, ToolOperation.MOVE} and not slots.get("todoId"):
            if "todo_mutation" in slots.get("_tool_candidates", []) and slots.get("_todo_operation") == "create":
                dependencies = ["todo_mutation"]
        args = dict(slots)
        # Keep the preview and trace operation aligned with the schedule tool call.
        args["operation"] = action.value
        return ToolCallSpec(
            tool=ToolName.SCHEDULE_MUTATION,
            operation=action,
            args=args,
            depends_on=dependencies,
        )
    return None


def _operation_value(value: Any, default: ToolOperation, allowed: set[ToolOperation]) -> ToolOperation:
    if value is None:
        return default
    try:
        candidate = ToolOperation(str(value))
    except ValueError:
        return default
    return candidate if candidate in allowed else default


_TODO_INTENT_OPERATIONS: dict[AgentIntent, ToolOperation] = {
    AgentIntent.TODO_CREATE: ToolOperation.CREATE,
    AgentIntent.TODO_UPDATE: ToolOperation.UPDATE,
    AgentIntent.TODO_DELETE: ToolOperation.DELETE,
}


def _resolve_todo_operation(
    plan: IntentPlan,
    slots: dict[str, Any],
) -> tuple[ToolOperation | None, str | None]:
    """Resolve a Todo CRUD action without silently turning it into create."""

    allowed = {ToolOperation.CREATE, ToolOperation.UPDATE, ToolOperation.DELETE}
    values: list[tuple[str, Any]] = []
    if plan.operation is not None:
        values.append(("operation", plan.operation))
    if slots.get("todoOperation") is not None:
        values.append(("todoOperation", slots["todoOperation"]))
    if slots.get("operation") is not None:
        values.append(("slots.operation", slots["operation"]))

    resolved: ToolOperation | None = None
    for field, raw in values:
        try:
            candidate = raw if isinstance(raw, ToolOperation) else ToolOperation(str(raw))
        except (TypeError, ValueError):
            return None, f"지원하지 않는 Todo 작업 유형: {field}"
        if candidate not in allowed:
            return None, f"Todo 변경에 사용할 수 없는 작업 유형: {candidate.value}"
        if resolved is not None and candidate is not resolved:
            return None, "Todo 의도와 작업 유형이 일치하지 않습니다."
        resolved = candidate

    expected = _TODO_INTENT_OPERATIONS.get(plan.intent)
    if expected is not None:
        if resolved is not None and resolved is not expected:
            return None, "Todo 의도와 작업 유형이 일치하지 않습니다."
        resolved = expected

    if resolved is None:
        return None, "missing"
    return resolved, None


def _selection_args(spec: ToolCallSpec, slots: dict[str, Any]) -> ToolCallSpec:
    """Supply dependency placeholders while preserving runtime args."""

    args = dict(spec.args)
    if spec.tool in {ToolName.DEADLINE_SUMMARY, ToolName.SCHEDULE_ANALYSIS}:
        args.setdefault("plannerData", {"pending": True})
    if (
        spec.tool is ToolName.SCHEDULE_MUTATION
        and spec.operation in {ToolOperation.PLACE, ToolOperation.MOVE}
        and not args.get("todoId")
        and "todo_mutation" in slots.get("_tool_candidates", [])
        and slots.get("_todo_operation") == "create"
    ):
        # The original spec remains empty so graph._tool_args can inject the new ID.
        args["todoId"] = "__pending_todo_id__"
    return spec.model_copy(update={"args": args})


def _merge_state_slots(calls: list[ToolCallSpec], state: dict[str, Any]) -> list[ToolCallSpec]:
    prior = state.get("extracted_slots", {}) or {}
    merged: list[ToolCallSpec] = []
    for call in calls:
        args = dict(prior)
        args.update(call.args)
        merged.append(call.model_copy(update={"args": args}))
    return merged
