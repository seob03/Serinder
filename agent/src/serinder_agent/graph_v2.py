"""Graph v2 동적 TaskPlan 실행 그래프.

그래프 topology는 고정되어 있고, 요청마다 생성된 TaskPlan의 ready 단계만
반복 실행한다. Graph v1과 별도의 builder·run facade를 제공해 기존 회귀 경로를
보존한다.
"""

from __future__ import annotations

import inspect
import logging
import re
from datetime import datetime
from typing import Any, Callable, Literal, Protocol
import uuid

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, interrupt

from .dynamic_planner import DynamicTaskPlanner, TaskPlanningRequest
from .models import AgentIntent, AgentResponse, HITLReinterpretRequest, IntentPlan, ToolName
from .plan_judge import PlanJudgeDecision, judge_gate, review_task_plan
from .plan_observer import (
    PlanObservationDecision,
    PlanObservationRequest,
    apply_observation_decision,
)
from .plan_validator import PlanValidationResult, validate_task_plan
from .step_executor import StepExecutor
from .task_plan import StepStatus, TaskPlan, TaskStep
from .tools import create_agent_tools
from .date_range import SEOUL
from .utils import coerce_intent


logger = logging.getLogger(__name__)
DEFAULT_V2_CHECKPOINTER = MemorySaver()
MAX_HITL_RETRIES = 2


class DynamicRouter(Protocol):
    async def plan(self, question: str, *, history: list[Any] | None = None, now: datetime | None = None) -> IntentPlan:
        """자연어를 IntentPlan으로 구조화한다."""


class GraphV2State(MessagesState, total=False):
    """Graph v2 체크포인트에서 공유하는 상태."""

    question: str
    original_question: str
    request_now: datetime
    conversation_history: list[Any]
    request_message_id: str
    graph_version: Literal["v2"]
    intent_plan: dict[str, Any] | None
    candidate_validation: dict[str, Any] | None
    candidate_recovery_count: int
    candidate_recovery: dict[str, Any]
    planning_reason: str | None
    task_plan: dict[str, Any] | None
    validation_result: dict[str, Any] | None
    planning_status: str
    missing_fields: list[str]
    repair_count: int
    hitl_count: int
    planner_feedback: list[str]
    judge_decision: dict[str, Any] | None
    judge_reasons: list[str]
    judge_required: bool
    step_statuses: dict[str, str]
    step_results: dict[str, dict[str, Any]]
    step_errors: dict[str, str]
    ready_step_ids: list[str]
    pending_selection: dict[str, Any] | None
    pending_selections: list[dict[str, Any]]
    pending_action: dict[str, Any] | None
    human_reply: str | None
    approval_state: str | None
    hitl_changed: bool
    observed_facts: dict[str, Any]
    observed_step_ids: list[str]
    observation_pending_step_ids: list[str]
    observation_decision: dict[str, Any] | None
    observation_count: int
    final_status: Literal["completed", "partial", "failed", "cancelled"]
    thread_id: str
    response: AgentResponse


