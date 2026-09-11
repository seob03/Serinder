"""Tool-CRAG 도구 선택과 의존성 구성.

선택기는 의도적으로 결정론적이다. LLM은 후보 도구를 제안할 수 있지만,
실행 가능한 ``ToolCallSpec``으로 바꾸는 권한은 이 모듈만 가진다. 계약에
맞지 않는 후보는 누락 필드 질문 또는 차단 상태로 돌려보낸다.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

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
    """관련성·필드·안전성 검증 뒤의 Tool-CRAG 결정."""

    status: Literal["allow", "clarify", "deny"]
    tool_plan: ToolPlan = Field(default_factory=ToolPlan)
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    reason: str | None = None


class ToolCandidateValidation(BaseModel):
    """Graph v2에서 후보 도구 allowlist만 검사한 결과."""

    status: Literal["allow", "clarify", "deny"]
    allowed_tools: list[str] = Field(default_factory=list, alias="allowedTools")
    rejected_tools: list[str] = Field(default_factory=list, alias="rejectedTools")
    reason: str | None = None

    model_config = ConfigDict(populate_by_name=True)


def validate_tool_candidates(plan: IntentPlan) -> ToolCandidateValidation:
    """LLM 후보를 허용 도구 목록과 대조한다.

    이 함수는 Graph v2의 경계 검증 전용이다. v1 ``select_tools``처럼 후보를
    재정렬하거나 선행 도구·binding을 추가하지 않는다.
    """

    allowed: list[str] = []
    rejected: list[str] = []
    for raw_candidate in plan.tool_candidates:
        candidate = str(raw_candidate).strip()
        if not candidate:
            continue
        if candidate == "assessment_dates":
            rejected.append(candidate)
            continue
        try:
            ToolName(candidate)
        except ValueError:
            rejected.append(candidate)
            continue
        if candidate not in allowed:
            allowed.append(candidate)

    if rejected:
        return ToolCandidateValidation(
            status="deny",
            allowed_tools=allowed,
            rejected_tools=rejected,
            reason="허용되지 않은 도구 후보가 포함되어 있습니다.",
        )
    if not allowed:
        return ToolCandidateValidation(
            status="deny",
            reason="LLM이 실행할 도구 후보를 제안하지 않았습니다.",
        )
    return ToolCandidateValidation(status="allow", allowed_tools=allowed)


def infer_tool_candidates(plan: IntentPlan, question: str = "") -> list[str]:
    """빈 후보 목록을 지원 의도와 slot 근거로 보수적으로 복구한다."""

    slots = dict(plan.slots or {})
    if plan.intent is AgentIntent.NOTICE_LIST:
        return [ToolName.ACADEMIC_LIST.value]
    if plan.intent is AgentIntent.NOTICE_SEARCH:
        return [ToolName.ACADEMIC_SEARCH.value]
    if plan.intent is AgentIntent.NOTICE_DETAIL:
        if slots.get("noticeId") or slots.get("externalId"):
            return [ToolName.ACADEMIC_DETAIL.value]
        return [ToolName.ACADEMIC_SEARCH.value, ToolName.ACADEMIC_DETAIL.value]
    if plan.intent is AgentIntent.PLANNER_LIST:
        return [ToolName.PLANNER_QUERY.value]
    if plan.intent is AgentIntent.DEADLINE_SUMMARY:
        return [ToolName.PLANNER_QUERY.value, ToolName.DEADLINE_SUMMARY.value]
    if plan.intent is AgentIntent.SCHEDULE_ANALYSIS:
        return [ToolName.PLANNER_QUERY.value, ToolName.SCHEDULE_ANALYSIS.value]
    if plan.intent is AgentIntent.COMPOSITE_READ:
        lowered = question.casefold()
        candidates: list[str] = []
        if any(token in lowered for token in ("공지", "공지사항", "게시글")):
            candidates.append(ToolName.ACADEMIC_LIST.value)
        if any(token in lowered for token in ("시간표", "일정", "todo", "할 일", "캘린더")):
            candidates.append(ToolName.PLANNER_QUERY.value)
        return candidates
    if plan.intent is AgentIntent.SYNC_STATUS:
        return [ToolName.SYNC_STATUS.value]
    if plan.intent in {AgentIntent.TODO_UPDATE, AgentIntent.TODO_DELETE}:
        return [ToolName.TODO_RESOLVE.value, ToolName.TODO_MUTATION.value]
    if plan.intent is AgentIntent.TODO_CREATE:
        candidates = [ToolName.TODO_MUTATION.value]
        if any(slots.get(field) for field in ("date", "start", "duration", "scheduleOperation")):
            candidates.append(ToolName.SCHEDULE_MUTATION.value)
        return candidates
    if plan.intent is AgentIntent.SCHEDULE_MUTATION:
        if slots.get("todoId") or slots.get("itemId"):
            return [ToolName.SCHEDULE_MUTATION.value]
        return [ToolName.TODO_RESOLVE.value, ToolName.SCHEDULE_MUTATION.value]
    return []


def select_tools(plan: IntentPlan, state: dict[str, Any] | None = None) -> ToolPlanDecision:
    """intent 계획을 검증된 의존성 포함 도구 계획으로 변환한다."""

    # LLM이 Todo 변경과 시간표 변경을 섞어 반환해도 명시적인 domain과
    # operation을 기준으로 한 번만 canonicalize한다.
    plan = _normalize_mutation_domain(plan)
    # Some provider routers describe a new scheduled Todo as ``schedule_mutation``
    # with a PLACE action. Normalize that shape before contract validation so a
    # missing Todo id never turns a creation request into an identifier prompt.
    plan = _normalize_scheduled_create(plan, state)
    tool_candidates = [candidate.strip() for candidate in plan.tool_candidates if candidate.strip()]
    if not tool_candidates:
        tool_candidates = {
            AgentIntent.TODO_CREATE: ["todo_mutation"],
            AgentIntent.TODO_UPDATE: ["todo_resolve", "todo_mutation"],
            AgentIntent.TODO_DELETE: ["todo_resolve", "todo_mutation"],
        }.get(plan.intent, [])
    # Tool candidates are a proposal, not an execution command. Remove tools
    # that do not belong to the intent and close notice search/detail gaps here.
    tool_candidates = _normalize_tool_candidates(plan, tool_candidates)
    # Summary·analysis tools consume the snapshot produced by planner_query.
    # The LLM may mention only the final tool, so close this read dependency
    # here instead of letting the executor report a misleading dependency cycle.
    tool_candidates = _expand_read_dependencies(tool_candidates)
    if any(candidate == "assessment_dates" for candidate in tool_candidates):
        return ToolPlanDecision(
            status="deny",
            reason="assessment_dates는 강의계획서 범위 제외 도구입니다.",
        )
    if (
        any(candidate == ToolName.ACADEMIC_SEARCH.value for candidate in tool_candidates)
        and _is_generic_notice_query(plan.slots.get("query"))
    ):
        return ToolPlanDecision(
            status="clarify",
            missing_fields=["query"],
            reason="공지 검색·상세 조회에 사용할 식별 단서가 필요합니다.",
        )
    if not tool_candidates:
        return ToolPlanDecision(status="deny", reason="실행할 도구가 없습니다.")

    slots = dict(plan.slots)
    # HITL field labels use ``todoQuery`` while the resolver accepts the more
    # explicit ``targetQuery``. Keep both names compatible without exposing a
    # raw identifier requirement to the user.
    if slots.get("todoQuery") and not any(
        slots.get(field) for field in ("query", "targetQuery", "titleHint", "itemId")
    ):
        slots["targetQuery"] = slots["todoQuery"]
    todo_action: ToolOperation | None = None
    if "todo_mutation" in tool_candidates or plan.intent in {
        AgentIntent.TODO_CREATE,
        AgentIntent.TODO_UPDATE,
        AgentIntent.TODO_DELETE,
    }:
        todo_action, operation_issue = _resolve_todo_operation(plan, slots)
        if operation_issue == "missing":
            return ToolPlanDecision(
                status="clarify",
                missing_fields=["operation"],
                reason="todo_mutation 작업 유형이 필요합니다.",
            )
        if operation_issue:
            return ToolPlanDecision(status="deny", reason=operation_issue)
        # Update/delete always resolve a human-readable target before the
        # mutation call, even when the model omitted the resolver candidate.
        if todo_action in {ToolOperation.UPDATE, ToolOperation.DELETE}:
            if "todo_resolve" not in tool_candidates:
                tool_candidates.insert(0, "todo_resolve")
            if "todo_mutation" not in tool_candidates:
                tool_candidates.append("todo_mutation")
        # Keep the normalized action available to dependent schedule calls.
        slots["_todo_operation"] = todo_action.value
    slots["_tool_candidates"] = tool_candidates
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


_READ_TOOL_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "deadline_summary": (ToolName.PLANNER_QUERY.value,),
    "schedule_analysis": (ToolName.PLANNER_QUERY.value,),
}


def _is_generic_notice_query(value: Any) -> bool:
    """공지·notice 자체처럼 검색 결과를 좁히지 못하는 단서를 판별한다."""

    normalized = "".join(str(value or "").casefold().split())
    return normalized in {"공지", "공지사항", "notice", "notices", "게시글"}


def _normalize_mutation_domain(plan: IntentPlan) -> IntentPlan:
    """Todo CRUD와 시간표 이동·리사이즈 경계를 명시 필드로 통일한다."""

    slots = dict(plan.slots)
    domain = plan.mutation_domain or slots.get("mutationDomain") or slots.get("mutation_domain")
    if domain != "schedule" or plan.intent not in {
        AgentIntent.TODO_UPDATE,
        AgentIntent.TODO_CREATE,
    }:
        return plan
    slots.pop("mutationDomain", None)
    slots.pop("mutation_domain", None)
    raw_action = slots.get("scheduleOperation")
    if raw_action is None and plan.operation in {
        ToolOperation.MOVE,
        ToolOperation.RESIZE,
        ToolOperation.PLACE,
        ToolOperation.REMOVE,
    }:
        raw_action = plan.operation.value
    if raw_action is None:
        # A duration-only change is a resize; a date/start change is a move.
        raw_action = "resize" if slots.get("duration") is not None and not any(
            slots.get(key) for key in ("date", "start")
        ) else "move"
    try:
        action = ToolOperation(str(raw_action))
    except ValueError:
        return plan
    if action not in {
        ToolOperation.MOVE,
        ToolOperation.RESIZE,
        ToolOperation.PLACE,
        ToolOperation.REMOVE,
    }:
        return plan
    slots["scheduleOperation"] = action.value
    candidates = [candidate for candidate in plan.tool_candidates if candidate != ToolName.TODO_MUTATION.value]
    if ToolName.TODO_RESOLVE.value not in candidates:
        candidates.insert(0, ToolName.TODO_RESOLVE.value)
    if ToolName.SCHEDULE_MUTATION.value not in candidates:
        candidates.append(ToolName.SCHEDULE_MUTATION.value)
    return plan.model_copy(
        update={
            "intent": AgentIntent.SCHEDULE_MUTATION,
            "tool_candidates": candidates,
            "operation": action,
            "slots": slots,
        }
    )


def _normalize_tool_candidates(plan: IntentPlan, candidates: list[str]) -> list[str]:
    """후보 중복·의도 밖 resolver를 제거하고 공지 상세 의존성을 닫는다."""

    ordered: list[str] = []
    for candidate in candidates:
        if candidate not in ordered:
            ordered.append(candidate)

    # todo_resolve는 변경 대상 선택 전용이다. 단순 planner 조회에 붙은
    # provider 후보는 실제 데이터 조회와 중복되므로 CRAG에서 걸러낸다.
    if plan.intent not in {
        AgentIntent.TODO_UPDATE,
        AgentIntent.TODO_DELETE,
        AgentIntent.SCHEDULE_MUTATION,
    }:
        ordered = [candidate for candidate in ordered if candidate != ToolName.TODO_RESOLVE.value]

    slots = plan.slots or {}
    has_notice_id = bool(slots.get("noticeId") or slots.get("externalId"))
    detail_requested = plan.intent is AgentIntent.NOTICE_DETAIL or bool(
        slots.get("needsDetail") or slots.get("detailRequested") or slots.get("detail")
    )
    if detail_requested:
        # A query can only identify a detail after search. If an id was already
        # supplied, direct detail is safe and avoids an unnecessary list call.
        if not has_notice_id and slots.get("query") and ToolName.ACADEMIC_SEARCH.value not in ordered:
            ordered.insert(0, ToolName.ACADEMIC_SEARCH.value)
        if ToolName.ACADEMIC_DETAIL.value not in ordered:
            search_index = ordered.index(ToolName.ACADEMIC_SEARCH.value) + 1 if ToolName.ACADEMIC_SEARCH.value in ordered else len(ordered)
            ordered.insert(search_index, ToolName.ACADEMIC_DETAIL.value)
    elif ToolName.ACADEMIC_DETAIL.value in ordered and not has_notice_id and ToolName.ACADEMIC_SEARCH.value not in ordered and slots.get("query"):
        # Be defensive when a provider emits a bare detail candidate with a
        # human-readable query but forgets the prerequisite search.
        ordered.insert(0, ToolName.ACADEMIC_SEARCH.value)
        ordered.remove(ToolName.ACADEMIC_DETAIL.value)
        ordered.append(ToolName.ACADEMIC_DETAIL.value)
    return ordered


def _expand_read_dependencies(candidates: list[str]) -> list[str]:
    """후속 read가 요구하는 선행 도구를 순서대로 삽입하고 중복 제거한다."""

    expanded: list[str] = []
    visiting: set[str] = set()

    def visit(candidate: str) -> None:
        if candidate in expanded:
            return
        if candidate in visiting:
            # Catalog dependency cycles are a programmer error; preserving the
            # original candidate lets normal validation surface the issue.
            return
        visiting.add(candidate)
        for dependency in _READ_TOOL_DEPENDENCIES.get(candidate, ()):
            visit(dependency)
        visiting.remove(candidate)
        if candidate not in expanded:
            expanded.append(candidate)

    for candidate in candidates:
        visit(candidate)
    return expanded


def _normalize_scheduled_create(plan: IntentPlan, state: dict[str, Any] | None) -> IntentPlan:
    """새 Todo와 시각이 명확하면 create → place 두 호출 계획으로 정규화한다."""

    if plan.intent not in {AgentIntent.SCHEDULE_MUTATION, AgentIntent.TODO_CREATE}:
        return plan
    if plan.intent is AgentIntent.SCHEDULE_MUTATION and plan.operation not in {None, ToolOperation.PLACE}:
        return plan
    if plan.intent is AgentIntent.TODO_CREATE and plan.operation not in {None, ToolOperation.CREATE}:
        return plan
    slots = dict(plan.slots)
    if not slots.get("title") or any(
        slots.get(field) for field in ("todoId", "itemId", "targetQuery", "todoQuery", "titleHint")
    ):
        return plan
    question = str((state or {}).get("question") or "").strip().lower()
    if not question or not any(word in question for word in ("추가", "생성", "등록", "만들", "넣어")):
        return plan
    if slots.get("date") and not slots.get("dueDate"):
        slots["dueDate"] = slots["date"]
    # Keep the schedule action separate from the Todo CRUD operation field.
    # Providers sometimes put ``operation=place`` inside slots even though the
    # top-level operation is the Todo creation action.
    if slots.get("operation") in {ToolOperation.PLACE, ToolOperation.PLACE.value}:
        slots["scheduleOperation"] = slots.pop("operation")
    candidates = [candidate.strip() for candidate in plan.tool_candidates if candidate.strip()]
    if ToolName.SCHEDULE_MUTATION.value not in candidates:
        # A time explicitly stated in a new-item request means the user asked
        # for a timetable placement even if the provider proposed only the
        # Todo CRUD tool. Add the dependent schedule call deterministically.
        if not slots.get("start"):
            return plan
        candidates.append(ToolName.SCHEDULE_MUTATION.value)
    return plan.model_copy(update={
        "intent": AgentIntent.TODO_CREATE,
        "tool_candidates": [
            ToolName.TODO_MUTATION.value,
            *[candidate for candidate in candidates if candidate != ToolName.TODO_MUTATION.value],
        ],
        "operation": ToolOperation.CREATE,
        "slots": slots,
    })


def _spec_for_tool(
    tool_candidate: str,
    slots: dict[str, Any],
    *,
    todo_action: ToolOperation | None = None,
    plan_operation: ToolOperation | None = None,
) -> ToolCallSpec | None:
    """후보 이름 하나를 인자·의존성이 채워진 ToolCallSpec으로 만든다."""

    direct: dict[str, tuple[ToolName, ToolOperation]] = {
        "academic_list": (ToolName.ACADEMIC_LIST, ToolOperation.LIST),
        "academic_search": (ToolName.ACADEMIC_SEARCH, ToolOperation.SEARCH),
        "academic_detail": (ToolName.ACADEMIC_DETAIL, ToolOperation.DETAIL),
        "course_context": (ToolName.COURSE_CONTEXT, ToolOperation.RESOLVE),
        "planner_query": (ToolName.PLANNER_QUERY, ToolOperation.QUERY),
        "deadline_summary": (ToolName.DEADLINE_SUMMARY, ToolOperation.SUMMARIZE),
        "schedule_analysis": (ToolName.SCHEDULE_ANALYSIS, ToolOperation.ANALYZE),
        "sync_status": (ToolName.SYNC_STATUS, ToolOperation.STATUS),
        "todo_resolve": (ToolName.TODO_RESOLVE, ToolOperation.RESOLVE),
    }
    if tool_candidate in direct:
        tool_name, tool_operation = direct[tool_candidate]
        args = dict(slots)
        dependencies: list[str] = []
        if tool_candidate == "academic_detail":
            args = {key: slots[key] for key in ("noticeId", "externalId") if key in slots}
            dependencies = ["academic_search"] if "academic_search" in slots.get("_tool_candidates", []) else []
            if dependencies and not args:
                # 검색 결과가 한 건으로 좁혀지거나 후보 선택을 거친 뒤
                # executor가 실제 notice id를 주입한다.
                args["noticeId"] = "__pending_notice_id__"
        elif tool_candidate in {"deadline_summary", "schedule_analysis"}:
            dependencies = ["planner_query"]
        elif tool_candidate == "todo_resolve":
            # Composite plans may carry ``query`` for academic_search and
            # ``targetQuery`` for this resolver. They are different semantic
            # fields; never pass the notice query as the Todo search query.
            resolver_keys = (
                "targetQuery", "titleHint", "subjectHint", "dateHint",
                "folderHint", "itemId", "topK",
            )
            args = {key: slots[key] for key in resolver_keys if key in slots}
            if not args.get("targetQuery") and slots.get("query"):
                # Backward compatibility for single-domain resolver plans
                # that still use the older generic ``query`` slot.
                args["query"] = slots["query"]
        return ToolCallSpec(tool=tool_name, operation=tool_operation, args=args, depends_on=dependencies)

    if tool_candidate == "todo_mutation":
        # The action was resolved from the explicit LLM field or intent before
        # reaching this point. Never fall back to create for an absent action.
        if todo_action is None:
            return None
        dependencies = ["todo_resolve"] if (
            todo_action in {ToolOperation.UPDATE, ToolOperation.DELETE}
            and "todo_resolve" in slots.get("_tool_candidates", [])
            and not slots.get("itemId")
        ) else []
        return ToolCallSpec(
            tool=ToolName.TODO_MUTATION,
            operation=todo_action,
            args=dict(slots),
            depends_on=dependencies,
        )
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
            elif "todo_resolve" in slots.get("_tool_candidates", []):
                dependencies = ["todo_resolve"]
        if action in {ToolOperation.RESIZE, ToolOperation.REMOVE} and not slots.get("todoId"):
            if "todo_resolve" in slots.get("_tool_candidates", []):
                dependencies = ["todo_resolve"]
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
    """문자열 작업을 허용된 enum으로 바꾸고 잘못된 값은 안전한 기본값으로 보낸다."""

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
    """Todo CRUD 작업을 해석하되 누락을 조용히 create로 바꾸지 않는다."""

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
    """계약 검증용 dependency placeholder를 넣고 실제 runtime 인자는 보존한다."""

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
    if (
        spec.tool is ToolName.SCHEDULE_MUTATION
        and spec.operation in {
            ToolOperation.MOVE,
            ToolOperation.RESIZE,
            ToolOperation.REMOVE,
        }
        and not args.get("todoId")
        and "todo_resolve" in slots.get("_tool_candidates", [])
    ):
        # Existing scheduled Todo IDs are injected after the resolver/HITL step.
        args["todoId"] = "__pending_todo_id__"
    if (
        spec.tool is ToolName.TODO_MUTATION
        and spec.operation in {ToolOperation.UPDATE, ToolOperation.DELETE}
        and not args.get("itemId")
        and "todo_resolve" in slots.get("_tool_candidates", [])
    ):
        # Candidate selection supplies the real id after HITL. This placeholder
        # lets CRAG validate the mutation contract without asking for a UUID.
        args["itemId"] = "__pending_todo_id__"
    return spec.model_copy(update={"args": args})


def _merge_state_slots(calls: list[ToolCallSpec], state: dict[str, Any]) -> list[ToolCallSpec]:
    """이전 HITL 체크포인트의 slot을 새 호출 인자에 다시 합친다."""

    prior = state.get("extracted_slots", {}) or {}
    merged: list[ToolCallSpec] = []
    for call in calls:
        args = dict(prior)
        args.update(call.args)
        merged.append(call.model_copy(update={"args": args}))
    return merged
