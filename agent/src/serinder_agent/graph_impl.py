"""Serinder 다중 도구 학업 Agent의 LangGraph orchestration.

그래프는 ``라우팅 → Tool-CRAG 선택 → read 실행 → HITL 승인 → mutation →
검증 → 응답`` 단계를 분리한다. Java 백엔드가 원본 데이터의 source of truth이고,
이 모듈은 호출 순서·체크포인트·분기만 조정한다.

읽기 도구는 의존성이 없는 같은 wave에서 병렬 실행하고, 생성 후 배치처럼
앞선 결과가 필요한 쓰기는 순차 실행한다. ``interrupt``로 멈춘 상태도
MemorySaver가 thread별로 보존해 다음 요청에서 이어갈 수 있다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol
import uuid

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import interrupt

from .backend_client import BackendError
from .contracts import TOOL_CONTRACTS
from .crag import _TODO_INTENT_OPERATIONS, select_tools
from .date_resolution import DateResolutionError, resolve_date_spec
from .date_range import SEOUL, resolve_planner_range
from .formatters import format_state_response
from .models import (
    AgentIntent,
    AgentResponse,
    DateSpec,
    HITLReinterpretRequest,
    HITLReinterpretation,
    IntentPlan,
    PendingAction,
    RouteDecision,
    ToolCallSpec,
    ToolName,
    ToolOperation,
    ToolPlan,
)
from .router import (
    FallbackQuestionRouter,
    fallback_intent_plan,
    supplement_intent_plan,
)
from .tools import AgentTools, create_agent_tools
from .utils import safe_error_message


logger = logging.getLogger(__name__)
DEFAULT_CHECKPOINTER = MemorySaver()


class QuestionRouter(Protocol):
    """그래프가 요구하는 LLM/fallback 라우터 최소 인터페이스."""

    async def plan(
        self,
        question: str,
        *,
        history: list[Any] | None = None,
        now: datetime | None = None,
    ) -> IntentPlan:
        """구조화된 다중 도구 계획을 반환한다."""

    async def reinterpret(self, request: HITLReinterpretRequest) -> HITLReinterpretation:
        """중단된 계획 문맥과 HITL 답변 하나를 재해석한다."""

    async def classify(self, question: str) -> RouteDecision:
        """레거시 호출자가 사용할 단일 intent 결과를 반환한다."""


class AgentState(MessagesState, total=False):
    """대화 메시지와 각 그래프 노드가 공유하는 직렬화 가능한 상태."""

    # 입력·라우팅 계획: extract_plan과 select_plan이 채운다.
    question: str
    # 요청 시각과 DB에서 복원한 이전 대화는 router 문맥용 transient state다.
    request_now: datetime
    conversation_history: list[Any]
    request_message_id: str
    intent: AgentIntent
    router_source: str
    hitl_reinterpret_source: str | None
    intent_plan: IntentPlan
    tool_plan: ToolPlan
    crag_status: str
    crag_reason: str | None
    extracted_slots: dict[str, Any]
    missing_fields: list[str]
    ambiguous_fields: list[str]
    todo_selection_status: str
    notice_selection_status: str | None
    # 실행·검증 결과: read wave와 write 승인 이후 노드가 누적한다.
    tool_results: dict[str, Any]
    tool_errors: dict[str, str]
    mutation_results: list[dict[str, Any]]
    verification: dict[str, Any]
    evidence: list[dict[str, Any]]
    approval_state: str | None
    # interrupt가 발생했을 때 프론트가 표시할 대기 정보다.
    pending_action: PendingAction | None
    data: Any
    error_code: str | None
    response: AgentResponse


# read는 조회만 수행하므로 같은 wave에서 안전하게 병렬화할 수 있다.
READ_TOOL_NAMES = {
    tool_name for tool_name, contract in TOOL_CONTRACTS.items() if contract.read_only
}
# write는 사용자 승인 뒤에만 실행하고, 생성→배치처럼 순서를 보존한다.
WRITE_TOOL_NAMES = {
    tool_name for tool_name, contract in TOOL_CONTRACTS.items() if not contract.read_only
}


def build_graph(
    client,
    cookie: str,
    router: QuestionRouter | None = None,
    checkpointer=None,
):
    """한 인증 세션에 사용할 StateGraph를 조립하고 compile한다."""

    # The FastAPI app injects the configured LLM router. Direct library callers
    # and tests stay deterministic unless they explicitly provide a router.
    active_router = router or FallbackQuestionRouter()
    active_tools: AgentTools = create_agent_tools(client, cookie)
    saver = checkpointer if checkpointer is not None else DEFAULT_CHECKPOINTER

    # 1) 모델 또는 fallback router가 자연어를 IntentPlan으로 바꾼다.
    async def extract_plan(state: AgentState) -> dict[str, Any]:
        """가능하면 LLM router를 사용하고 기존 classifier API도 호환한다."""

        try:
            planner = getattr(active_router, "plan", None)
            if planner is not None:
                try:
                    raw = await planner(
                        state["question"],
                        history=state.get("conversation_history", []),
                        now=state.get("request_now"),
                    )
                except TypeError:
                    # Existing injected routers in integrations may still expose
                    # the original one-argument protocol.
                    raw = await planner(state["question"])
                plan = raw if isinstance(raw, IntentPlan) else IntentPlan.model_validate(raw)
            else:
                decision = await active_router.classify(state["question"])
                plan = _intent_plan_from_decision(decision, state["question"])
        except Exception as exc:
            # A provider/schema outage must degrade to the conservative local router.
            logger.warning("Agent plan failed; using fallback: %s", type(exc).__name__)
            plan = fallback_intent_plan(state["question"])
        # LLM structured output can omit values that are explicit in the
        # original sentence. Deterministically fill only those safe, inferable
        # slots before Tool-CRAG validates the plan.
        plan = supplement_intent_plan(
            plan,
            state["question"],
            now=state.get("request_now"),
        )
        logger.info(
            "agent-plan stage=extract result=success intent=%s source=%s toolCandidates=%s operation=%s slots=%s question=%s",
            plan.intent.value,
            plan.source,
            plan.tool_candidates,
            plan.operation.value if plan.operation else "",
            _safe_log_value(plan.slots),
            _safe_log_value(state["question"]),
        )
        return {
            "intent": plan.intent,
            "router_source": plan.source,
            "intent_plan": plan,
            "extracted_slots": dict(plan.slots),
        }

    # 2) LLM 제안을 고정 계약으로 재검증해 실제 호출 목록을 만든다.
    def select_plan(state: AgentState) -> dict[str, Any]:
        """CRAG가 필드를 검증하고 고정 도구 catalog에서만 호출을 만든다."""

        plan = state.get("intent_plan") or IntentPlan(intent=AgentIntent.UNSUPPORTED)
        decision = select_tools(plan, state)
        update: dict[str, Any] = {
            "crag_status": decision.status,
            "crag_reason": decision.reason,
            "tool_plan": decision.tool_plan,
            "missing_fields": decision.missing_fields,
            "ambiguous_fields": decision.ambiguous_fields,
        }
        if decision.status == "clarify":
            question = _clarification_question(decision.missing_fields, decision.ambiguous_fields)
            update["pending_action"] = PendingAction(
                kind="fields",
                question=question,
                tool_plan=decision.tool_plan,
                payload={"fields": decision.missing_fields, "ambiguous": decision.ambiguous_fields},
            )
        logger.info(
            "agent-crag stage=select result=%s intent=%s toolCandidates=%s operation=%s selected=%s filtered=%s missing=%s ambiguous=%s reason=%s",
            decision.status,
            plan.intent.value,
            plan.tool_candidates,
            plan.operation.value if plan.operation else "",
            [call.tool.value for call in decision.tool_plan.calls],
            [
                candidate
                for candidate in plan.tool_candidates
                if candidate not in {call.tool.value for call in decision.tool_plan.calls}
            ],
            decision.missing_fields,
            decision.ambiguous_fields,
            _safe_log_value(decision.reason),
        )
        return update

    # 3) 수정·삭제 대상은 후보를 보여주고 사용자의 선택을 받아야 한다.
    async def select_todo_target(state: AgentState) -> dict[str, Any]:
        """수정·삭제 쓰기 전에 순위가 매겨진 Todo 후보에서 선택을 받는다."""

        resolver_result = state.get("tool_results", {}).get(ToolName.TODO_RESOLVE.value, {})
        raw_candidates = resolver_result.get("candidates", []) if isinstance(resolver_result, dict) else []
        candidates = [item for item in raw_candidates if isinstance(item, dict)]
        public_candidates = [_public_todo_candidate(item) for item in candidates[:5]]
        question = (
            "수정하거나 삭제할 Todo를 선택해 주세요. 번호를 입력하거나 제목·과목 단서를 더 알려주세요."
            if public_candidates
            else "일치하는 Todo를 찾지 못했어요. 제목이나 과목 단서를 더 알려주세요."
        )
        logger.info(
            "agent-hitl stage=todo-selection status=waiting candidateCount=%s options=%s",
            len(candidates),
            _safe_log_value(public_candidates),
        )
        value = interrupt({
            "type": "todo_selection",
            "selectionType": "todo",
            "question": question,
            "candidates": public_candidates,
        })
        selected = _select_todo_candidate(value, candidates)
        if selected is not None:
            selected_id = str(selected.get("id") or selected.get("itemId"))
            calls = []
            needs_schedule_start = False
            for call in state.get("tool_plan", ToolPlan()).calls:
                if call.tool is ToolName.TODO_MUTATION:
                    args = dict(call.args)
                    args["itemId"] = selected_id
                    args["_selectedTodoTitle"] = selected.get("title")
                    calls.append(call.model_copy(update={"args": args}))
                elif call.tool is ToolName.SCHEDULE_MUTATION:
                    args = dict(call.args)
                    args["todoId"] = selected_id
                    args["_selectedTodoTitle"] = selected.get("title")
                    if call.operation is ToolOperation.RESIZE:
                        # ``startsAt`` is the Todo deadline/all-day anchor in the
                        # Java response. Only ``plannedStartAt`` represents the
                        # actual timetable block to resize.
                        selected_start = selected.get("plannedStartAt")
                        if selected_start:
                            # Resize changes only the end; keep the existing
                            # start so the backend can calculate a valid range.
                            args["start"] = selected_start
                        else:
                            needs_schedule_start = True
                    calls.append(call.model_copy(update={"args": args}))
                else:
                    calls.append(call)
            plan = state.get("intent_plan")
            updated_plan = plan
            slots: dict[str, Any] = {}
            if plan is not None:
                slots = dict(plan.slots)
                slots["itemId"] = selected_id
                if any(call.tool is ToolName.SCHEDULE_MUTATION for call in calls):
                    # Preserve the selected target across a follow-up start
                    # HITL round when the Todo has not been placed yet.
                    slots["todoId"] = selected_id
                slots["_selectedTodoId"] = selected_id
                # Keep the selected Todo context while the user describes a
                # change in natural language (for example, "하루 미뤄줘").
                # The context is internal and never exposed as a required id.
                selected_date = selected.get("scheduledDate") or selected.get("date")
                if not selected_date:
                    for key in ("startsAt", "plannedStartAt", "endsAt", "plannedEndAt"):
                        value = selected.get(key)
                        if value:
                            selected_date = str(value)[:10]
                            break
                if selected_date:
                    slots["_selectedTodoDate"] = str(selected_date)[:10]
                if selected.get("plannedStartAt"):
                    slots["_selectedTodoStartsAt"] = selected.get("plannedStartAt")
                if selected.get("plannedEndAt"):
                    slots["_selectedTodoEndsAt"] = selected.get("plannedEndAt")
                if selected.get("title"):
                    slots["_selectedTodoTitle"] = selected.get("title")
                selected_subject = selected.get("subject") or selected.get("courseName")
                if selected_subject:
                    slots["_selectedTodoSubject"] = selected_subject
                updated_plan = plan.model_copy(update={"slots": slots})
            logger.info(
                "agent-hitl stage=todo-selection status=selected choice=%s title=%s",
                selected.get("choice"),
                _safe_log_value(selected.get("title")),
            )
            if needs_schedule_start:
                question = "아직 시간표에 배치되지 않은 Todo예요. 시작 시각을 알려주세요. 예: 오전 10시"
                return {
                    "tool_plan": ToolPlan(calls=calls),
                    "intent_plan": updated_plan,
                    "extracted_slots": slots,
                    "todo_selection_status": "selected",
                    "crag_status": "clarify",
                    "missing_fields": ["start"],
                    "pending_action": PendingAction(
                        kind="fields",
                        question=question,
                        tool_plan=ToolPlan(calls=calls),
                        payload={"fields": ["start"]},
                    ),
                }
            if any(
                call.tool is ToolName.TODO_MUTATION
                and call.operation is ToolOperation.UPDATE
                and not _has_todo_changes(call.args)
                for call in calls
            ):
                question = "선택한 Todo에서 수정할 내용을 알려주세요."
                return {
                    "tool_plan": ToolPlan(calls=calls),
                    "intent_plan": updated_plan,
                    "extracted_slots": slots,
                    "todo_selection_status": "selected",
                    "crag_status": "clarify",
                    "missing_fields": ["changes"],
                    "pending_action": PendingAction(
                        kind="fields",
                        question=question,
                        tool_plan=ToolPlan(calls=calls),
                        payload={"fields": ["changes"]},
                    ),
                }
            return {
                "tool_plan": ToolPlan(calls=calls),
                "intent_plan": updated_plan,
                "extracted_slots": slots,
                "todo_selection_status": "selected",
                "pending_action": None,
            }

        # A non-matching reply is treated as a better search clue. The same
        # mutation operation is retained, while only the resolver call reruns.
        plan = state.get("intent_plan")
        existing_slots = dict(plan.slots) if plan is not None else {}
        reinterpreted, reinterpret_source, _ = await _reinterpret_hitl(
            active_router,
            state,
            ["targetQuery"],
            value,
            existing_slots,
        )
        clue = str(reinterpreted.get("targetQuery") or _selection_text(value)).strip()
        calls = []
        for call in state.get("tool_plan", ToolPlan()).calls:
            if call.tool is ToolName.TODO_RESOLVE:
                args = dict(call.args)
                args["query"] = clue
                args.pop("targetQuery", None)
                calls.append(call.model_copy(update={"args": args}))
            else:
                calls.append(call)
        updated_plan = plan
        slots = existing_slots
        if clue:
            slots["targetQuery"] = clue
        if plan is not None:
            updated_plan = plan.model_copy(update={"slots": slots})
        logger.info(
            "agent-hitl stage=todo-selection status=retry-search source=%s clue=%s",
            reinterpret_source,
            _safe_log_value(clue),
        )
        return {
            "tool_plan": ToolPlan(calls=calls),
            "intent_plan": updated_plan,
            "extracted_slots": slots,
            "tool_results": {},
            "tool_errors": {},
            "data": None,
            "evidence": [],
            "todo_selection_status": "retry_search",
            "hitl_reinterpret_source": reinterpret_source,
            "pending_action": None,
        }

    # 검색 결과가 여러 공지일 때만 상세 원문 대상으로 하나를 선택한다.
    async def select_notice_target(state: AgentState) -> dict[str, Any]:
        """academic_search 후보에서 상세 조회할 공지를 선택받는다."""

        raw_candidates = _notice_candidates(state.get("tool_results", {}).get(ToolName.ACADEMIC_SEARCH.value))
        public_candidates = [_public_notice_candidate(item) for item in raw_candidates[:5]]
        while True:
            value = interrupt({
                "type": "notice_selection",
                "selectionType": "notice",
                "question": "상세히 볼 공지를 선택해 주세요. 번호나 공지 제목을 입력해 주세요.",
                "candidates": public_candidates,
            })
            selected = _select_notice_candidate(value, raw_candidates)
            if selected is None:
                logger.info("agent-hitl stage=notice-selection status=retry")
                continue
            selected_id = str(selected.get("id") or selected.get("externalId") or "")
            calls: list[ToolCallSpec] = []
            for call in state.get("tool_plan", ToolPlan()).calls:
                if call.tool is ToolName.ACADEMIC_DETAIL:
                    args = dict(call.args)
                    args.pop("noticeId", None)
                    args.pop("externalId", None)
                    args["noticeId"] = selected_id
                    calls.append(call.model_copy(update={"args": args}))
                else:
                    calls.append(call)
            logger.info(
                "agent-hitl stage=notice-selection status=selected choice=%s title=%s",
                selected.get("choice"),
                _safe_log_value(selected.get("title")),
            )
            return {
                "tool_plan": ToolPlan(calls=calls),
                "notice_selection_status": "selected",
                "pending_action": None,
            }

    # 4) 누락 필드는 interrupt로 묻고, 답변은 LLM 재해석 후 CRAG로 되돌린다.
    async def ask_fields(state: AgentState) -> dict[str, Any]:
        """HITL에서 멈춘 뒤 입력 값을 같은 계획에 합친다."""

        pending = state.get("pending_action")
        fields = list(state.get("missing_fields", []))
        input_schema = _input_schema(fields)
        logger.info("agent-hitl stage=fields status=waiting fields=%s", fields)
        value = interrupt({
            "type": "fields",
            "question": pending.question if pending else _clarification_question(fields, []),
            "fields": fields,
            "ambiguousFields": state.get("ambiguous_fields", []),
            "inputSchema": input_schema,
        })
        plan = state.get("intent_plan") or IntentPlan(intent=AgentIntent.UNSUPPORTED)
        slots = dict(plan.slots)
        # Let the LLM reinterpret a natural-language answer with the suspended
        # question and selected Todo context. The deterministic parser remains
        # a narrow fallback for provider outages or offline routers.
        llm_slots, reinterpret_source, unresolved = await _reinterpret_hitl(
            active_router,
            state,
            fields,
            value,
            slots,
        )
        fallback_slots = _resume_slots(value, fields, slots)
        slots.update(fallback_slots)
        slots.update(llm_slots)
        remaining_fields = _remaining_hitl_fields(fields, slots)
        updated_plan = plan.model_copy(update={"slots": slots})
        logger.info(
            "agent-hitl stage=fields status=received source=%s values=%s unresolved=%s remaining=%s",
            reinterpret_source,
            _safe_log_value(slots),
            unresolved,
            remaining_fields,
        )
        return {
            "intent_plan": updated_plan,
            "extracted_slots": slots,
            "missing_fields": remaining_fields,
            "pending_action": None,
            "hitl_reinterpret_source": reinterpret_source,
        }

    # 5) 독립 read를 wave 단위로 병렬 실행하고 dependency가 있는 read는 다음 wave로 미룬다.
    async def execute_reads(state: AgentState) -> dict[str, Any]:
        """독립 read는 병렬, dependency chain은 순서대로 실행한다."""

        calls = [
            call for call in state.get("tool_plan", ToolPlan()).calls
            if call.tool in READ_TOOL_NAMES
        ]
        logger.info(
            "agent-execution stage=start kind=read planned=%s",
            [call.tool.value for call in calls],
        )
        # Re-entry after a notice candidate selection keeps the already fetched
        # search result and executes only the dependent detail call.
        results: dict[str, Any] = dict(state.get("tool_results", {}) or {})
        errors: dict[str, str] = dict(state.get("tool_errors", {}) or {})
        trace_messages: list[ToolMessage] = []
        remaining = [
            call
            for call in calls
            if call.tool.value not in results and call.tool.value not in errors
        ]
        wave = 0

        while remaining:
            ready = [
                call for call in remaining
                if all(dep in results or dep in errors for dep in call.depends_on)
            ]
            if not ready:
                for call in remaining:
                    errors[call.tool.value] = "DEPENDENCY_CYCLE"
                break

            # All ready calls have no unresolved dependency and can share one gather.
            wave += 1
            logger.info(
                "agent-execution stage=wave kind=read wave=%s ready=%s dependencies=%s",
                wave,
                [call.tool.value for call in ready],
                {call.tool.value: call.depends_on for call in ready if call.depends_on},
            )
            # A detail call without an id must wait for a human choice when
            # search returns multiple notices. A single match is injected by
            # _tool_args and proceeds without an extra interrupt.
            notice_candidates = _notice_candidates(results.get(ToolName.ACADEMIC_SEARCH.value))
            if any(
                call.tool is ToolName.ACADEMIC_DETAIL
                and _is_pending_notice_id(call)
                and len(notice_candidates) > 1
                for call in ready
            ):
                logger.info(
                    "agent-hitl stage=notice-selection status=waiting candidateCount=%s",
                    len(notice_candidates),
                )
                return {
                    "tool_results": results,
                    "tool_errors": errors,
                    "data": _aggregate_data(results),
                    "evidence": _collect_evidence(results),
                    "notice_selection_status": "pending",
                    # Preserve the search trace even though execution pauses
                    # before the dependent detail call; chat history should
                    # explain why the candidate picker appeared.
                    "messages": trace_messages,
                }
            outcomes = await asyncio.gather(
                *[_invoke_read(call, active_tools, results) for call in ready],
                return_exceptions=True,
            )
            for call, outcome in zip(ready, outcomes):
                key = call.tool.value
                if isinstance(outcome, Exception):
                    errors[key] = _error_code(outcome)
                    trace_messages.append(_tool_trace_message(call, {"errorCode": errors[key]}, wave=wave))
                elif outcome[0]:
                    results[key] = outcome[1]
                    trace_messages.append(_tool_trace_message(call, outcome[1], wave=wave))
                else:
                    errors[key] = outcome[1]
                    trace_messages.append(_tool_trace_message(call, {"errorCode": errors[key]}, wave=wave))
                remaining.remove(call)

        logger.info(
            "agent-execution stage=summary kind=read success=%s failed=%s waves=%s",
            sorted(results),
            errors,
            wave,
        )
        return {
            "tool_results": results,
            "tool_errors": errors,
            "data": _aggregate_data(results),
            "evidence": _collect_evidence(results),
            "messages": trace_messages,
            "notice_selection_status": None,
        }

    # 6) 쓰기 전에 실제 변경 내용을 미리보기로 만들고 명시 승인을 받는다.
    def draft_mutation(state: AgentState) -> dict[str, Any]:
        """전체 write 미리보기를 보여주고 명시 승인을 기다린다."""

        calls = [
            call for call in state.get("tool_plan", ToolPlan()).calls
            if call.tool in WRITE_TOOL_NAMES
        ]
        preview = [_write_preview(call) for call in calls]
        logger.info("agent-hitl stage=approval status=waiting actions=%s", _safe_log_value(preview))
        while True:
            answer = interrupt({
                "type": "approval",
                "question": "다음 변경을 적용할까요? 승인 또는 취소를 입력해 주세요.",
                "actions": preview,
            })
            decision = _approval_value(answer)
            if decision is not None:
                break
        if decision:
            approval_state = "approved"
        else:
            approval_state = "rejected"
        logger.info("agent-hitl stage=approval status=%s", approval_state)
        return {
            "approval_state": approval_state,
        }

    # 7) 승인된 write만 순차 적용한다. 이전 호출 결과가 다음 호출의 id가 될 수 있다.
    async def apply_mutations(state: AgentState) -> dict[str, Any]:
        """승인된 write를 순차 실행하고 생성 Todo id를 다음 호출에 전달한다."""

        calls = [
            call for call in state.get("tool_plan", ToolPlan()).calls
            if call.tool in WRITE_TOOL_NAMES
        ]
        results: list[dict[str, Any]] = []
        trace_messages: list[ToolMessage] = []
        created_id: str | None = None
        for call in calls:
            if (
                call.tool is ToolName.SCHEDULE_MUTATION
                and ToolName.TODO_MUTATION.value in call.depends_on
                and not created_id
            ):
                # Never send a schedule request with an empty id after a
                # failed create. Keep the dependency failure explicit in both
                # the response metadata and the terminal trace.
                results.append({
                    "tool": call.tool.value,
                    "operation": call.operation.value,
                    "ok": False,
                    "errorCode": "DEPENDENCY_FAILED",
                })
                trace_messages.append(_tool_trace_message(call, {"errorCode": "DEPENDENCY_FAILED"}))
                _log_tool_end(
                    call,
                    kind="write",
                    result="skipped",
                    error_code="DEPENDENCY_FAILED",
                )
                continue
            args = _tool_args(call, state.get("tool_results", {}), created_id=created_id)
            tool = getattr(active_tools, call.tool.value)
            _log_tool_start(call, args, kind="write")
            try:
                output = await tool.ainvoke(args)
                results.append({
                    "tool": call.tool.value,
                    "operation": call.operation.value,
                    "ok": True,
                    "data": output,
                })
                trace_messages.append(_tool_trace_message(call, output))
                if call.tool is ToolName.TODO_MUTATION and call.operation.value == "create":
                    created_id = _result_identifier(output)
                _log_tool_end(
                    call,
                    kind="write",
                    result="success",
                    summary=_summarize_tool_output(output),
                )
            except BackendError as exc:
                results.append({
                    "tool": call.tool.value,
                    "operation": call.operation.value,
                    "ok": False,
                    "errorCode": exc.code,
                })
                trace_messages.append(_tool_trace_message(call, {"errorCode": exc.code}))
                _log_tool_end(call, kind="write", result="failed", error_code=exc.code)
            except Exception as exc:
                logger.exception("mutation tool failed: %s", type(exc).__name__)
                results.append({
                    "tool": call.tool.value,
                    "operation": call.operation.value,
                    "ok": False,
                    "errorCode": "AGENT_TOOL_ERROR",
                })
                trace_messages.append(_tool_trace_message(call, {"errorCode": "AGENT_TOOL_ERROR"}))
                _log_tool_end(call, kind="write", result="failed", error_code="AGENT_TOOL_ERROR")
        logger.info(
            "agent-execution stage=summary kind=write success=%s failed=%s",
            [item["tool"] for item in results if item.get("ok")],
            [
                {"tool": item.get("tool"), "errorCode": item.get("errorCode")}
                for item in results
                if not item.get("ok")
            ],
        )
        return {"mutation_results": results, "messages": trace_messages}

    # 8) 저장 결과를 확인한 뒤에만 성공 응답을 허용한다.
    def verify_results(state: AgentState) -> dict[str, Any]:
        """성공이라고 말하기 전에 결정론적 post-write 검증을 수행한다."""

        mutations = state.get("mutation_results", [])
        checks = [
            {
                "tool": item.get("tool"),
                "operation": item.get("operation"),
                "passed": bool(item.get("ok")),
            }
            for item in mutations
        ]
        passed = bool(checks) and all(item["passed"] for item in checks)
        logger.info(
            "agent-verify stage=write result=%s checks=%s",
            "passed" if passed else "failed",
            checks,
        )
        return {"verification": {"status": "passed" if passed else "failed", "checks": checks}}

    # 9) 프론트엔드가 이해하는 AgentResponse로 마지막 변환을 한다.
    def format_result(state: AgentState) -> dict[str, Any]:
        """도구 결과와 검증 metadata를 안정적인 API envelope로 변환한다."""

        response = format_state_response(state)
        message_id = state.get("request_message_id") or uuid.uuid4().hex
        # 최종 답변도 MessagesState에 남겨 같은 thread의 후속 질문과
        # SQLite chat store가 human/tool/ai 순서를 복원할 수 있게 한다.
        assistant_message = AIMessage(
            id=f"ai:{message_id}",
            content=response.answer,
            name="Serinder AI",
            additional_kwargs={"response": response.model_dump(mode="json", by_alias=True)},
        )
        return {"response": response, "messages": [assistant_message]}

    def route_after_selection(state: AgentState) -> str:
        """CRAG 상태와 호출 종류에 따라 다음 그래프 노드를 선택한다."""

        if state.get("crag_status") == "clarify":
            return "ask_fields"
        if state.get("crag_status") != "allow":
            return "format_result"
        calls = state.get("tool_plan", ToolPlan()).calls
        if any(call.tool in READ_TOOL_NAMES for call in calls):
            return "execute_reads"
        if any(call.tool in WRITE_TOOL_NAMES for call in calls):
            return "draft_mutation"
        return "format_result"

    def route_after_reads(state: AgentState) -> str:
        """read 결과 뒤 Todo 선택·쓰기 승인·최종 응답 중 하나로 보낸다."""

        if state.get("notice_selection_status") == "pending":
            return "select_notice_target"
        if state.get("tool_errors", {}).get(ToolName.TODO_RESOLVE.value):
            return "format_result"
        if _requires_todo_selection(state):
            return "select_todo_target"
        if any(call.tool in WRITE_TOOL_NAMES for call in state.get("tool_plan", ToolPlan()).calls):
            return "draft_mutation"
        return "format_result"

    def route_after_todo_selection(state: AgentState) -> str:
        """후보 선택 결과가 재검색인지 선택 완료인지 분기한다."""

        if state.get("crag_status") == "clarify":
            return "ask_fields"
        if state.get("crag_status") == "deny":
            return "format_result"
        status = state.get("todo_selection_status")
        if status == "selected":
            return "draft_mutation"
        if status == "retry_search":
            return "execute_reads"
        return "select_todo_target"

    def route_after_approval(state: AgentState) -> str:
        """승인일 때만 apply_mutations로 진입시키고, 나머지는 종료한다."""

        return "apply_mutations" if state.get("approval_state") == "approved" else "format_result"

    # 노드 등록과 edge 선언은 위의 함수들을 실제 실행 그래프로 연결하는
    # 유일한 조립 구간이다. 이 아래에는 업무 로직을 넣지 않는다.
    builder = StateGraph(AgentState)
    builder.add_node("extract_plan", extract_plan)
    builder.add_node("select_tools", select_plan)
    builder.add_node("ask_fields", ask_fields)
    builder.add_node("execute_reads", execute_reads)
    builder.add_node("select_notice_target", select_notice_target)
    builder.add_node("select_todo_target", select_todo_target)
    builder.add_node("draft_mutation", draft_mutation)
    builder.add_node("apply_mutations", apply_mutations)
    builder.add_node("verify_results", verify_results)
    builder.add_node("format_result", format_result)
    builder.add_edge(START, "extract_plan")
    builder.add_edge("extract_plan", "select_tools")
    builder.add_conditional_edges(
        "select_tools",
        route_after_selection,
        {
            "ask_fields": "ask_fields",
            "execute_reads": "execute_reads",
            "draft_mutation": "draft_mutation",
            "format_result": "format_result",
        },
    )
    builder.add_edge("ask_fields", "select_tools")
    builder.add_conditional_edges(
        "execute_reads",
        route_after_reads,
        {
            "select_notice_target": "select_notice_target",
            "select_todo_target": "select_todo_target",
            "draft_mutation": "draft_mutation",
            "format_result": "format_result",
        },
    )
    builder.add_edge("select_notice_target", "execute_reads")
    builder.add_conditional_edges(
        "select_todo_target",
        route_after_todo_selection,
        {
            "select_todo_target": "select_todo_target",
            "execute_reads": "execute_reads",
            "draft_mutation": "draft_mutation",
            "ask_fields": "ask_fields",
        },
    )
    builder.add_conditional_edges(
        "draft_mutation",
        route_after_approval,
        {"apply_mutations": "apply_mutations", "format_result": "format_result"},
    )
    builder.add_edge("apply_mutations", "verify_results")
    builder.add_edge("verify_results", "format_result")
    builder.add_edge("format_result", END)
    return builder.compile(checkpointer=saver)


async def _invoke_read(
    call: ToolCallSpec,
    active_tools: AgentTools,
    results: dict[str, Any],
) -> tuple[bool, Any]:
    """도구 호출 인자를 만들고 read 결과·실패 코드를 공통 형태로 반환한다."""

    tool = getattr(active_tools, call.tool.value)
    args = _tool_args(call, results)
    _log_tool_start(call, args, kind="read")
    if call.tool is ToolName.ACADEMIC_DETAIL and not any(
        args.get(key) not in (None, "", "__pending_notice_id__")
        for key in ("noticeId", "externalId")
    ):
        _log_tool_end(call, kind="read", result="failed", error_code="NOTICE_NOT_FOUND")
        return False, "NOTICE_NOT_FOUND"
    try:
        output = await tool.ainvoke(args)
        _log_tool_end(
            call,
            kind="read",
            result="success",
            summary=_summarize_tool_output(output),
        )
        return True, output
    except BackendError as exc:
        _log_tool_end(call, kind="read", result="failed", error_code=exc.code)
        return False, exc.code
    except Exception as exc:
        logger.exception("read tool failed: %s", type(exc).__name__)
        _log_tool_end(call, kind="read", result="failed", error_code="AGENT_TOOL_ERROR")
        return False, "AGENT_TOOL_ERROR"


def _tool_trace_message(call: ToolCallSpec, output: Any, *, wave: int | None = None) -> ToolMessage:
    """도구 결과를 MessagesState와 영구 chat store가 함께 읽는 메시지로 만든다."""

    payload = {
        "tool": call.tool.value,
        "operation": call.operation.value,
        "wave": wave,
        "result": output,
    }
    return ToolMessage(
        id=f"tool:{uuid.uuid4().hex}",
        content=_json_message_content(payload),
        name=call.tool.value,
        tool_call_id=f"tool-call:{uuid.uuid4().hex}",
        additional_kwargs={"result": output, "tool": call.tool.value, "operation": call.operation.value},
    )


def _json_message_content(value: Any) -> str:
    """메시지 content를 항상 JSON 문자열로 직렬화한다."""

    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(value)


def _intent_plan_from_decision(decision: RouteDecision, question: str) -> IntentPlan:
    """레거시 단일 intent 결과를 새 다중 도구 계획으로 승격한다."""

    defaults = {
        AgentIntent.NOTICE_LIST: [ToolName.ACADEMIC_LIST.value],
        AgentIntent.NOTICE_SEARCH: [ToolName.ACADEMIC_SEARCH.value],
        AgentIntent.NOTICE_DETAIL: [ToolName.ACADEMIC_DETAIL.value],
        AgentIntent.PLANNER_LIST: [ToolName.PLANNER_QUERY.value],
        AgentIntent.DEADLINE_SUMMARY: [ToolName.PLANNER_QUERY.value, ToolName.DEADLINE_SUMMARY.value],
        AgentIntent.SCHEDULE_ANALYSIS: [ToolName.PLANNER_QUERY.value, ToolName.SCHEDULE_ANALYSIS.value],
        AgentIntent.TODO_CREATE: [ToolName.TODO_MUTATION.value],
        AgentIntent.TODO_UPDATE: [ToolName.TODO_RESOLVE.value, ToolName.TODO_MUTATION.value],
        AgentIntent.TODO_DELETE: [ToolName.TODO_RESOLVE.value, ToolName.TODO_MUTATION.value],
        AgentIntent.SCHEDULE_MUTATION: [ToolName.SCHEDULE_MUTATION.value],
    }
    if decision.intent is AgentIntent.COMPOSITE_READ:
        return fallback_intent_plan(question)
    operation = _TODO_INTENT_OPERATIONS.get(decision.intent)
    return IntentPlan(
        intent=decision.intent,
        tool_candidates=defaults.get(decision.intent, []),
        operation=operation,
        source=decision.source,
    )


def _tool_args(
    call: ToolCallSpec,
    results: dict[str, Any],
    *,
    created_id: str | None = None,
) -> dict[str, Any]:
    """계약 필드를 각 Python 도구의 camelCase schema로 변환한다."""

    source = dict(call.args)
    source.pop("_tool_candidates", None)
    if call.tool is ToolName.ACADEMIC_LIST or call.tool is ToolName.SYNC_STATUS:
        return {}
    if call.tool is ToolName.ACADEMIC_SEARCH:
        return {key: source[key] for key in ("query", "courseId", "dateFrom", "dateTo", "topK") if key in source}
    if call.tool is ToolName.ACADEMIC_DETAIL:
        detail_args = {
            key: source[key]
            for key in ("noticeId", "externalId")
            if key in source and source[key] not in (None, "", "__pending_notice_id__")
        }
        if not detail_args:
            search_result = results.get(ToolName.ACADEMIC_SEARCH.value, {})
            candidates = _notice_candidates(search_result)
            if len(candidates) == 1:
                target = candidates[0].get("id") or candidates[0].get("externalId")
                if candidates[0].get("id"):
                    detail_args["noticeId"] = target
                elif target:
                    detail_args["externalId"] = target
        return detail_args
    if call.tool is ToolName.COURSE_CONTEXT:
        return {key: source[key] for key in ("courseId", "courseName") if key in source}
    if call.tool is ToolName.TODO_RESOLVE:
        return {
            key: source[key]
            for key in (
                "query", "targetQuery", "titleHint", "subjectHint", "dateHint",
                "folderHint", "itemId", "topK",
            )
            if key in source
        }
    if call.tool is ToolName.PLANNER_QUERY:
        args = {
            key: source[key]
            for key in ("question", "includeCompleted", "courseIds", "todoQuery")
            if key in source
        }
        if "from" in source:
            args["fromDate"] = source["from"]
        if "to" in source:
            args["toDate"] = source["to"]
        return args
    if call.tool in {ToolName.DEADLINE_SUMMARY, ToolName.SCHEDULE_ANALYSIS}:
        dependency = source.get("plannerData")
        if not isinstance(dependency, dict) or dependency.get("pending"):
            dependency = results.get(ToolName.PLANNER_QUERY.value, dependency)
        args: dict[str, Any] = {"plannerData": dependency or {}}
        if "from" in source:
            args["fromDate"] = source["from"]
        if "to" in source:
            args["toDate"] = source["to"]
        if call.tool is ToolName.SCHEDULE_ANALYSIS:
            for key in ("workingHours", "minSlotMinutes"):
                if key in source:
                    args[key] = source[key]
        elif "includeCompleted" in source:
            args["includeCompleted"] = source["includeCompleted"]
        return args
    if call.tool is ToolName.TODO_MUTATION:
        allowed = (
            "title", "itemId", "subject", "dueDate", "endsAt", "allDay",
            "color", "important", "folderId", "completed",
        )
        args = {key: source[key] for key in allowed if key in source}
        args["operation"] = call.operation.value
        return args
    if call.tool is ToolName.SCHEDULE_MUTATION:
        args = {key: source[key] for key in ("todoId", "date", "start", "duration", "folderId", "displayOrder") if key in source}
        if call.operation is ToolOperation.RESIZE and not args.get("start"):
            selected_start = source.get("_selectedTodoStartsAt")
            if selected_start:
                args["start"] = selected_start
        if not args.get("todoId") and created_id:
            args["todoId"] = created_id
        args["operation"] = call.operation.value
        return args
    return {}


def _requires_todo_selection(state: AgentState | dict[str, Any]) -> bool:
    """후보 선택이 필요한 update/delete 계획인지 확인한다."""

    if state.get("todo_selection_status") == "selected":
        return False
    calls = state.get("tool_plan", ToolPlan()).calls
    has_resolver = any(call.tool is ToolName.TODO_RESOLVE for call in calls)
    has_mutation = any(
        call.tool is ToolName.TODO_MUTATION
        and call.operation in {ToolOperation.UPDATE, ToolOperation.DELETE}
        for call in calls
    )
    has_schedule_mutation = any(
        call.tool is ToolName.SCHEDULE_MUTATION
        and call.operation in {
            ToolOperation.MOVE,
            ToolOperation.RESIZE,
            ToolOperation.REMOVE,
        }
        for call in calls
    )
    return has_resolver and (has_mutation or has_schedule_mutation)


def _has_todo_changes(args: dict[str, Any]) -> bool:
    """update 호출에 하나 이상의 수정 가능 필드가 있는지 확인한다."""

    return any(
        args.get(key) is not None
        for key in {
            "title", "subject", "dueDate", "endsAt", "allDay", "color",
            "important", "folderId", "completed",
        }
    )


def _public_todo_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """옵션을 노출하기 전에 내부 id와 점수 세부사항을 제거한다."""

    return {
        key: candidate.get(key)
        for key in (
            "choice", "title", "subject", "courseName", "folderName", "scheduledDate",
            "startsAt", "endsAt", "location", "completed", "important", "matchType",
        )
        if candidate.get(key) is not None
    }


def _select_todo_candidate(value: Any, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """번호·후보 제목·내부 choice 중 하나로 후보를 선택한다."""

    if not candidates:
        return None
    raw = value.get("selection") if isinstance(value, dict) else value
    text = str(raw or "").strip()
    if not text:
        return None
    ordinal = re.search(r"(?:^|\s)(\d{1,2})(?:\s*번)?(?:\s|$)", text)
    if ordinal:
        index = int(ordinal.group(1)) - 1
        if 0 <= index < len(candidates):
            return candidates[index]
    normalized = _compact_text(text)
    exact = [
        candidate for candidate in candidates
        if normalized and normalized == _compact_text(candidate.get("title"))
    ]
    if len(exact) == 1:
        return exact[0]
    return None


def _notice_candidates(result: Any) -> list[dict[str, Any]]:
    """academic_search 응답에서 식별 가능한 공지 후보만 추린다."""

    if not isinstance(result, dict) or not isinstance(result.get("notices"), list):
        return []
    candidates: list[dict[str, Any]] = []
    for index, item in enumerate(result["notices"], start=1):
        if not isinstance(item, dict):
            continue
        if not (item.get("id") or item.get("externalId")):
            continue
        candidates.append({"choice": index, **item})
    return candidates


def _public_notice_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """상세 공지 선택 UI에 필요한 필드만 노출한다."""

    return {
        key: candidate.get(key)
        for key in ("choice", "title", "courseName", "publishedAt", "author")
        if candidate.get(key) is not None
    }


def _select_notice_candidate(value: Any, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """번호 또는 제목으로 공지 후보 하나를 선택한다."""

    if not candidates:
        return None
    raw = value.get("selection") if isinstance(value, dict) else value
    text = str(raw or "").strip()
    ordinal = re.search(r"(?:^|\s)(\d{1,2})(?:\s*번)?(?:\s|$)", text)
    if ordinal:
        choice = int(ordinal.group(1))
        return next((item for item in candidates if int(item.get("choice", -1)) == choice), None)
    normalized = _compact_text(text)
    matches = [item for item in candidates if normalized and normalized == _compact_text(item.get("title"))]
    return matches[0] if len(matches) == 1 else None


def _is_pending_notice_id(call: ToolCallSpec) -> bool:
    """CRAG가 검색 결과 주입을 기다리는 detail call인지 확인한다."""

    if call.tool is not ToolName.ACADEMIC_DETAIL:
        return False
    return not any(
        call.args.get(key) not in (None, "", "__pending_notice_id__")
        for key in ("noticeId", "externalId")
    ) or call.args.get("noticeId") == "__pending_notice_id__"


def _selection_text(value: Any) -> str:
    """Todo 선택 interrupt payload에서 사용자가 입력한 자연어만 추출한다."""

    if isinstance(value, dict):
        return str(value.get("message") or value.get("answer") or value.get("selection") or "").strip()
    return str(value or "").strip()


def _compact_text(value: Any) -> str:
    """후보 제목 비교용으로 공백·문장부호를 모두 제거한다."""

    return re.sub(r"[^\w가-힣]+", "", str(value or "").casefold())


def _aggregate_data(results: dict[str, Any]) -> Any:
    """단일 결과는 그대로, 여러 결과는 프론트용 의미 있는 key로 묶는다."""

    if len(results) == 1:
        return next(iter(results.values()))
    if not results:
        return None
    mapping = {
        ToolName.ACADEMIC_LIST.value: "notices",
        ToolName.ACADEMIC_SEARCH.value: "notices",
        ToolName.ACADEMIC_DETAIL.value: "notice",
        ToolName.COURSE_CONTEXT.value: "course",
        ToolName.PLANNER_QUERY.value: "planner",
        ToolName.DEADLINE_SUMMARY.value: "deadlineSummary",
        ToolName.SCHEDULE_ANALYSIS.value: "scheduleAnalysis",
        ToolName.SYNC_STATUS.value: "syncStatus",
        ToolName.TODO_RESOLVE.value: "todoCandidates",
    }
    return {mapping.get(key, key): value for key, value in results.items()}


def _collect_evidence(results: dict[str, Any]) -> list[dict[str, Any]]:
    """공지 결과에서 답변 근거로 노출할 최소 식별자와 링크를 수집한다."""

    evidence: list[dict[str, Any]] = []
    for key, value in results.items():
        notices = value.get("notices", []) if isinstance(value, dict) else []
        if isinstance(value, dict) and value.get("id") and key == ToolName.ACADEMIC_DETAIL.value:
            notices = [value]
        for notice in notices if isinstance(notices, list) else []:
            if isinstance(notice, dict):
                evidence.append({
                    "type": "notice",
                    "tool": key,
                    "id": notice.get("id") or notice.get("externalId"),
                    "title": notice.get("title"),
                    "sourceUrl": notice.get("sourceUrl"),
                })
    return evidence


def _result_identifier(value: Any) -> str | None:
    """생성 응답의 래퍼 깊이와 상관없이 Todo id를 찾아낸다."""

    if isinstance(value, dict):
        for key in ("id", "todoId", "itemId"):
            if value.get(key):
                return str(value[key])
        # Keep the create → schedule chain compatible with API clients that
        # wrap a resource in ``data`` or ``result``.
        for key in ("data", "result", "item"):
            nested = value.get(key)
            identifier = _result_identifier(nested)
            if identifier:
                return identifier
    return None


def _write_preview(call: ToolCallSpec) -> dict[str, Any]:
    """승인 interrupt에 표시할 안전한 변경 미리보기를 만든다."""

    raw_args = call.args
    if call.tool is ToolName.TODO_MUTATION:
        args = {
            key: raw_args[key]
            for key in (
                "title", "subject", "dueDate", "endsAt", "allDay", "color",
                "important", "folderId", "completed",
            )
            if raw_args.get(key) is not None
        }
        if call.operation in {ToolOperation.UPDATE, ToolOperation.DELETE}:
            target = raw_args.get("_selectedTodoTitle")
            if target:
                args = {"target": target, **args}
    elif call.tool is ToolName.SCHEDULE_MUTATION:
        args = {
            key: raw_args[key]
            for key in ("date", "start", "duration", "folderId", "displayOrder")
            if raw_args.get(key) is not None
        }
    else:
        args = {key: value for key, value in raw_args.items() if not key.startswith("_")}
    return {"tool": call.tool.value, "operation": call.operation.value, "args": args}


_FIELD_HINTS: dict[str, dict[str, Any]] = {
    "operation": {
        "label": "작업 유형",
        "type": "text",
        "placeholder": "예: 생성, 수정, 삭제",
    },
    "title": {
        "label": "Todo 제목",
        "type": "text",
        "placeholder": "예: 회의 준비",
    },
    "itemId": {
        "label": "Todo 제목이나 과목 단서",
        "type": "text",
        "placeholder": "예: 운영체제 과제",
    },
    "todoId": {
        "label": "Todo 제목이나 과목 단서",
        "type": "text",
        "placeholder": "예: 운영체제 과제",
    },
    "todoQuery": {
        "label": "Todo 제목이나 과목 단서",
        "type": "text",
        "placeholder": "예: 운영체제 과제",
    },
    "targetQuery": {
        "label": "Todo 제목이나 과목 단서",
        "type": "text",
        "placeholder": "예: 운영체제 과제",
    },
    "date": {
        "label": "날짜",
        "type": "date",
        "placeholder": "달력에서 선택 (예: 9월 4일)",
    },
    "start": {
        "label": "시작 시각",
        "type": "time",
        "placeholder": "시간 선택 (예: 오전 10시)",
    },
    "duration": {
        "label": "소요 시간(분)",
        "type": "number",
        "placeholder": "30분 단위 (예: 30, 60, 90)",
        "defaultValue": 60,
        "min": 30,
        "step": 30,
    },
    "from": {
        "label": "조회 시작일",
        "type": "date",
        "placeholder": "예: 9월 1일",
    },
    "to": {
        "label": "조회 종료일",
        "type": "date",
        "placeholder": "예: 9월 7일",
    },
    "query": {
        "label": "검색어",
        "type": "text",
        "placeholder": "예: 폭력예방교육",
    },
    "noticeId or externalId": {
        "label": "공지 식별자",
        "type": "text",
        "placeholder": "예: 공지 제목 또는 과목명",
    },
    "changes": {
        "label": "수정할 내용",
        "type": "text",
        "placeholder": "예: 제목을 복습 제출로 바꿔줘 또는 하루 미뤄줘",
    },
    "courseId": {
        "label": "과목명이나 과목 식별자",
        "type": "text",
        "placeholder": "예: 운영체제",
    },
}


def _input_schema(fields: list[str]) -> dict[str, Any]:
    """누락 필드를 UI가 바로 그릴 수 있는 타입 포함 form schema로 설명한다."""

    specs: list[dict[str, Any]] = []
    for field in fields:
        hint = dict(_FIELD_HINTS.get(field, {
            "label": _field_label(field),
            "type": "text",
            "placeholder": "입력해 주세요",
        }))
        hint["name"] = field
        hint.setdefault("required", True)
        specs.append(hint)
    schema: dict[str, Any] = {"type": "fields", "fields": specs}
    if "from" in fields and "to" in fields:
        schema["presets"] = [
            {"label": "오늘", "values": _planner_form_range_slots("오늘")},
            {"label": "이번 주", "values": _planner_form_range_slots("이번 주")},
            {"label": "다음 주", "values": _planner_form_range_slots("다음 주")},
        ]
    return schema


def _planner_range_slots(question: str) -> dict[str, str]:
    """자연어 기간을 graph 내부에서 사용할 ISO 경계 slot으로 변환한다."""

    planner_range = resolve_planner_range(question)
    return {
        "from": planner_range.start.isoformat(),
        "to": planner_range.end.isoformat(),
    }


def _planner_form_range_slots(question: str) -> dict[str, str]:
    """HTML date input이 받을 수 있는 날짜 전용 값을 반환한다."""

    planner_range = resolve_planner_range(question)
    return {
        "from": planner_range.start.date().isoformat(),
        "to": planner_range.end.date().isoformat(),
    }


def _clarification_question(missing: list[str], ambiguous: list[str]) -> str:
    """누락·모호 필드에 맞는 한국어 HITL 질문을 조합한다."""

    fields = [*missing, *ambiguous]
    if not fields:
        return "필요한 정보를 알려주세요."
    if "from" in fields and "to" in fields:
        return "조회 기간을 선택하거나 조회 시작일(예: 9월 1일)과 조회 종료일(예: 9월 7일)을 입력해 주세요."
    parts = []
    for field in fields:
        hint = _FIELD_HINTS.get(field, {})
        label = hint.get("label", _field_label(field))
        placeholder = hint.get("placeholder")
        parts.append(f"{label}({placeholder})" if placeholder else label)
    return f"{', '.join(parts)} 정보를 입력해 주세요."


def _field_label(field: str) -> str:
    """내부 필드명을 사용자에게 보여줄 짧은 한국어 라벨로 바꾼다."""

    return {
        "title": "Todo 제목",
        "itemId": "Todo 제목이나 과목 단서",
        "todoId": "Todo 제목이나 과목 단서",
        "todoQuery": "Todo 제목이나 과목 단서",
        "targetQuery": "Todo 제목이나 과목 단서",
        "date": "날짜",
        "start": "시작 시각",
        "duration": "소요 시간(분)",
        "from": "조회 시작일",
        "to": "조회 종료일",
        "query": "검색어",
        "noticeId or externalId": "공지 식별자",
        "changes": "수정할 내용",
        "courseId": "과목 식별자",
    }.get(field, field)


# LLM과 HTML form이 서로 다른 이름을 보내도 graph 내부 slot은 한 형태만
# 사용한다. 허용 목록 밖의 key는 아래 정규화 단계에서 버린다.
_HITL_SLOT_ALIASES = {
    "fromDate": "from",
    "toDate": "to",
    "from_date": "from",
    "to_date": "to",
    "startAt": "start",
    "startsAt": "start",
    "startTime": "start",
    "durationMinutes": "duration",
    "duration_minutes": "duration",
    "scheduledDate": "dueDate",
    "due_date": "dueDate",
    "courseName": "subject",
    "subjectName": "subject",
    "target": "targetQuery",
    "target_query": "targetQuery",
}
_HITL_ALLOWED_SLOT_KEYS = {
    "title", "subject", "dueDate", "endsAt", "allDay", "color", "important",
    "folderId", "completed", "date", "start", "duration", "from", "to",
    "query", "targetQuery", "titleHint", "subjectHint", "dateHint", "folderHint",
    "courseId", "courseName", "includeCompleted", "workingHours", "minSlotMinutes",
    "noticeId", "externalId",
}


async def _reinterpret_hitl(
    active_router: QuestionRouter,
    state: AgentState,
    fields: list[str],
    value: Any,
    existing_slots: dict[str, Any],
) -> tuple[dict[str, Any], str, list[str]]:
    """설정된 LLM에 HITL 답변 하나의 문맥 재해석을 요청한다.

    fallback router는 provider를 호출하지 않으며, provider/schema 실패 시에도
    결정론적 parser를 유지해 일시적 LLM 장애로 대화가 멈추지 않게 한다.
    """

    # configured LLM router가 있으면 원래 질문·선택 Todo·추가 답변을 함께
    # 보내고, fallback router에서는 네트워크 없이 기존 parser를 사용한다.
    reinterpreter = getattr(active_router, "reinterpret", None)
    if not callable(reinterpreter):
        logger.info(
            "agent-hitl stage=reinterpret result=fallback reason=router_not_available fields=%s",
            fields,
        )
        return {}, "fallback", []

    request = HITLReinterpretRequest(
        originalQuestion=str(state.get("question") or ""),
        pendingFields=list(fields),
        existingSlots=_public_hitl_slots(existing_slots),
        userReply=_hitl_reply_text(value),
        selectedTodo=_selected_todo_context(existing_slots),
        now=state.get("request_now") or datetime.now(SEOUL),
    )
    logger.info(
        "agent-hitl stage=reinterpret result=start fields=%s reply=%s selectedTodo=%s",
        fields,
        _safe_log_value(request.user_reply),
        _safe_log_value(request.selected_todo or {}),
    )
    try:
        raw = await reinterpreter(request)
        parsed = (
            raw
            if isinstance(raw, HITLReinterpretation)
            else HITLReinterpretation.model_validate(raw)
        )
        # 모델 응답도 바로 실행하지 않고 DateSpec을 먼저 로컬에서 계산·검증한
        # 뒤 허용 key만 남긴다. 잘못된 날짜는 인접 날짜로 보정하지 않는다.
        raw_slots = dict(parsed.slots)
        if parsed.date_spec is not None:
            try:
                raw_slots.update(
                    resolve_date_spec(parsed.date_spec, now=request.now)
                )
                logger.info(
                    "agent-date stage=resolve result=success source=hitl kind=%s",
                    parsed.date_spec.kind,
                )
            except DateResolutionError as exc:
                logger.warning(
                    "agent-date stage=resolve result=invalid source=hitl kind=%s error=%s",
                    parsed.date_spec.kind,
                    str(exc),
                )
        slots = _normalize_reinterpreted_slots(raw_slots, existing_slots)
        unresolved = [field for field in parsed.unresolved_fields if field in fields]
        logger.info(
            "agent-hitl stage=reinterpret result=success source=llm fields=%s slots=%s unresolved=%s",
            fields,
            _safe_log_value(slots),
            unresolved,
        )
        return slots, "llm", unresolved
    except Exception as exc:
        logger.warning(
            "agent-hitl stage=reinterpret result=fallback errorType=%s error=%s",
            type(exc).__name__,
            safe_error_message(exc),
        )
        return {}, "fallback", []


def _public_hitl_slots(slots: dict[str, Any]) -> dict[str, Any]:
    """내부 식별자를 빼고 사용자 문맥에 필요한 계획 slot만 남긴다."""

    return {
        key: value
        for key, value in slots.items()
        if not key.startswith("_") and key not in {"itemId", "todoId"}
    }


def _selected_todo_context(slots: dict[str, Any]) -> dict[str, Any] | None:
    """update/delete HITL 답변용 안전한 id-free Todo 문맥을 만든다."""

    context = {
        "title": slots.get("_selectedTodoTitle"),
        "subject": slots.get("_selectedTodoSubject"),
        "dueDate": slots.get("_selectedTodoDate"),
        "startsAt": slots.get("_selectedTodoStartsAt"),
        "endsAt": slots.get("_selectedTodoEndsAt"),
    }
    context = {key: value for key, value in context.items() if value is not None}
    return context or None


def _hitl_reply_text(value: Any) -> str:
    """자연어 답변과 form 형태 resume payload를 하나의 문자열로 직렬화한다."""

    if isinstance(value, dict):
        for key in ("message", "answer", "reply", "text"):
            if value.get(key) is not None:
                return str(value[key]).strip()
        values = {key: item for key, item in value.items() if item is not None}
        if len(values) == 1:
            return str(next(iter(values.values()))).strip()
        return "; ".join(f"{key}: {item}" for key, item in values.items())
    return str(value or "").strip()


def _normalize_reinterpreted_slots(raw_slots: Any, existing: dict[str, Any]) -> dict[str, Any]:
    """LLM slot 별칭을 정리하되 도구 내부 key 주입은 허용하지 않는다."""

    if not isinstance(raw_slots, dict):
        return {}
    pairs: list[tuple[str, Any]] = []
    change_text: str | None = None
    for raw_key, raw_value in raw_slots.items():
        key = str(raw_key)
        if key == "changes":
            if isinstance(raw_value, dict):
                pairs.extend((str(nested_key), nested_value) for nested_key, nested_value in raw_value.items())
            elif raw_value is not None:
                change_text = str(raw_value)
            continue
        pairs.append((key, raw_value))
    if change_text:
        pairs.extend(
            _parse_change_slots(
                change_text,
                base_date=existing.get("_selectedTodoDate")
                or existing.get("dueDate")
                or existing.get("scheduledDate"),
            ).items()
        )

    normalized: dict[str, Any] = {}
    for raw_key, raw_value in pairs:
        key = _HITL_SLOT_ALIASES.get(raw_key, raw_key)
        if key not in _HITL_ALLOWED_SLOT_KEYS or raw_value is None:
            continue
        value = _normalize_reinterpreted_value(key, raw_value, normalized, existing)
        if value is not None and value != "":
            normalized[key] = value
    return normalized


def _normalize_reinterpreted_value(
    key: str,
    value: Any,
    current: dict[str, Any],
    existing: dict[str, Any],
) -> Any:
    """LLM이 반환한 일반적인 날짜·시간 form 값을 canonical 형태로 바꾼다."""

    if key in {"from", "to"}:
        period = _parse_date_range_reply(str(value))
        if key in period:
            return period[key]
        parsed_date = _parse_date_value(value)
        if parsed_date:
            target = date.fromisoformat(parsed_date)
            boundary = time.min if key == "from" else time.max
            return datetime.combine(target, boundary, tzinfo=SEOUL).isoformat()
        return value
    if key in {"date", "dueDate"}:
        return _parse_date_value(value) or value
    if key == "start":
        return _parse_start_value(value, current.get("date") or existing.get("date")) or value
    if key == "duration":
        return _parse_duration_value(value) or value
    if key in {"allDay", "important", "completed", "includeCompleted"} and isinstance(value, str):
        lowered = value.strip().casefold()
        if lowered in {"true", "yes", "예", "네", "완료", "중요"}:
            return True
        if lowered in {"false", "no", "아니요", "아니", "미완료"}:
            return False
    return value


def _remaining_hitl_fields(
    fields: list[str],
    slots: dict[str, Any],
) -> list[str]:
    """LLM·fallback 파싱 뒤에도 CRAG를 막는 필드를 다시 계산한다."""

    missing: list[str] = []
    for field in fields:
        if field == "changes":
            resolved = _has_todo_changes(slots)
        elif field == "noticeId or externalId":
            resolved = bool(slots.get("noticeId") or slots.get("externalId"))
        else:
            resolved = slots.get(field) not in (None, "")
        if not resolved:
            missing.append(field)
    return missing


def _resume_slots(
    value: Any,
    fields: list[str],
    existing_slots: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """구조화 form 값과 흔한 한국어 답변을 계약 slot으로 파싱한다."""

    existing = existing_slots or {}
    if isinstance(value, dict):
        values = {str(key): item for key, item in value.items() if item is not None and key != "message"}
        if fields == ["changes"] and isinstance(values.get("changes"), str):
            parsed_changes = _parse_change_slots(
                values["changes"],
                base_date=existing.get("_selectedTodoDate")
                or existing.get("dueDate")
                or existing.get("scheduledDate"),
            )
            return {**values, **parsed_changes} if parsed_changes else values
        text = _resume_text(value.get("message") or value.get("answer") or "")
        if text:
            values.update({key: item for key, item in _parse_natural_slots(text, fields, {**existing, **values}).items()
                           if item is not None})
        return _normalize_resume_values(values, fields, {**existing, **values})

    text = _resume_text(value)
    if len(fields) == 1:
        field = fields[0]
        if field == "noticeId or externalId":
            return {"noticeId": text}
        if field == "changes":
            parsed_changes = _parse_change_slots(
                text,
                base_date=existing.get("_selectedTodoDate")
                or existing.get("dueDate")
                or existing.get("scheduledDate"),
            )
            return parsed_changes or {"changes": text}
        parsed = _parse_natural_slots(text, fields, existing)
        return _normalize_resume_values(parsed or {field: text}, fields, existing)
    parsed = _parse_natural_slots(text, fields, existing)
    if parsed:
        return _normalize_resume_values(parsed, fields, existing)
    # Keep compatibility with the old key=value reply format.
    key_values: dict[str, Any] = {}
    for part in text.replace("\n", ",").split(","):
        if "=" in part:
            key, item = part.split("=", 1)
            key_values[key.strip()] = item.strip()
    return _normalize_resume_values(key_values, fields, existing)


def _parse_natural_slots(text: str, fields: list[str], existing: dict[str, Any]) -> dict[str, Any]:
    """사용자 답변에서 날짜·시간·duration·기간 값을 추출한다."""

    parsed: dict[str, Any] = {}
    if "from" in fields and "to" in fields:
        parsed.update(_parse_date_range_reply(text))
    if "date" in fields:
        date_value = _parse_date_value(text)
        if date_value:
            parsed["date"] = date_value
    if "start" in fields:
        start_value = _parse_start_value(
            text,
            parsed.get("date") or existing.get("date") or existing.get("_selectedTodoDate"),
        )
        if start_value:
            parsed["start"] = start_value
    if "duration" in fields:
        duration = _parse_duration_value(text)
        if duration is not None:
            parsed["duration"] = duration
    return parsed


def _normalize_resume_values(
    values: dict[str, Any],
    fields: list[str],
    existing: dict[str, Any],
) -> dict[str, Any]:
    """폼으로 들어온 문자열 날짜·시간·duration을 다시 canonical 값으로 만든다."""

    normalized = dict(values)
    if "duration" in normalized:
        duration = _parse_duration_value(normalized["duration"])
        if duration is not None:
            normalized["duration"] = duration
    if "date" in normalized:
        date_value = _parse_date_value(normalized["date"])
        if date_value:
            normalized["date"] = date_value
    if "start" in normalized:
        start_value = _parse_start_value(
            normalized["start"],
            normalized.get("date")
            or existing.get("date")
            or existing.get("dueDate")
            or existing.get("_selectedTodoDate"),
        )
        if start_value:
            normalized["start"] = start_value
    for field in fields:
        if field in normalized and normalized[field] == "":
            normalized.pop(field)
    return normalized


def _parse_date_range_reply(text: str) -> dict[str, str]:
    """상대 표현·ISO·한국어·슬래시 기간 답변을 from/to slot으로 파싱한다."""

    normalized = (
        text.replace("이번주", "이번 주")
        .replace("다음주", "다음 주")
        .replace("지난주", "지난 주")
        .replace("저번주", "저번 주")
    )
    if any(keyword in normalized for keyword in ("오늘", "내일", "이번 주", "다음 주", "지난 주", "저번 주")):
        return _planner_range_slots(normalized)
    # Prefer complete ISO dates before the looser Korean/slash forms.
    iso_dates = re.findall(r"20\d{2}-\d{1,2}-\d{1,2}", normalized)
    if len(iso_dates) >= 2:
        try:
            return _range_slots(date.fromisoformat(iso_dates[0]), date.fromisoformat(iso_dates[1]))
        except ValueError:
            return {}
    matches = re.findall(r"(?:(20\d{2})년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일?", normalized)
    if len(matches) >= 2:
        years = [int(match[0]) if match[0] else datetime.now(SEOUL).year for match in matches[:2]]
        try:
            return _range_slots(
                date(years[0], int(matches[0][1]), int(matches[0][2])),
                date(years[1], int(matches[1][1]), int(matches[1][2])),
            )
        except ValueError:
            return {}
    slash_matches = re.findall(r"(?:(20\d{2})[-/.])?(\d{1,2})[/.](\d{1,2})", normalized)
    if len(slash_matches) < 2:
        return {}
    years = [int(match[0]) if match[0] else datetime.now(SEOUL).year for match in slash_matches[:2]]
    try:
        start = date(years[0], int(slash_matches[0][1]), int(slash_matches[0][2]))
        end = date(years[1], int(slash_matches[1][1]), int(slash_matches[1][2]))
    except ValueError:
        return {}
    return _range_slots(start, end)


def _range_slots(start: date, end: date) -> dict[str, str]:
    """날짜 두 개를 서울 시간대 하루 시작·끝 ISO 경계로 만든다."""

    return {
        "from": datetime.combine(start, time.min, tzinfo=SEOUL).isoformat(),
        "to": datetime.combine(end, time.max, tzinfo=SEOUL).isoformat(),
    }


def _parse_date_value(value: Any) -> str | None:
    """자연어 날짜 하나를 ``YYYY-MM-DD``로 정규화한다."""

    text = str(value or "").strip().lower()
    if not text:
        return None
    iso = re.search(r"20\d{2}-\d{1,2}-\d{1,2}", text)
    if iso:
        try:
            return date.fromisoformat(iso.group()).isoformat()
        except ValueError:
            return None
    if "내일" in text:
        return (datetime.now(SEOUL).date() + timedelta(days=1)).isoformat()
    if "오늘" in text:
        return datetime.now(SEOUL).date().isoformat()
    match = re.search(r"(?:(20\d{2})년\s*)?(\d{1,2})월\s*(\d{1,2})일", text)
    if match:
        try:
            return date(int(match.group(1) or datetime.now(SEOUL).year), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:
            return None
    weekday = re.search(r"(?P<week>이번\s*주|다음\s*주|지난\s*주|저번\s*주)?\s*(?P<day>[월화수목금토일])요일", text)
    if weekday:
        offsets = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
        current = datetime.now(SEOUL).date()
        week = (weekday.group("week") or "").replace(" ", "")
        shift = 7 if week == "다음주" else -7 if week in {"지난주", "저번주"} else 0
        monday = current - timedelta(days=current.weekday()) + timedelta(days=shift)
        return (monday + timedelta(days=offsets[weekday.group("day")])).isoformat()
    return None


def _parse_start_value(value: Any, date_value: Any = None) -> str | None:
    """오전/오후·시:분 표현을 선택 날짜의 ISO 시작 시각으로 변환한다."""

    text = str(value or "").strip().lower()
    if not text:
        return None
    if "t" in text or re.search(r"\d{1,2}:\d{2}", text):
        try:
            parsed = datetime.fromisoformat(text.replace("z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                parsed = parsed.replace(tzinfo=SEOUL)
            return parsed.isoformat()
        except ValueError:
            pass
    clock = re.search(
        r"(?P<ampm>오전|오후|am|pm)\s*(?P<hour>\d{1,2})"
        r"(?:\s*시(?:\s*(?P<korean_minute>\d{1,2})\s*분)?|\s*:\s*(?P<colon_minute>\d{1,2}))?",
        text,
        flags=re.IGNORECASE,
    )
    if not clock:
        clock = re.search(r"(?<![\d-])(?P<hour>\d{1,2})\s*:\s*(?P<colon_minute>\d{1,2})", text)
    if not clock:
        clock = re.search(r"(?<![\d-])(?P<hour>\d{1,2})\s*시(?:\s*(?P<korean_minute>\d{1,2})\s*분)?", text)
    if not clock and re.fullmatch(r"\s*\d{1,2}\s*", text):
        clock = re.fullmatch(r"\s*(?P<hour>\d{1,2})\s*", text)
    if not clock:
        return None
    hour = int(clock.group("hour"))
    minute = int(clock.groupdict().get("korean_minute") or clock.groupdict().get("colon_minute") or 0)
    ampm = (clock.groupdict().get("ampm") or "").lower()
    if ampm in {"오후", "pm"} and hour < 12:
        hour += 12
    if ampm in {"오전", "am"} and hour == 12:
        hour = 0
    if hour > 23:
        return None
    # A phrase such as "오전 10시 90분" usually contains a 90-minute
    # duration, not an invalid clock minute. Leave the minute at zero so the
    # duration parser can consume the 90분 value separately.
    if minute > 59:
        minute = 0
    day = _parse_date_value(date_value) if date_value else datetime.now(SEOUL).date().isoformat()
    try:
        target = date.fromisoformat(day)
    except ValueError:
        return None
    return datetime.combine(target, time(hour, minute), tzinfo=SEOUL).isoformat()


def _parse_duration_value(value: Any) -> int | None:
    """시간·분·숫자 입력을 분 단위 정수로 변환한다."""

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "").strip().lower()
    if not text:
        return None
    hours = re.search(r"(\d+(?:\.\d+)?)\s*시간", text)
    minutes = re.search(r"(\d+)\s*분", text)
    if hours:
        return int(float(hours.group(1)) * 60) + (int(minutes.group(1)) if minutes else 0)
    labeled = re.search(r"(?:소요\s*시간|duration)[^\d]{0,12}(\d+)", text)
    if labeled:
        return int(labeled.group(1))
    if minutes:
        return int(minutes.group(1))
    if not re.fullmatch(r"\s*\d+\s*", text):
        return None
    match = re.search(r"\d+", text)
    return int(match.group()) if match else None


def _parse_change_slots(text: str, *, base_date: Any = None) -> dict[str, Any]:
    """Extract the common natural-language fields used by a Todo update HITL."""

    changes: dict[str, Any] = {}
    title = re.search(
        r"(?:제목|이름)\s*(?:을|를)?\s*(?P<value>.+?)\s*(?:로|으로)\s*(?:바꿔|변경|수정)",
        text,
        flags=re.IGNORECASE,
    )
    if title:
        changes["title"] = title.group("value").strip(" .,!?\"")
    subject = re.search(
        r"(?:과목|subject)\s*(?:을|를)?\s*(?P<value>.+?)\s*(?:로|으로)\s*(?:바꿔|변경|수정)",
        text,
        flags=re.IGNORECASE,
    )
    if subject:
        changes["subject"] = subject.group("value").strip(" .,!?\"")
    if re.search(r"완료(?:로|로)?\s*(?:표시|처리)|완료해", text, flags=re.IGNORECASE):
        changes["completed"] = True
    elif re.search(r"미완료|완료 취소|다시 열", text, flags=re.IGNORECASE):
        changes["completed"] = False
    if re.search(r"중요(?:로|으로)?\s*(?:표시|설정)|중요 일정", text, flags=re.IGNORECASE):
        changes["important"] = True
    elif re.search(r"중요하지 않|중요 해제", text, flags=re.IGNORECASE):
        changes["important"] = False
    # Date changes are expressed separately from title/subject changes in the
    # Todo API. Parse both an explicit date and relative shifts from the
    # selected Todo's existing due date.
    explicit_date = _parse_date_value(text)
    if explicit_date:
        changes["dueDate"] = explicit_date
    else:
        origin = _parse_date_value(base_date)
        if origin:
            shift = _relative_day_shift(text)
            if shift:
                changes["dueDate"] = (date.fromisoformat(origin) + timedelta(days=shift)).isoformat()
    return {key: value for key, value in changes.items() if value not in (None, "")}


def _relative_day_shift(text: str) -> int:
    """Return a signed day offset for natural relative-date changes."""

    match = re.search(
        r"(?P<amount>하루|한\s*날|\d+)\s*(?P<unit>일|날|주)?\s*"
        r"(?P<direction>미뤄|늦춰|뒤로|당겨|앞당겨|앞으로)",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return 0
    amount_text = match.group("amount").replace(" ", "")
    amount = 1 if amount_text in {"하루", "한날"} else int(amount_text)
    if match.group("unit") == "주":
        amount *= 7
    direction = match.group("direction")
    return amount if direction in {"미뤄", "늦춰", "뒤로"} else -amount


def _resume_text(value: Any) -> str:
    """interrupt resume payload에서 사용자 답변 문자열을 꺼낸다."""

    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("message") or value.get("answer") or value)
    return str(value)


def _approval_value(value: Any) -> bool | None:
    """승인·취소 자연어 또는 boolean payload를 세 가지 상태로 해석한다."""

    if isinstance(value, dict):
        if "approved" in value:
            return bool(value["approved"])
        if "approve" in value:
            return bool(value["approve"])
        if value.get("cancelled") or value.get("rejected"):
            return False
    text = _resume_text(value).strip().lower()
    if text in {"승인", "확인", "진행", "예", "네", "yes", "y", "approve", "approved"}:
        return True
    if text in {"취소", "거절", "아니", "아니요", "no", "n", "cancel", "reject", "rejected"}:
        return False
    return None


def _error_code(exc: Exception) -> str:
    """백엔드 예외는 code를 유지하고 나머지는 공통 Agent 오류로 묶는다."""

    return exc.code if isinstance(exc, BackendError) else "AGENT_TOOL_ERROR"


_SENSITIVE_LOG_KEYS = {
    "cookie", "authorization", "password", "passwd", "token", "authtoken", "secret",
}
_SENSITIVE_LOG_PATTERN = re.compile(
    r"(?i)(JSESSIONID|MoodleSession|authtoken|authorization|password|secret|token)(\s*[:=]\s*)[^\s,;]+"
)


def _safe_log_value(value: Any, *, key: str | None = None) -> Any:
    """credential과 큰 사용자 payload를 제외하면서 유용한 trace만 남긴다."""

    if key and key.casefold() in _SENSITIVE_LOG_KEYS:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(item_key): _safe_log_value(item, key=str(item_key)) for item_key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_safe_log_value(item) for item in value]
    if isinstance(value, str):
        compact = value.replace("\r", " ").replace("\n", " ")
        compact = _SENSITIVE_LOG_PATTERN.sub(r"\1\2[REDACTED]", compact)
        return compact if len(compact) <= 240 else compact[:237] + "..."
    return value


def _log_tool_start(call: ToolCallSpec, args: dict[str, Any], *, kind: str) -> None:
    """도구 실행 직전에 이름·작업·안전한 인자를 단계 로그로 남긴다."""

    logger.info(
        "agent-tool stage=start kind=%s tool=%s operation=%s dependsOn=%s args=%s",
        kind,
        call.tool.value,
        call.operation.value,
        call.depends_on,
        _safe_log_value(args),
    )


def _log_tool_end(
    call: ToolCallSpec,
    *,
    kind: str,
    result: str,
    error_code: str | None = None,
    summary: dict[str, Any] | None = None,
) -> None:
    """도구 종료 시 성공·실패 코드와 크기만 요약해 로그로 남긴다."""

    logger.info(
        "agent-tool stage=end kind=%s tool=%s operation=%s result=%s errorCode=%s summary=%s",
        kind,
        call.tool.value,
        call.operation.value,
        result,
        error_code or "",
        _safe_log_value(summary or {}),
    )


def _summarize_tool_output(value: Any) -> dict[str, Any]:
    """학업 원문 전체 대신 로그에 필요한 개수·식별자만 요약한다."""

    if isinstance(value, list):
        return {"items": len(value)}
    if not isinstance(value, dict):
        return {"type": type(value).__name__}
    summary: dict[str, Any] = {"keys": sorted(str(key) for key in value)[:20]}
    for key in (
        "notices",
        "scheduled",
        "library",
        "deadlines",
        "conflicts",
        "freeSlots",
        "candidates",
    ):
        if isinstance(value.get(key), list):
            summary[f"{key}Count"] = len(value[key])
    for key in ("id", "todoId", "itemId", "title", "count", "lastSyncedAt"):
        if value.get(key) is not None:
            summary[key] = value[key]
    return summary