def build_graph_v2(
    client,
    cookie: str,
    router: DynamicRouter | None = None,
    checkpointer=None,
    judge_model=None,
):
    """인증 client로 Graph v2를 컴파일한다."""

    from .router import FallbackQuestionRouter

    active_router = router or FallbackQuestionRouter()
    active_tools = create_agent_tools(client, cookie)
    planner = DynamicTaskPlanner(active_router)
    executor = StepExecutor(active_tools)
    saver = checkpointer if checkpointer is not None else DEFAULT_V2_CHECKPOINTER
    active_judge = judge_model or getattr(active_router, "judge_model", None)
    planner_mode = getattr(
        active_router,
        "planner_mode",
        "llm" if callable(getattr(active_router, "task_plan", None)) else "fallback",
    )

    async def build_task_plan(state: GraphV2State) -> dict[str, Any]:
        """질문·HITL 답변을 Planner에 보내 새 실행 DAG를 만든다."""

        human_reply = state.get("human_reply")
        original_question = state.get("original_question") or state.get("question", "")
        question = original_question
        if human_reply:
            question = f"{question}\n사용자 추가 답변: {human_reply}"
        result = await planner.create_plan(
            TaskPlanningRequest(
                question=question,
                request_now=state.get("request_now"),
                conversation_history=list(state.get("conversation_history", [])),
                intent_plan=(
                    IntentPlan.model_validate(state["intent_plan"])
                    if state.get("intent_plan") and not human_reply
                    else None
                ),
                feedback=list(state.get("planner_feedback", [])),
                human_reply=human_reply,
                current_plan=TaskPlan.model_validate(state["task_plan"]) if state.get("task_plan") else None,
                candidate_recovery_count=int(state.get("candidate_recovery_count", 0)),
            )
        )
        logger.info(
            "graph-v2-plan stage=build result=%s planId=%s steps=%s reason=%s",
            result.status,
            result.plan.plan_id if result.plan else "",
            [step.id for step in result.plan.steps] if result.plan else [],
            result.reason or "",
        )
        return {
            # Keep the original user goal stable in the checkpoint. The
            # derived prompt above is sent to Planner only for this rebuild.
            "question": original_question,
            "original_question": original_question,
            "intent_plan": (
                result.intent_plan.model_dump(mode="json", by_alias=True)
                if result.intent_plan
                else None
            ),
            "candidate_validation": (
                result.candidate_validation.model_dump(mode="json", by_alias=True)
                if result.candidate_validation
                else None
            ),
            "candidate_recovery_count": result.candidate_recovery_count,
            "candidate_recovery": dict(result.candidate_recovery),
            "planning_reason": result.reason,
            "task_plan": result.plan.model_dump(mode="json", by_alias=True) if result.plan else None,
            "validation_result": result.validation.model_dump(mode="json", by_alias=True) if result.validation else None,
            "planning_status": result.status,
            "missing_fields": list(result.missing_fields),
            "planner_feedback": [],
            "human_reply": None,
            "judge_decision": None,
            "graph_version": "v2",
        }

    async def repair_task_plan_node(state: GraphV2State) -> dict[str, Any]:
        """Validator/Judge 피드백으로 계획을 최대 한 번 재생성한다."""

        raw_plan = state.get("task_plan")
        if not raw_plan or int(state.get("repair_count", 0)) >= 1:
            return {
                "planning_status": "failed",
                "planning_reason": "PLAN_REPAIR_LIMIT",
                "missing_fields": [],
            }
        plan = TaskPlan.model_validate(raw_plan)
        result = await planner.repair_plan(
            TaskPlanningRequest(
                question=state.get("question", ""),
                request_now=state.get("request_now"),
                conversation_history=list(state.get("conversation_history", [])),
                intent_plan=(
                    IntentPlan.model_validate(state["intent_plan"])
                    if state.get("intent_plan")
                    else None
                ),
                current_plan=plan,
                feedback=list(state.get("planner_feedback", [])),
            ),
            plan,
            _validation_from_state(state),
            list(state.get("planner_feedback", [])),
        )
        logger.info(
            "graph-v2-plan stage=repair result=%s planId=%s reason=%s",
            result.status,
            result.plan.plan_id if result.plan else "",
            result.reason or "",
        )
        return {
            "intent_plan": (
                result.intent_plan.model_dump(mode="json", by_alias=True)
                if result.intent_plan
                else state.get("intent_plan")
            ),
            "task_plan": result.plan.model_dump(mode="json", by_alias=True) if result.plan else None,
            "candidate_validation": (
                result.candidate_validation.model_dump(mode="json", by_alias=True)
                if result.candidate_validation
                else state.get("candidate_validation")
            ),
            "planning_reason": result.reason,
            "validation_result": result.validation.model_dump(mode="json", by_alias=True) if result.validation else None,
            "planning_status": result.status,
            "missing_fields": list(result.missing_fields),
            "repair_count": int(state.get("repair_count", 0)) + 1,
            "planner_feedback": [],
            "judge_decision": None,
            "judge_required": False,
            "step_statuses": {},
            "step_results": {},
            "step_errors": {},
            "ready_step_ids": [],
            "approval_state": None,
            "pending_selection": None,
            "pending_selections": [],
            "final_status": None,
        }

    def validate_plan_node(state: GraphV2State) -> dict[str, Any]:
        """Planner 결과를 다시 결정적으로 검사한다."""

        raw_plan = state.get("task_plan")
        if not raw_plan or state.get("planning_status") in {"clarify", "failed", "deny"}:
            return {"planning_status": state.get("planning_status", "failed")}
        plan = TaskPlan.model_validate(raw_plan)
        validation = validate_task_plan(plan, allow_deferred_inputs=True)
        logger.info(
            "graph-v2-validation planId=%s status=%s issues=%s missing=%s",
            plan.plan_id,
            validation.status,
            [issue.code for issue in validation.issues],
            validation.missing_fields,
        )
        return {
            "validation_result": validation.model_dump(mode="json", by_alias=True),
            "planning_status": validation.status,
            "missing_fields": validation.missing_fields,
        }

    def judge_gate_node(state: GraphV2State) -> dict[str, Any]:
        """복합·위험 계획만 Judge 대상이라는 결정을 저장한다."""

        plan = TaskPlan.model_validate(state["task_plan"])
        validation = _validation_from_state(state)
        gate = judge_gate(plan, validation, hitl_changed=bool(state.get("hitl_changed")))
        logger.info("graph-v2-judge stage=gate planId=%s required=%s reasons=%s", plan.plan_id, gate.required, gate.reasons)
        return {"judge_reasons": gate.reasons, "judge_required": gate.required}

    async def judge_plan_node(state: GraphV2State) -> dict[str, Any]:
        """Judge 결과에 따라 승인·재계획·추가 질문을 선택한다."""

        plan = TaskPlan.model_validate(state["task_plan"])
        validation = _validation_from_state(state)
        if active_judge is None:
            decision = PlanJudgeDecision(verdict="approve", reason="Judge model 미설정")
        else:
            decision = await review_task_plan(
                active_judge,
                plan,
                question=state.get("question", ""),
                validation=validation,
                step_results=dict(state.get("step_results", {})),
                step_statuses=dict(state.get("step_statuses", {})),
            )
        logger.info(
            "graph-v2-judge stage=review planId=%s verdict=%s feedback=%s missing=%s",
            plan.plan_id,
            decision.verdict,
            decision.feedback,
            decision.missing_fields,
        )
        return {
            "judge_decision": decision.model_dump(mode="json", by_alias=True),
            "planning_status": "failed" if decision.verdict == "deny" or (
                decision.verdict == "revise" and int(state.get("repair_count", 0)) >= 1
            ) else state.get("planning_status", "allow"),
            "planner_feedback": decision.feedback,
            "missing_fields": decision.missing_fields,
            "pending_action": (
                {"source": "judge"}
                if decision.verdict == "clarify"
                else state.get("pending_action")
            ),
        }

    def ask_plan_input(state: GraphV2State) -> dict[str, Any]:
        """계획 생성에 필요한 값 또는 Judge clarification을 HITL로 받는다."""

        hitl_count = int(state.get("hitl_count", 0))
        if hitl_count >= MAX_HITL_RETRIES:
            logger.warning(
                "graph-v2-hitl stage=limit count=%s reason=HITL_RETRY_LIMIT",
                hitl_count,
            )
            return {
                "planning_status": "failed",
                "planning_reason": "HITL_RETRY_LIMIT",
                "missing_fields": [],
                "pending_action": {"source": "hitl_limit"},
                "human_reply": None,
                "final_status": "failed",
            }

        fields = list(state.get("missing_fields", []))
        if not fields:
            fields = ["추가 정보"]
        question = _plan_clarification(fields, state.get("judge_decision"))
        value = interrupt({
            "type": "fields",
            "question": question,
            "fields": fields,
            "inputSchema": {field: {"type": "string", "example": _field_example(field)} for field in fields},
        })
        reply = _resume_text(value)
        logger.info("graph-v2-hitl stage=fields stepId=%s fields=%s", "", fields)
        return {
            "human_reply": reply,
            # Observer가 요청한 추가 정보라면 재개 후 전체 계획을 다시
            # 만들지 않고 기존 완료 결과와 함께 Observer가 해석한다.
            "pending_action": state.get("pending_action"),
            "hitl_changed": True,
            "hitl_count": int(state.get("hitl_count", 0)) + 1,
        }

    def ask_step_selection(state: GraphV2State) -> dict[str, Any]:
        """검색·resolver 결과가 여러 건일 때 후보 선택을 받는다."""

        queue = list(state.get("pending_selections", []))
        pending = queue[0] if queue else (state.get("pending_selection") or {})
        candidates = list(pending.get("candidates", []))[:5]
        kind = str(pending.get("kind", "todo"))
        label = "공지" if kind == "notice" else "Todo"
        value = interrupt({
            "type": "plan_selection",
            "selectionType": kind,
            "stepId": pending.get("stepId"),
            "question": f"상세히 처리할 {label}를 선택해 주세요. 번호나 제목으로 입력해 주세요.",
            "candidates": candidates,
        })
        index = _selection_index(value, len(candidates))
        if index is None:
            return {"pending_selection": pending, "pending_selections": queue or [pending]}
        selected = candidates[index]
        step_id = str(pending.get("stepId"))
        step_results = dict(state.get("step_results", {}))
        output = dict(step_results.get(step_id, {}))
        selected_key = "selectedNotice" if kind == "notice" else "selectedTodo"
        selected_id = selected.get("id") or selected.get("externalId") or selected.get("itemId")
        output[selected_key] = selected
        output[f"{selected_key}.id"] = selected_id
        step_results[step_id] = output
        step_statuses = dict(state.get("step_statuses", {}))
        plan = TaskPlan.model_validate(state["task_plan"]) if state.get("task_plan") else None
        if plan is not None:
            # find_ready_steps may have marked a dependent step READY before
            # the selection interrupt was reached. Put it back to pending so
            # the next pass can bind the newly selected id and execute it.
            for step in plan.steps:
                if step_id in step.depends_on and step_statuses.get(step.id) == StepStatus.READY.value:
                    step_statuses[step.id] = StepStatus.PENDING.value
        logger.info(
            "graph-v2-hitl stage=selection stepId=%s kind=%s choice=%s selectedId=%s",
            step_id,
            kind,
            index + 1,
            selected_id,
        )
        return {
            "step_results": step_results,
            "step_statuses": step_statuses,
            "ready_step_ids": [],
            "pending_selection": None,
            "pending_selections": queue[1:] if queue else [],
            # A candidate choice is a HITL clarification. Rebuild the typed
            # TaskPlan before executing the dependent step so fixture and
            # production Graph v2 follow the same replanning boundary.
            "human_reply": _resume_text(value),
            "hitl_changed": True,
            "observation_pending_step_ids": list(dict.fromkeys([
                *state.get("observation_pending_step_ids", []),
                step_id,
            ])),
        }

    async def observe_results_node(state: GraphV2State) -> dict[str, Any]:
        """실제 결과와 HITL 답변으로 pending 단계만 구체화한다."""

        raw_plan = state.get("task_plan")
        if not raw_plan:
            return {"planning_status": "failed"}
        plan = TaskPlan.model_validate(raw_plan)
        pending_observation = list(state.get("observation_pending_step_ids", []))
        observer = getattr(active_router, "observe", None)
        if not callable(observer):
            # 구형 테스트 router는 의미 해석 단계가 없다. 조회 결과를 소비한
            # 것으로 표시하고 기존 direct binding 경로를 계속 사용한다.
            return {
                "observed_step_ids": list(dict.fromkeys([
                    *state.get("observed_step_ids", []),
                    *pending_observation,
                ])),
                "observation_pending_step_ids": [],
                "human_reply": None,
                "hitl_changed": False,
            }

        request = PlanObservationRequest(
            question=state.get("question", ""),
            currentPlan=plan,
            stepStatuses=dict(state.get("step_statuses", {})),
            stepResults=dict(state.get("step_results", {})),
            stepErrors=dict(state.get("step_errors", {})),
            observedStepIds=list(state.get("observed_step_ids", [])),
            conversationHistory=list(state.get("conversation_history", [])),
            requestNow=state.get("request_now"),
            humanReply=state.get("human_reply"),
            feedback=list(state.get("planner_feedback", [])),
        )
        try:
            raw = await observer(request)
            decision = (
                raw
                if isinstance(raw, PlanObservationDecision)
                else PlanObservationDecision.model_validate(raw)
            )
            applied = apply_observation_decision(
                plan,
                decision,
                dict(state.get("step_statuses", {})),
            )
            statuses = dict(state.get("step_statuses", {}))
            for step_id in applied.skipped_step_ids:
                statuses[step_id] = StepStatus.SKIPPED.value
            for step in applied.plan.steps:
                statuses.setdefault(step.id, StepStatus.PENDING.value)
            validation = validate_task_plan(applied.plan, allow_deferred_inputs=True)
            facts = dict(state.get("observed_facts", {}))
            facts.update(applied.facts)
            if decision.status == "clarify":
                planning_status = "clarify"
                missing_fields = list(decision.missing_fields)
            elif decision.status == "blocked":
                planning_status = "failed"
                missing_fields = []
            elif validation.status != "allow":
                planning_status = validation.status
                missing_fields = list(validation.missing_fields)
            else:
                planning_status = "allow"
                missing_fields = []
            logger.info(
                "graph-v2-observe stage=apply status=%s observed=%s patches=%s added=%s missing=%s",
                decision.status,
                pending_observation,
                [patch.step_id for patch in decision.step_patches],
                [step.id for step in decision.additional_steps],
                missing_fields,
            )
            return {
                "task_plan": applied.plan.model_dump(mode="json", by_alias=True),
                "step_statuses": statuses,
                "validation_result": validation.model_dump(mode="json", by_alias=True),
                "planning_status": planning_status,
                "missing_fields": missing_fields,
                "pending_action": (
                    {"source": "observation"}
                    if planning_status == "clarify"
                    else None
                ),
                "observation_decision": decision.model_dump(mode="json", by_alias=True),
                "observed_facts": facts,
                "observed_step_ids": list(dict.fromkeys([
                    *state.get("observed_step_ids", []),
                    *pending_observation,
                ])),
                "observation_pending_step_ids": [],
                "observation_count": int(state.get("observation_count", 0)) + 1,
                "human_reply": None,
                "hitl_changed": False,
                "planner_feedback": [],
                "repair_count": int(state.get("repair_count", 0)) + (1 if state.get("planner_feedback") else 0),
            }
        except Exception as exc:
            logger.exception("graph-v2-observe stage=failed error=%s", type(exc).__name__)
            return {
                "planning_status": "failed",
                "observation_pending_step_ids": [],
                "human_reply": None,
            }

    def find_ready_node(state: GraphV2State) -> dict[str, Any]:
        """현재 결과로 실행할 수 있는 단계를 찾는다."""

        raw_plan = state.get("task_plan")
        if not raw_plan:
            return {"ready_step_ids": []}
        plan = TaskPlan.model_validate(raw_plan)
        statuses = dict(state.get("step_statuses", {}))
        for step in plan.steps:
            statuses.setdefault(step.id, step.status.value)
        # 실패한 조회 뒤에도 Observer가 대체 검색 단계와 새 의존성을 만들 수
        # 있으므로 하위 단계를 여기서 영구 차단하지 않는다. 복구 경로가 정말
        # 없을 때 verify_plan_node가 남은 단계를 blocked로 확정한다.
        ready: list[TaskStep] = []
        for step in plan.steps:
            # READY is a resumable queue state, not a terminal state. A HITL
            # selection can pause the graph after another branch was already
            # marked READY; keep that branch executable on the next pass.
            status = statuses.get(step.id)
            if status not in {StepStatus.PENDING.value, StepStatus.READY.value}:
                continue
            if any(statuses.get(dep) != StepStatus.SUCCEEDED.value for dep in step.depends_on):
                continue
            if step.requires_approval and state.get("approval_state") != "approved":
                continue
            ready.append(step)
            statuses[step.id] = StepStatus.READY.value
        logger.info("graph-v2-step stage=ready planId=%s steps=%s", plan.plan_id, [step.id for step in ready])
        return {"step_statuses": statuses, "ready_step_ids": [step.id for step in ready]}

    async def execute_ready_node(state: GraphV2State) -> dict[str, Any]:
        """ready wave를 실행하고 결과·상태를 누적한다."""

        raw_plan = state.get("task_plan")
        if not raw_plan:
            return {}
        plan = TaskPlan.model_validate(raw_plan)
        ready_ids = set(state.get("ready_step_ids", []))
        ready = [step for step in plan.steps if step.id in ready_ids]
        if not ready:
            return {}
        statuses = dict(state.get("step_statuses", {}))
        for step in ready:
            statuses[step.id] = StepStatus.RUNNING.value
            logger.info(
                "graph-v2-step stage=start planId=%s stepId=%s tool=%s operation=%s dependsOn=%s",
                plan.plan_id,
                step.id,
                step.tool.value,
                step.operation.value,
                step.depends_on,
            )
        result_list = await executor.execute_ready_wave(ready, dict(state.get("step_results", {})))
        step_results = dict(state.get("step_results", {}))
        step_errors = dict(state.get("step_errors", {}))
        for item in result_list:
            if item.status == "succeeded":
                statuses[item.step_id] = StepStatus.SUCCEEDED.value
                step_results[item.step_id] = item.output or {}
                logger.info("graph-v2-step stage=end planId=%s stepId=%s status=succeeded", plan.plan_id, item.step_id)
            else:
                statuses[item.step_id] = StepStatus.FAILED.value
                step_errors[item.step_id] = item.error_code or "AGENT_TOOL_ERROR"
                logger.info(
                    "graph-v2-step stage=end planId=%s stepId=%s status=failed error=%s",
                    plan.plan_id,
                    item.step_id,
                    item.error_code or "AGENT_TOOL_ERROR",
                )
        pending_selections = _ambiguous_selections(plan, result_list)
        observed_read_steps = [
            item.step_id
            for item in result_list
            if _is_read_step(plan, item.step_id)
        ]
        if pending_selections:
            logger.info(
                "graph-v2-hitl stage=selection-wait count=%s selections=%s",
                len(pending_selections),
                [(item["stepId"], item["kind"], len(item["candidates"])) for item in pending_selections],
            )
        return {
            "step_statuses": statuses,
            "step_results": step_results,
            "step_errors": step_errors,
            "ready_step_ids": [],
            "pending_selection": pending_selections[0] if pending_selections else None,
            "pending_selections": pending_selections,
            "observation_pending_step_ids": observed_read_steps,
            "messages": _tool_messages(plan, result_list),
        }

    def draft_mutations_node(state: GraphV2State) -> dict[str, Any]:
        """write 단계 실행 전에 하나의 변경 초안을 승인받는다."""

        plan = TaskPlan.model_validate(state["task_plan"])
        actions = [
            {
                "stepId": step.id,
                "tool": step.tool.value,
                "operation": step.operation.value,
                "args": _safe_preview_args(step.args),
            }
            for step in plan.steps
            if step.requires_approval and state.get("step_statuses", {}).get(step.id) not in {
                StepStatus.SUCCEEDED.value,
                StepStatus.FAILED.value,
                StepStatus.BLOCKED.value,
            }
        ]
        value = interrupt({
            "type": "approval",
            "question": "다음 변경 계획을 적용할까요? 승인 또는 취소를 입력해 주세요.",
            "actions": actions,
        })
        approved = _approval_value(value)
        logger.info("graph-v2-approval planId=%s decision=%s", plan.plan_id, "approved" if approved else "rejected")
        return {"approval_state": "approved" if approved else "rejected"}

    def apply_mutations_node(state: GraphV2State) -> dict[str, Any]:
        """승인 상태를 확인한 뒤 ready 탐색으로 되돌린다."""

        if state.get("approval_state") != "approved":
            return {"final_status": "cancelled"}
        return {}

    def verify_plan_node(state: GraphV2State) -> dict[str, Any]:
        """모든 단계의 최종 상태를 성공·부분 실패로 집계한다."""

        statuses = dict(state.get("step_statuses", {}))
        # Observer까지 거친 뒤에도 실행할 수 없는 pending 단계는 성공으로
        # 오인하지 않도록 최종 상태에서 blocked로 닫는다.
        for step_id, status in list(statuses.items()):
            if status in {StepStatus.PENDING.value, StepStatus.READY.value, StepStatus.RUNNING.value}:
                statuses[step_id] = StepStatus.BLOCKED.value
        failed = [step_id for step_id, status in statuses.items() if status in {StepStatus.FAILED.value, StepStatus.BLOCKED.value}]
        succeeded = [step_id for step_id, status in statuses.items() if status == StepStatus.SUCCEEDED.value]
        if failed and succeeded:
            final_status = "partial"
        elif failed:
            final_status = "failed"
        else:
            final_status = "completed"
        return {"final_status": final_status, "step_statuses": statuses}

    def format_plan_result_node(state: GraphV2State) -> dict[str, Any]:
        """v2 실행 결과를 기존 AgentResponse envelope로 변환한다."""

        raw_plan = state.get("task_plan")
        plan = TaskPlan.model_validate(raw_plan) if raw_plan else None
        statuses = dict(state.get("step_statuses", {}))
        final_status = state.get("final_status") or _derive_final_status(state)
        if state.get("planning_status") == "unsupported":
            status = "completed"
            answer = "Serinder가 지원하지 않는 요청이에요. 공지, 시간표, 일정, Todo 작업으로 말해 주세요."
        elif state.get("planning_status") == "failed":
            status = "error"
            reason = state.get("planning_reason")
            if reason == "HITL_RETRY_LIMIT":
                answer = "같은 답변이 반복되어 요청을 종료했어요. 필요한 정보를 구체적으로 다시 요청해 주세요."
            elif reason == "CANDIDATE_RECOVERY_EXHAUSTED":
                answer = "요청을 처리할 도구를 찾지 못했어요. 요청 내용을 더 구체적으로 다시 말해 주세요."
            else:
                answer = "Agent 실행 계획을 만들지 못했어요. 잠시 후 다시 시도해 주세요."
        elif state.get("planning_status") in {"clarify", "deny"}:
            # A plan can exist even when its validator rejected it. Do not let
            # a mutation flag on that invalid plan accidentally expose an
            # ``awaiting_approval`` response or resume a finished graph.
            status = "needs_input" if state.get("planning_status") == "clarify" else "error"
            answer = _plan_clarification(state.get("missing_fields", []), state.get("judge_decision"))
        elif final_status == "cancelled":
            status = "cancelled"
            answer = "변경을 취소했어요."
        elif final_status == "partial":
            status = "completed"
            answer = "일부 단계만 적용했어요. 실패한 단계는 다시 확인해 주세요."
        elif plan and any(step.requires_approval for step in plan.steps) and state.get("approval_state") != "approved":
            status = "awaiting_approval"
            answer = "변경 계획 승인이 필요해요."
        else:
            status = "completed"
            answer = "요청한 작업을 처리했어요."
        intent = coerce_intent(plan.goal if plan else AgentIntent.UNSUPPORTED)
        response = AgentResponse(
            intent=intent,
            tool=plan.steps[0].tool.value if plan and plan.steps else None,
            answer=answer,
            data={"steps": dict(state.get("step_results", {}))},
            status=status,
            metadata={
                "graphVersion": "v2",
                "planId": plan.plan_id if plan else None,
                "intentPlan": state.get("intent_plan"),
                "candidateValidation": state.get("candidate_validation"),
                "candidateRecovery": dict(state.get("candidate_recovery", {})),
                "candidateRecoveryCount": int(state.get("candidate_recovery_count", 0)),
                "planningReason": state.get("planning_reason"),
                "originalQuestion": state.get("original_question") or state.get("question"),
                "taskPlan": raw_plan,
                "finalStatus": final_status,
                "stepStatuses": statuses,
                "stepResults": dict(state.get("step_results", {})),
                "stepErrors": dict(state.get("step_errors", {})),
                "judge": state.get("judge_decision"),
                "judgeMode": "on" if active_judge is not None else "off",
                "judgeSkipped": active_judge is None,
                "plannerMode": planner_mode,
                "judgeReasons": state.get("judge_reasons", []),
                "validationIssues": _validation_issue_payload(state),
                "toolCalls": [step.tool.value for step in plan.steps] if plan else [],
                "planSteps": [
                    {
                        "id": step.id,
                        "tool": step.tool.value,
                        "operation": step.operation.value,
                        "dependsOn": list(step.depends_on),
                        "requiresApproval": step.requires_approval,
                        "status": statuses.get(step.id, step.status.value),
                    }
                    for step in plan.steps
                ] if plan else [],
                "missingFields": state.get("missing_fields", []),
                "observedFacts": dict(state.get("observed_facts", {})),
                "observationDecision": state.get("observation_decision"),
                "observationCount": int(state.get("observation_count", 0)),
            },
            threadId=state.get("thread_id"),
        )
        message_id = state.get("request_message_id") or uuid.uuid4().hex
        assistant = AIMessage(
            id=f"ai:{message_id}",
            content=response.answer,
            name="Serinder AI",
            additional_kwargs={"response": response.model_dump(mode="json", by_alias=True)},
        )
        return {"response": response, "messages": [assistant]}

    def route_after_validation(state: GraphV2State) -> str:
        if state.get("planning_status") == "clarify":
            return "ask_plan_input"
        if (
            state.get("planning_status") == "deny"
            and state.get("validation_result")
            and int(state.get("repair_count", 0)) < 1
        ):
            return "repair_task_plan"
        if state.get("planning_status") != "allow":
            return "format_plan_result"
        return "find_ready_steps"

    def route_after_gate(state: GraphV2State) -> str:
        # Judge OFF means only the semantic Judge call is skipped. Contract
        # validation, approval, and the rest of the graph still run.
        return "judge_task_plan" if state.get("judge_required") and active_judge is not None else "draft_mutations"

    def route_after_judge(state: GraphV2State) -> str:
        decision = (state.get("judge_decision") or {}).get("verdict")
        if decision == "revise":
            return "repair_task_plan" if int(state.get("repair_count", 0)) < 1 else "format_plan_result"
        if decision == "clarify":
            return "ask_plan_input"
        if decision == "deny":
            return "format_plan_result"
        return "draft_mutations"

    def route_after_plan_input(state: GraphV2State) -> str:
        action = state.get("pending_action") or {}
        if action.get("source") == "hitl_limit":
            return "format_plan_result"
        return "observe_results_and_plan" if action.get("source") == "observation" else "build_task_plan"

    def route_after_observation(state: GraphV2State) -> str:
        if state.get("planning_status") == "clarify":
            return "ask_plan_input"
        if state.get("planning_status") != "allow":
            return "format_plan_result"
        return "find_ready_steps"

    def route_after_execution(state: GraphV2State) -> str:
        if state.get("pending_selections") or state.get("pending_selection"):
            return "ask_step_selection"
        if state.get("observation_pending_step_ids"):
            return "observe_results_and_plan"
        return "find_ready_steps"

    def route_after_ready(state: GraphV2State) -> str:
        plan = TaskPlan.model_validate(state["task_plan"]) if state.get("task_plan") else None
        statuses = state.get("step_statuses", {})
        if state.get("pending_selections") or state.get("pending_selection"):
            return "ask_step_selection"
        pending_mutations = bool(plan and any(
            step.requires_approval and statuses.get(step.id) not in {
                StepStatus.SUCCEEDED.value, StepStatus.FAILED.value, StepStatus.BLOCKED.value
            }
            for step in plan.steps
        ))
        approvable_mutations = bool(plan and any(
            step.requires_approval
            and statuses.get(step.id) in {StepStatus.PENDING.value, StepStatus.READY.value}
            and all(statuses.get(dep) == StepStatus.SUCCEEDED.value for dep in step.depends_on)
            for step in plan.steps
        ))
        if state.get("approval_state") == "rejected":
            return "verify_plan"
        if state.get("ready_step_ids"):
            return "execute_ready_steps"
        if pending_mutations and approvable_mutations and state.get("approval_state") != "approved":
            return "judge_gate"
        if plan and all(statuses.get(step.id) in {
            StepStatus.SUCCEEDED.value, StepStatus.FAILED.value, StepStatus.BLOCKED.value, StepStatus.SKIPPED.value
        } for step in plan.steps):
            return "verify_plan"
        # No ready steps and no terminal state means an invalid runtime DAG.
        return "verify_plan"

    def route_after_apply(state: GraphV2State) -> str:
        return "apply_mutations" if state.get("approval_state") == "approved" else "verify_plan"

    builder = StateGraph(GraphV2State)
    builder.add_node("build_task_plan", build_task_plan)
    builder.add_node("repair_task_plan", repair_task_plan_node)
    builder.add_node("validate_task_plan", validate_plan_node)
    builder.add_node("judge_gate", judge_gate_node)
    builder.add_node("judge_task_plan", judge_plan_node)
    builder.add_node("ask_plan_input", ask_plan_input)
    builder.add_node("ask_step_selection", ask_step_selection)
    builder.add_node("observe_results_and_plan", observe_results_node)
    builder.add_node("find_ready_steps", find_ready_node)
    builder.add_node("execute_ready_steps", execute_ready_node)
    builder.add_node("draft_mutations", draft_mutations_node)
    builder.add_node("apply_mutations", apply_mutations_node)
    builder.add_node("verify_plan", verify_plan_node)
    builder.add_node("format_plan_result", format_plan_result_node)
    builder.add_edge(START, "build_task_plan")
    builder.add_edge("build_task_plan", "validate_task_plan")
    builder.add_conditional_edges(
        "validate_task_plan",
        route_after_validation,
        {
            "ask_plan_input": "ask_plan_input",
            "repair_task_plan": "repair_task_plan",
            "find_ready_steps": "find_ready_steps",
            "judge_gate": "judge_gate",
            "format_plan_result": "format_plan_result",
        },
    )
    builder.add_edge("repair_task_plan", "validate_task_plan")
    builder.add_conditional_edges("ask_plan_input", route_after_plan_input, {
        "observe_results_and_plan": "observe_results_and_plan",
        "build_task_plan": "build_task_plan",
        "format_plan_result": "format_plan_result",
    })
    builder.add_edge("ask_step_selection", "build_task_plan")
    builder.add_conditional_edges("observe_results_and_plan", route_after_observation, {
        "ask_plan_input": "ask_plan_input",
        "find_ready_steps": "find_ready_steps",
        "format_plan_result": "format_plan_result",
    })
    builder.add_conditional_edges("judge_gate", route_after_gate, {"judge_task_plan": "judge_task_plan", "draft_mutations": "draft_mutations"})
    builder.add_conditional_edges(
        "judge_task_plan",
        route_after_judge,
        {
            "repair_task_plan": "repair_task_plan",
            "ask_plan_input": "ask_plan_input",
            "format_plan_result": "format_plan_result",
            "draft_mutations": "draft_mutations",
            "observe_results_and_plan": "observe_results_and_plan",
        },
    )
    builder.add_conditional_edges(
        "find_ready_steps",
        route_after_ready,
        {
            "execute_ready_steps": "execute_ready_steps",
            "ask_step_selection": "ask_step_selection",
            "draft_mutations": "draft_mutations",
            "judge_gate": "judge_gate",
            "verify_plan": "verify_plan",
        },
    )
    builder.add_conditional_edges("execute_ready_steps", route_after_execution, {
        "ask_step_selection": "ask_step_selection",
        "observe_results_and_plan": "observe_results_and_plan",
        "find_ready_steps": "find_ready_steps",
    })
    builder.add_conditional_edges("draft_mutations", route_after_apply, {"apply_mutations": "apply_mutations", "verify_plan": "verify_plan"})
    builder.add_edge("apply_mutations", "find_ready_steps")
    builder.add_edge("verify_plan", "format_plan_result")
    builder.add_edge("format_plan_result", END)
    return builder.compile(checkpointer=saver)


async def run_agent_v2(
    question: str,
    cookie: str,
    client,
    router=None,
    *,
    checkpointer=None,
    thread_id: str | None = None,
    resume: Any | None = None,
    history: list[Any] | None = None,
    now: datetime | None = None,
    message_id: str | None = None,
    message_sink: Callable[[Any], Any] | None = None,
) -> AgentResponse:
    """Graph v2를 새 질문 또는 같은 thread HITL resume으로 실행한다."""

    active_thread = thread_id or uuid.uuid4().hex
    active_message = message_id or uuid.uuid4().hex
    graph = build_graph_v2(client, cookie, router=router, checkpointer=checkpointer)
    config = {"configurable": {"thread_id": active_thread, "checkpoint_ns": "graph-v2"}}
    if resume is None:
        graph_input: Any = {
            "question": question,
            "original_question": question,
            "messages": [HumanMessage(content=question, id=active_message)],
            "conversation_history": list(history or []),
            "request_now": now or datetime.now(SEOUL),
            "request_message_id": active_message,
            "graph_version": "v2",
            "intent_plan": None,
            "candidate_validation": None,
            "candidate_recovery_count": 0,
            "candidate_recovery": {},
            "planning_reason": None,
            "repair_count": 0,
            "planner_feedback": [],
            "step_statuses": {},
            "step_results": {},
            "step_errors": {},
            "pending_selection": None,
            "pending_selections": [],
            "approval_state": None,
            "hitl_changed": False,
            "hitl_count": 0,
            "observed_facts": {},
            "observed_step_ids": [],
            "observation_pending_step_ids": [],
            "observation_decision": None,
            "observation_count": 0,
        }
    else:
        graph_input = Command(
            resume=resume,
            update={
                "messages": [HumanMessage(content=_resume_text(resume), id=active_message)],
                "request_message_id": active_message,
            },
        )
    try:
        result = await graph.ainvoke(graph_input, config=config)
    except Exception as exc:
        logger.exception("graph-v2 failed: %s", type(exc).__name__)
        return AgentResponse(
            intent=AgentIntent.UNSUPPORTED,
            answer="Graph v2 요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.",
            status="error",
            threadId=active_thread,
            metadata={"graphVersion": "v2", "errorCode": "GRAPH_V2_ERROR"},
        )

    if message_sink is not None:
        await _emit_message_sink(result.get("messages", []), message_sink)
    interrupt_data = result.get("__interrupt__")
    if interrupt_data:
        value = interrupt_data[0].value
        interrupt_type = value.get("type") if isinstance(value, dict) else "fields"
        status = "awaiting_approval" if interrupt_type == "approval" else "needs_input"
        metadata = {
            "graphVersion": "v2",
            "missingFields": result.get("missing_fields", []),
            "inputSchema": value.get("inputSchema") if isinstance(value, dict) else None,
            "observedFacts": dict(result.get("observed_facts", {})),
            "observationDecision": result.get("observation_decision"),
            "observationCount": int(result.get("observation_count", 0)),
            "taskPlan": result.get("task_plan"),
            "stepStatuses": dict(result.get("step_statuses", {})),
            "stepResults": dict(result.get("step_results", {})),
            "originalQuestion": result.get("original_question") or result.get("question"),
            "candidateRecovery": dict(result.get("candidate_recovery", {})),
            "candidateRecoveryCount": int(result.get("candidate_recovery_count", 0)),
            "planningReason": result.get("planning_reason"),
            "judgeMode": "on" if getattr(router, "judge_model", None) is not None else "off",
            "plannerMode": getattr(
                router,
                "planner_mode",
                "llm" if callable(getattr(router, "task_plan", None)) else "fallback",
            ),
        }
        if isinstance(value, dict) and value.get("selectionType"):
            metadata.update({
                "selectionType": value.get("selectionType"),
                "candidateOptions": value.get("candidates", []),
            })
        if isinstance(value, dict) and value.get("actions") is not None:
            metadata["actions"] = value["actions"]
        return AgentResponse(
            intent=_intent_from_state(result),
            answer=value.get("question", "추가 정보가 필요합니다.") if isinstance(value, dict) else str(value),
            status=status,
            threadId=active_thread,
            pendingQuestion=value.get("question") if isinstance(value, dict) else str(value),
            metadata=metadata,
        )
    response = result.get("response")
    if isinstance(response, AgentResponse):
        return response.model_copy(update={"thread_id": active_thread})
    if isinstance(response, dict):
        return AgentResponse.model_validate(response).model_copy(update={"thread_id": active_thread})
    return AgentResponse(
        intent=_intent_from_state(result),
        answer="Graph v2 응답을 만들지 못했어요.",
        status="error",
        threadId=active_thread,
        metadata={"graphVersion": "v2", "errorCode": "MISSING_RESPONSE"},
    )


def _validation_from_state(state: GraphV2State) -> PlanValidationResult | None:
    raw = state.get("validation_result")
    return PlanValidationResult.model_validate(raw) if raw else None


def _validation_issue_payload(state: GraphV2State) -> list[dict[str, Any]]:
    validation = _validation_from_state(state)
    return [issue.model_dump(mode="json") for issue in validation.issues] if validation else []


def _derive_final_status(state: GraphV2State) -> str:
    if state.get("approval_state") == "rejected":
        return "cancelled"
    statuses = state.get("step_statuses", {})
    if any(status == StepStatus.FAILED.value for status in statuses.values()):
        return "partial" if any(status == StepStatus.SUCCEEDED.value for status in statuses.values()) else "failed"
    return "completed"


def _intent_from_state(state: dict[str, Any]) -> AgentIntent:
    plan = state.get("task_plan")
    if isinstance(plan, dict):
        return coerce_intent(plan.get("goal"))
    return AgentIntent.UNSUPPORTED


def _tool_messages(plan: TaskPlan, results: list[Any]) -> list[Any]:
    """ToolMessage를 남겨 chat store와 다음 LLM 문맥이 실행 결과를 볼 수 있게 한다."""

    from langchain_core.messages import ToolMessage
    import json

    messages = []
    for result in results:
        content = json.dumps(result.model_dump(mode="json", by_alias=True), ensure_ascii=False, default=str)
        step = next((item for item in plan.steps if item.id == result.step_id), None)
        messages.append(
            ToolMessage(
                id=f"tool:{uuid.uuid4().hex}",
                content=content,
                name=step.tool.value if step else "tool",
                tool_call_id=f"tool-call:{uuid.uuid4().hex}",
            )
        )
    return messages


def _safe_preview_args(args: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in args.items() if not key.startswith("_")}


def _is_read_step(plan: TaskPlan, step_id: str) -> bool:
    """실제 결과를 Observer가 읽어야 하는 read-only 단계인지 확인한다."""

    from .contracts import TOOL_CONTRACTS

    step = next((item for item in plan.steps if item.id == step_id), None)
    contract = TOOL_CONTRACTS.get(step.tool) if step is not None else None
    return bool(contract and contract.read_only)


def _ambiguous_selections(plan: TaskPlan, results: list[Any]) -> list[dict[str, Any]]:
    """후속 binding에 선택 결과가 필요한 모든 다중 후보를 HITL queue로 만든다."""

    dependent_paths = {
        (binding.source_step_id, binding.source_path)
        for step in plan.steps
        for binding in step.input_bindings
    }
    selections: list[dict[str, Any]] = []
    for item in results:
        if item.status != "succeeded" or not isinstance(item.output, dict):
            continue
        step = next((candidate for candidate in plan.steps if candidate.id == item.step_id), None)
        if step is None:
            continue
        if step.tool is ToolName.ACADEMIC_SEARCH:
            candidates = item.output.get("candidates") or item.output.get("notices")
            kind = "notice"
            source_path = "selectedNotice.id"
        elif step.tool is ToolName.TODO_RESOLVE:
            candidates = item.output.get("candidates")
            kind = "todo"
            source_path = "selectedTodo.id"
        else:
            continue
        if isinstance(candidates, list) and len(candidates) > 1 and (step.id, source_path) in dependent_paths:
            selections.append({"stepId": step.id, "kind": kind, "candidates": candidates[:5]})
    return selections


def _selection_index(value: Any, count: int) -> int | None:
    """번호·선택값을 후보 index로 변환한다."""

    raw = value.get("selection") if isinstance(value, dict) else value
    text = str(raw or "").strip()
    match = re.search(r"\d+", text)
    if match:
        index = int(match.group()) - 1
        return index if 0 <= index < count else None
    return None


def _approval_value(value: Any) -> bool:
    if isinstance(value, dict) and "approved" in value:
        return value["approved"] is True
    raw = value.get("decision") if isinstance(value, dict) else value
    return str(raw or "").strip().casefold() in {"승인", "확인", "진행", "예", "네", "yes", "y", "approve", "approved"}


def _resume_text(value: Any) -> str:
    if isinstance(value, dict):
        for key in ("answer", "value", "text", "selection", "decision"):
            if value.get(key) is not None:
                return str(value[key])
    return str(value or "")


def _field_example(field: str) -> str:
    lowered = field.casefold()
    if "date" in lowered or "day" in lowered:
        return "예: 9월 11일"
    if "time" in lowered or lowered in {"start", "시작"}:
        return "예: 오후 3시"
    if "duration" in lowered:
        return "예: 60분"
    if "query" in lowered or "title" in lowered or "subject" in lowered:
        return "예: 운영체제 과제"
    return "예: 필요한 정보를 자연어로 입력"


def _plan_clarification(fields: list[str], judge: dict[str, Any] | None) -> str:
    if judge and judge.get("reason"):
        prefix = f"{judge['reason']} "
    else:
        prefix = ""
    labels = ", ".join(fields) if fields else "추가 정보"
    return f"{prefix}{labels} 정보를 알려주세요. 예시 형식 그대로가 아니어도 자연어로 입력할 수 있어요."


async def _emit_message_sink(messages: Any, sink: Callable[[Any], Any]) -> None:
    if not isinstance(messages, list):
        return
    for message in messages:
        outcome = sink(message)
        if inspect.isawaitable(outcome):
            await outcome


__all__ = ["GraphV2State", "build_graph_v2", "run_agent_v2"]
