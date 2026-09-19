#!/usr/bin/env python3
"""실제 LLM TaskPlan 생성과 Graph v1/v2 실행을 분리해 평가한다.

``generate`` 단계는 자연어 질문을 실제 LLM에 보내 IntentPlan과 TaskPlan을
생성하고, ``replay`` 단계는 저장된 구조화 계획을 두 그래프에 동일하게
주입해 fixture backend에서 끝까지 실행한다. 따라서 생성 품질과 그래프
실행 품질을 한 번에 섞지 않고 각각 확인할 수 있다.

운영 Java/eCampus에는 요청하지 않는다. fixture backend는 공개 BackendClient
메서드만 구현하므로 도구 호출·HITL·승인·post-write 흐름을 안전하게 재현한다.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import logging
import re
import sys
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
SCRIPTS_DIR = AGENT_DIR / "scripts"
for path in (SRC_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from evaluate_fixture_e2e import FixtureBackendClient, FIXTURE_COOKIE, REFERENCE_NOW  # noqa: E402
from outcome_evaluator import score_case  # noqa: E402
from serinder_agent.config import Settings  # noqa: E402
from serinder_agent.dynamic_planner import _task_plan_from_llm_decision  # noqa: E402
from serinder_agent.graph import run_agent  # noqa: E402
from serinder_agent.graph_v2 import run_agent_v2  # noqa: E402
from serinder_agent.models import AgentResponse, IntentPlan  # noqa: E402
from serinder_agent.plan_judge import PlanJudgeDecision  # noqa: E402
from serinder_agent.plan_observer import PlanObservationDecision  # noqa: E402
from serinder_agent.plan_validator import validate_task_plan  # noqa: E402
from serinder_agent.router import create_question_router  # noqa: E402
from serinder_agent.router import supplement_intent_plan  # noqa: E402
from serinder_agent.task_plan import (  # noqa: E402
    LLMTaskPlanDecision,
    TaskPlanGenerationRequest,
    TaskPlan,
)
from serinder_agent.v3.selection import candidate_match as _displayed_candidate_matches  # noqa: E402


LOGGER = logging.getLogger("llm-task-plan-e2e")
DEFAULT_MANIFEST = AGENT_DIR / "evaluations" / "dynamic-challenge-60-cases.json"
DEFAULT_HITL_REPLIES = AGENT_DIR / "evaluations" / "dynamic-challenge-60-hitl-replies.json"
DEFAULT_PLANS = AGENT_DIR / "evaluations" / "llm-task-plan-e2e-plans.json"
DEFAULT_JSON = AGENT_DIR / "evaluations" / "llm-task-plan-e2e-results.json"
DEFAULT_MARKDOWN = AGENT_DIR / "evaluations" / "llm-task-plan-e2e-report.md"


def load_cases(
    path: Path = DEFAULT_MANIFEST,
    *,
    limit: int | None = None,
    hitl_replies_path: Path | None = DEFAULT_HITL_REPLIES,
    require_audited: bool = False,
) -> list[dict[str, Any]]:
    """challenge manifest와 케이스별 HITL 답변 Fixture를 함께 읽는다."""

    manifest = json.loads(path.read_text(encoding="utf-8"))
    is_contract = isinstance(manifest, dict) and manifest.get("schemaVersion") == "v3-evaluation-contract/1"
    cases = manifest.get("cases") if is_contract else manifest
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"manifest is empty or invalid: {path}")
    if len({case.get("id") for case in cases}) != len(cases):
        raise ValueError("manifest case ids must be unique")
    if is_contract and require_audited and (
        not manifest.get("officialComparisonReady")
        or any(
            not (case.get("audit") or {}).get("complete")
            or not (case.get("audit") or {}).get("sources")
            or (case.get("audit") or {}).get("status") not in {"verified", "manual_review"}
            or ((case.get("audit") or {}).get("status") == "manual_review" and not all(
                item.get("id") and item.get("criterion") and item.get("reason")
                for item in ((case.get("expectedOutcome") or {}).get("manualReview") or [{}])
            ))
            for case in cases
        )
    ):
        raise ValueError("evaluation contract audit incomplete; official execution blocked")
    if not is_contract and hitl_replies_path is not None and hitl_replies_path.exists():
        payload = json.loads(hitl_replies_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"HITL reply fixture must be an object: {hitl_replies_path}")
        defaults = payload.get("_defaults") or {}
        if not isinstance(defaults, dict):
            raise ValueError("HITL reply defaults must be an object")
        for case in cases:
            override = payload.get(str(case.get("id")))
            if not isinstance(override, dict):
                continue
            policy: dict[str, Any] = {
                key: value
                for key, value in defaults.items()
            }
            for key, value in override.items():
                if key == "selection" and isinstance(value, dict):
                    selection = dict(defaults.get("selection") or {})
                    selection.update(value)
                    policy[key] = selection
                elif key == "fields" and isinstance(value, list):
                    policy[key] = list(value)
                else:
                    policy[key] = value
            case["hitlReplies"] = policy
    if path.resolve() == DEFAULT_MANIFEST.resolve():
        missing_policy = [str(case.get("id")) for case in cases if not isinstance(case.get("hitlReplies"), dict)]
        if missing_policy:
            raise ValueError(f"missing case-specific HITL reply fixture: {', '.join(missing_policy)}")
    return cases[:limit] if limit else cases


def redact_trace(value: Any) -> Any:
    """로그·결과 JSON에서 cookie/token 같은 인증값을 재귀적으로 가린다."""

    sensitive = re.compile(
        r"(?:cookie|token|auth|authorization|api[_-]?key|secret|password)",
        re.IGNORECASE,
    )
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            redacted[str(key)] = "[REDACTED]" if sensitive.search(str(key)) else redact_trace(item)
        return redacted
    if isinstance(value, list):
        return [redact_trace(item) for item in value]
    if isinstance(value, tuple):
        return [redact_trace(item) for item in value]
    return value


def _string(value: Any) -> str:
    """enum·문자열을 비교 가능한 문자열로 바꾼다."""

    return str(getattr(value, "value", value))


def _decision_steps(plan: Any) -> list[dict[str, Any]]:
    """LLM decision·TaskPlan·dict에서 단계 목록을 공통 shape으로 추출한다."""

    if isinstance(plan, (LLMTaskPlanDecision, TaskPlan)):
        steps = plan.steps
    elif isinstance(plan, dict):
        steps = plan.get("steps") or []
    else:
        steps = getattr(plan, "steps", []) or []
    normalized: list[dict[str, Any]] = []
    for raw in steps:
        if isinstance(raw, dict):
            normalized.append(raw)
        else:
            normalized.append(raw.model_dump(mode="json", by_alias=True))
    return normalized


def score_task_plan(case: dict[str, Any], plan: Any) -> dict[str, Any]:
    """기대 도구 단계·dependency·binding을 LLM TaskPlan과 비교한다.

    필수 단계는 ``tool.operation`` 쌍으로 평가하고, binding은 source path와
    target arg를 함께 본다. 단계 ID는 모델마다 달라질 수 있어 binding의
    원본 ID는 manifest가 명시한 경우에만 엄격하게 비교한다.
    """

    steps = _decision_steps(plan)
    observed_pairs = {
        (_string(step.get("tool")), _string(step.get("operation")))
        for step in steps
        if step.get("tool") and step.get("operation")
    }
    expected_pairs = {
        (_string(item.get("tool")), _string(item.get("operation")))
        for item in case.get("requiredSteps", [])
    }
    missing_steps = [
        f"{tool}.{operation}"
        for tool, operation in sorted(expected_pairs - observed_pairs)
    ]
    extra_steps = [
        f"{tool}.{operation}"
        for tool, operation in sorted(observed_pairs - expected_pairs)
    ]

    dependency_edges = sorted(
        [
            [str(dep), str(step.get("id"))]
            for step in steps
            for dep in (step.get("dependsOn") or step.get("depends_on") or [])
        ]
    )
    observed_bindings: list[dict[str, str | None]] = []
    for step in steps:
        for binding in step.get("inputBindings") or step.get("input_bindings") or []:
            observed_bindings.append(
                {
                    "sourceStep": str(binding.get("sourceStepId") or binding.get("source_step_id") or ""),
                    "sourcePath": str(binding.get("sourcePath") or binding.get("source_path") or ""),
                    "targetArg": str(binding.get("targetArg") or binding.get("target_arg") or ""),
                    "targetStep": str(step.get("id") or ""),
                }
            )

    missing_bindings: list[dict[str, Any]] = []
    for expected in case.get("requiredBindings", []) or []:
        source_step = expected.get("sourceStep") or expected.get("sourceStepId")
        source_path = expected.get("sourcePath") or expected.get("source_path")
        target_arg = expected.get("targetArg") or expected.get("target_arg")
        matches = [
            item
            for item in observed_bindings
            if item["sourcePath"] == source_path and item["targetArg"] == target_arg
            and (not source_step or item["sourceStep"] == source_step)
        ]
        if not matches:
            missing_bindings.append(
                {
                    "sourceStep": source_step,
                    "sourcePath": source_path,
                    "targetArg": target_arg,
                }
            )

    return {
        "passed": not missing_steps and not missing_bindings,
        "missingSteps": missing_steps,
        "extraSteps": extra_steps,
        "missingBindings": missing_bindings,
        "dependencyEdges": dependency_edges,
        "bindingCount": len(observed_bindings),
        "stepCount": len(steps),
    }


class RecordingJudge:
    """실제 Judge 응답을 보존하면서 Graph v2에 전달하는 얇은 계측기."""

    def __init__(self, delegate: Any):
        self.delegate = delegate
        self.decisions: list[dict[str, Any]] = []

    async def ainvoke(self, messages: list[Any]) -> PlanJudgeDecision:
        raw = await self.delegate.ainvoke(messages)
        decision = raw if isinstance(raw, PlanJudgeDecision) else PlanJudgeDecision.model_validate(raw)
        self.decisions.append(decision.model_dump(mode="json", by_alias=True))
        return decision


class ReplayRouter:
    """저장된 초기 계획을 재현하고 HITL/Judge 재해석은 실제 LLM에 위임한다."""

    source = "llm"

    def __init__(
        self,
        record: dict[str, Any],
        *,
        judge_model: Any | None = None,
        planner_router: Any | None = None,
        repair_router: Any | None = None,
        reinterpret_router: Any | None = None,
        observation_router: Any | None = None,
    ):
        self._intent_plan = IntentPlan.model_validate(record["intentPlan"])
        self._task_plan = LLMTaskPlanDecision.model_validate(record["taskPlan"])
        self._record_question = str(record.get("question") or "")
        self.judge_model = judge_model
        # ``planner_router`` is used for every post-HITL TaskPlan rebuild. The
        # old repair-only hook remains an alias for callers that already pass
        # it, but Judge OFF must not turn this into initial-plan replay.
        self._planner_router = planner_router or repair_router
        self._repair_router = repair_router
        self._reinterpret_router = reinterpret_router
        self._observation_router = observation_router
        self.observation_decisions: list[dict[str, Any]] = []
        self.replan_count = 0
        self.planner_mode = (
            "llm"
            if callable(getattr(self._planner_router, "task_plan", None))
            else "fallback"
        )
        self.observer_mode = (
            "llm"
            if callable(getattr(self._observation_router, "observe", None))
            else "fallback"
        )

    async def plan(self, question: str, *, history=None, now=None) -> IntentPlan:
        if (
            self._planner_router is not None
            and question.strip() != str(self._record_question).strip()
            and callable(getattr(self._planner_router, "plan", None))
        ):
            try:
                return await self._planner_router.plan(question, history=history, now=now)
            except TypeError:
                return await self._planner_router.plan(question)
        return self._intent_plan

    async def task_plan(self, request: TaskPlanGenerationRequest) -> LLMTaskPlanDecision:
        is_replan = request.current_plan is not None or "사용자 추가 답변:" in request.question
        if not is_replan:
            return self._task_plan
        self.replan_count += 1
        if callable(getattr(self._planner_router, "task_plan", None)):
            return await self._planner_router.task_plan(request)
        # API-key-less fixture runs still cross a distinct replan boundary. A
        # copied decision is explicitly labeled fallback; it is never the
        # silent reuse of the original object and the report exposes the mode.
        LOGGER.warning(
            "fixture-replay stage=replan mode=fallback reason=planner_unavailable count=%s",
            self.replan_count,
        )
        return self._task_plan.model_copy(
            deep=True,
            update={"summary": f"{self._task_plan.summary} (fallback replan)"},
        )

    async def reinterpret(self, request: Any) -> Any:
        """실제 HITL 자연어 재해석기를 호출해 fixture 답변을 production 경로로 보낸다."""

        if self._reinterpret_router is None:
            raise RuntimeError("HITL reinterpret router is not configured")
        reinterpreter = getattr(self._reinterpret_router, "reinterpret", None)
        if not callable(reinterpreter):
            raise RuntimeError("configured HITL router does not expose reinterpret")
        return await reinterpreter(request)

    async def observe(self, request: Any) -> Any:
        """v2 재생에서도 production Observer LLM을 그대로 호출한다."""

        if self._observation_router is None:
            decision = PlanObservationDecision(
                status="complete",
                reason="fixture fallback observer: no LLM observation model",
            )
            self.observation_decisions.append(decision.model_dump(mode="json", by_alias=True))
            LOGGER.warning("fixture-replay stage=observe mode=fallback reason=observer_unavailable")
            return decision
        observer = getattr(self._observation_router, "observe", None)
        if not callable(observer):
            decision = PlanObservationDecision(
                status="complete",
                reason="fixture fallback observer: router has no observe method",
            )
            self.observation_decisions.append(decision.model_dump(mode="json", by_alias=True))
            LOGGER.warning("fixture-replay stage=observe mode=fallback reason=observer_unavailable")
            return decision
        raw = await observer(request)
        decision = raw.model_dump(mode="json", by_alias=True) if hasattr(raw, "model_dump") else dict(raw)
        self.observation_decisions.append(decision)
        return raw


async def _generate_case(router: Any, case: dict[str, Any]) -> dict[str, Any]:
    """실제 LLM route→TaskPlan 두 단계를 한 케이스에 실행한다."""

    # Keep the generated record tied to the exact natural-language case.
    question = str(case["query"])
    record: dict[str, Any] = {
        "caseId": case["id"],
        "category": case.get("category"),
        "question": question,
        "modelSource": "configured-router",
    }
    try:
        intent_plan = await router.plan(question, history=[], now=REFERENCE_NOW)
        # Production Graph v2 applies the same safe DateSpec canonicalization
        # before asking the TaskPlan model, so the replay artifact mirrors the
        # actual boundary (LLM semantics, local date arithmetic only).
        intent_plan = supplement_intent_plan(intent_plan, question, now=REFERENCE_NOW)
        task_request = TaskPlanGenerationRequest(
            question=question,
            intentPlan=intent_plan,
            conversationHistory=[],
            requestNow=REFERENCE_NOW,
        )
        raw_decision = await router.task_plan(task_request)
        task_decision = (
            raw_decision
            if isinstance(raw_decision, LLMTaskPlanDecision)
            else LLMTaskPlanDecision.model_validate(raw_decision)
        )
        record.update(
            {
                "status": "generated",
                "intentPlan": intent_plan.model_dump(mode="json", by_alias=True),
                "taskPlan": task_decision.model_dump(mode="json", by_alias=True),
            }
        )
        record["generationScore"] = score_task_plan(case, task_decision)
        contract_plan = _task_plan_from_llm_decision(intent_plan, task_decision, source="llm")
        # Graph v2는 선행 조회 결과 뒤 Observer가 채울 deferredArgs를
        # 초기 생성 계약에서 허용한다. 실행 직전에는 일반 validator가
        # 다시 구체 인자를 검사한다.
        contract = validate_task_plan(contract_plan, allow_deferred_inputs=True)
        record["contractValidation"] = {
            "status": contract.status,
            "passed": contract.status == "allow",
            "issues": [issue.model_dump(mode="json") for issue in contract.issues],
            "missingFields": list(contract.missing_fields),
        }
        LOGGER.info(
            "llm-plan stage=end case=%s status=generated steps=%s score=%s",
            case["id"],
            len(task_decision.steps),
            record["generationScore"]["passed"],
        )
    except Exception as exc:
        LOGGER.warning("llm-plan stage=end case=%s status=failed errorType=%s", case["id"], type(exc).__name__)
        record.update(
            {
                "status": "failed",
                "errorType": type(exc).__name__,
                "error": str(exc),
            }
        )
    return record


def _created_todo_reply(case, candidates, criteria, observation_context):
    context = observation_context or {}
    initial, current = context.get("initialTodos", {}), context.get("todos", {})
    created_ids = {str(event["output"]["id"]) for event in context.get("events", [])
                   if event.get("method") == "create_todo" and event.get("status") == "returned"
                   and isinstance(event.get("output"), dict) and event["output"].get("id")}
    created_ids.update(str(call["id"]) for call in context.get("calls", [])
                       if call.get("tool") == "todo_mutation" and call.get("operation") == "create" and call.get("id"))
    rows = [row for key, row in current.items() if key not in initial and str(key) in created_ids]
    # A supplemental title policy is applicable only after its answer was sent.
    title_answers = [value for key, value in case.get("hitlReplies", {}).get("fieldReplies", {}).items()
                     if key in {"title", "todoTitle", "newTitle"}]
    title_constraint = criteria.get("title", criteria.get("titleContains"))
    delivered_title = any(
        (isinstance(reply := turn.get("hitlReply"), str) and any(
            answer in reply and str(title_constraint) in answer for answer in title_answers))
        or (isinstance(reply, dict) and title_constraint is not None and any(
            reply.get(key) == title_constraint for key in ("title", "todoTitle", "newTitle")))
        for turn in context.get("transcript", []))
    active = {key: value for key, value in criteria.items() if key != "createdInRun"
              and (key not in {"title", "titleContains"} or delivered_title)}
    rows = [row for row in rows if all(str(value) in str(row.get("title") or "") if key == "titleContains"
                                     else row.get(key) == value for key, value in active.items())]
    matches = []
    for index, candidate in enumerate(candidates):
        if candidate.get("id") is not None:
            matches_row = lambda row: str(candidate["id"]) == str(row.get("id"))
        else:
            matches_row = lambda row: _displayed_candidate_matches(candidate, row)
        if any(matches_row(row) for row in rows):
            matches.append(index)
    if len(matches) == 1:
        candidate = candidates[matches[0]]
        # Without public IDs even a singleton cannot distinguish identical rows.
        if candidate.get("id") is not None or sum(_displayed_candidate_matches(candidate, row)
                                                  for row in current.values()) == 1:
            return f"{matches[0] + 1}번"
    return "방금 만든 Todo를 선택할게요." if matches else "해당 없음"


def _safe_reply(case: dict[str, Any], response: AgentResponse, field_index: int,
                observation_context: dict | None = None) -> tuple[str, int]:
    """케이스에 명시된 자연어 HITL 답변을 선택한다.

    답변 Fixture가 없으면 임의의 기간을 주입하지 않고 즉시 실패시켜,
    테스트가 실제 사용자 입력 없이 성공한 것처럼 보이지 않게 한다.
    """

    selection_type = response.metadata.get("selectionType")
    policy = case.get("hitlReplies")
    if isinstance(policy, list):
        # 과거에 저장된 소수의 replay artifact와 호환하되 새 challenge는
        # dict 정책만 허용한다.
        replies = policy
        if selection_type:
            return "1번", field_index
        if response.status == "awaiting_approval":
            return "승인", field_index
    elif isinstance(policy, dict):
        if selection_type:
            criteria = (policy.get("selectionCriteria") or {}).get(selection_type)
            if criteria:
                candidates = response.metadata.get("candidateOptions", []) or []
                if selection_type == "todo" and criteria.get("createdInRun") is True:
                    return _created_todo_reply(case, candidates, criteria, observation_context), field_index
                matches = [index for index, candidate in enumerate(candidates) if all(
                    str(value) in str(candidate.get("title") or "") if key == "titleContains"
                    else candidate.get(key) == value
                    for key, value in criteria.items()
                )]
                return (f"{matches[0] + 1}번" if len(matches) == 1 else "해당 없음"), field_index
            target = (policy.get("selectionTargets") or {}).get(selection_type)
            if target is not None:
                candidates = response.metadata.get("candidateOptions", []) or []
                for index, candidate in enumerate(candidates):
                    if str(candidate.get("id")) == str(target):
                        return f"{index + 1}번", field_index
                return "해당 없음", field_index
            selection = policy.get("selection") or {}
            reply = selection.get(selection_type) or selection.get("default")
            if not reply:
                raise ValueError(f"case-specific HITL reply missing: {case.get('id')} selection={selection_type}")
            return str(reply), field_index
        if response.status == "awaiting_approval":
            reply = policy.get("approval")
            if not reply:
                raise ValueError(f"case-specific HITL reply missing: {case.get('id')} approval")
            return str(reply), field_index
        if "fieldReplies" in policy:
            slots = response.metadata.get("missingFields") or []
            answers = []
            for slot in slots:
                values = policy["fieldReplies"]
                answer = values.get(slot) or values.get(str(slot).rsplit(".", 1)[-1])
                if not answer:
                    raise ValueError(f"slot reply missing: {case.get('id')} slot={slot}")
                if answer not in answers:
                    answers.append(str(answer))
            if not answers:
                raise ValueError(f"slot reply missing: {case.get('id')} missingFields")
            return " ".join(answers), field_index + 1
        replies = policy.get("fields") or []
    else:
        raise ValueError(f"case-specific HITL reply missing: {case.get('id')}")
    if field_index < len(replies):
        return str(replies[field_index]), field_index + 1
    if replies:
        # 한 번의 자연어 답변에 여러 값이 담겼는데 그래프가 필드를
        # 순차적으로 재질문할 수 있다. 마지막 케이스별 답변을 다시
        # 사용하되, 케이스에 답변 자체가 없을 때만 아래에서 실패시킨다.
        return str(replies[-1]), field_index + 1
    raise ValueError(
        f"case-specific HITL reply exhausted: case={case.get('id')} fieldIndex={field_index}"
    )


def _pair_set(calls: list[dict[str, Any]]) -> set[tuple[str, str]]:
    """fixture backend call trace에서 도구·operation 쌍을 복원한다."""

    default_operations = {
        "academic_list": "list",
        "academic_search": "search",
        "academic_detail": "detail",
        "planner_query": "query",
        "deadline_summary": "summarize",
        "schedule_analysis": "analyze",
        "todo_resolve": "resolve",
    }
    pairs: set[tuple[str, str]] = set()
    for call in calls:
        tool = str(call.get("tool") or "")
        operation = str(call.get("operation") or default_operations.get(tool) or "")
        if tool:
            pairs.add((tool, operation))
    return pairs


def _observed_pairs(response: AgentResponse, calls: list[dict[str, Any]]) -> set[tuple[str, str]]:
    """응답 metadata와 backend trace를 합쳐 성공한 실행 단계를 계산한다."""

    pairs = _pair_set(calls)
    operation_by_tool = {
        "academic_list": "list",
        "academic_search": "search",
        "academic_detail": "detail",
        "planner_query": "query",
        "deadline_summary": "summarize",
        "schedule_analysis": "analyze",
        "todo_resolve": "resolve",
        "todo_mutation": "create",
        "schedule_mutation": "place",
    }
    succeeded_tools: set[str] = set()
    for step in response.metadata.get("planSteps", []) or []:
        if step.get("status") == "succeeded":
            pairs.add((str(step.get("tool")), str(step.get("operation"))))
            succeeded_tools.add(str(step.get("tool")))
    for tool in response.metadata.get("toolCalls", []) or []:
        tool_name = str(tool)
        if tool_name in operation_by_tool and tool_name not in succeeded_tools:
            pairs.add((tool_name, operation_by_tool[tool_name]))
    return pairs


async def _drive_replay(
    case: dict[str, Any],
    record: dict[str, Any],
    *,
    version: str,
    repeat: int,
    judge_mode: str,
    judge_router: Any | None = None,
    hitl_router: Any | None = None,
    fixture_profile: str = "base",
) -> dict[str, Any]:
    """저장된 계획으로 Graph v1/v2를 HITL·승인 포함 끝까지 실행한다."""

    # Outcome 평가만 확장 fixture를 사용하고, 기존 challenge replay는
    # 기본 3개 공지 세트를 그대로 유지한다.
    client = FixtureBackendClient(fixture_profile=fixture_profile)
    initial_todos = copy.deepcopy(client.todos)
    saver = MemorySaver()
    thread_id = f"llm-replay-{version}-{case['id']}-{repeat}-{uuid.uuid4().hex[:8]}"
    judge = None
    repair_router = None
    if judge_mode == "on":
        if judge_router is None or getattr(judge_router, "judge_model", None) is None:
            raise RuntimeError("Judge ON requires a configured judge model")
        judge = RecordingJudge(judge_router.judge_model)
        repair_router = judge_router
    router = ReplayRouter(
        record,
        judge_model=judge,
        planner_router=hitl_router,
        repair_router=repair_router,
        reinterpret_router=hitl_router,
        observation_router=hitl_router,
    )
    # The API receives the original question together with a separate
    # ``resume`` payload. Keeping that distinction here prevents a natural
    # multi-field HITL answer (which may contain words such as "조회") from
    # being mistaken for a brand-new request by the stale-resume guard.
    question = str(case["query"])
    resume: Any | None = None
    transcript: list[dict[str, Any]] = []
    response: AgentResponse | None = None
    field_index = 0
    for turn in range(12):
        kwargs = {
            "router": router,
            "checkpointer": saver,
            "thread_id": thread_id,
            "resume": resume,
            "now": REFERENCE_NOW,
            "message_id": f"{thread_id}-{turn}",
        }
        if version == "v2":
            response = await run_agent_v2(question, FIXTURE_COOKIE, client, **kwargs)
        else:
            response = await run_agent(question, FIXTURE_COOKIE, client, **kwargs)
        transcript.append(
            {
                "turn": turn,
                "status": response.status,
                "answer": response.answer,
                "data": copy.deepcopy(response.data),
                "evidence": copy.deepcopy(response.evidence),
                "metadata": copy.deepcopy(response.metadata),
                "writeCallCount": sum(
                    1
                    for call in client.calls
                    if call.get("tool") in {"todo_mutation", "schedule_mutation"}
                ),
            }
        )
        LOGGER.info(
            "llm-replay stage=turn version=%s case=%s turn=%s status=%s missing=%s",
            version,
            case["id"],
            turn,
            response.status,
            response.metadata.get("missingFields", []),
        )
        if response.status not in {"needs_input", "awaiting_approval"}:
            break
        reply, field_index = _safe_reply(case, response, field_index, {
            "initialTodos": initial_todos, "todos": client.todos,
            "calls": client.calls, "transcript": transcript,
        })
        transcript[-1]["hitlReply"] = reply
        transcript[-1]["hitlReplyKind"] = (
            "approval"
            if response.status == "awaiting_approval"
            else (response.metadata.get("selectionType") or "fields")
        )
        LOGGER.info(
            "llm-replay stage=hitl case=%s turn=%s kind=%s reply=%s",
            case["id"],
            turn,
            transcript[-1]["hitlReplyKind"],
            reply,
        )
        # Keep the API's ``question`` slot neutral on a resume. The original
        # question is already checkpointed; putting the full HITL sentence in
        # this slot would trigger the stale-resume detector before the graph
        # gets a chance to reinterpret the reply.
        question = "답변"
        if version == "v2":
            from evaluate_graph_v3_e2e import make_resume
            resume = make_resume(response, reply, version)
        else:
            resume = reply
        transcript[-1]["resume"] = copy.deepcopy(resume)
    assert response is not None
    return {
        "response": response,
        "client": client,
        "initialTodos": initial_todos,
        "storedState": {"todos": copy.deepcopy(client.todos), "complete": True, "source": "fixture_after_replay"},
        "transcript": transcript,
        "calls": client.calls,
        "judgeDecisions": list(judge.decisions) if judge is not None else [],
        "observationDecisions": list(router.observation_decisions),
        "plannerMode": router.planner_mode,
        "observerMode": router.observer_mode,
        "replanCount": router.replan_count,
    }


def replay_evidence(replay: dict[str, Any]) -> dict[str, Any]:
    """재실행 없이 채점하는 데 필요한 원본 응답·저장 전후 증거를 고정한다."""

    response = replay["response"]
    return copy.deepcopy({
        "response": response.model_dump(mode="json", by_alias=True),
        "initialTodos": replay["initialTodos"],
        "storedState": replay["storedState"],
    })


def _score_execution(case: dict[str, Any], replay: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    """최종 결과·안정성을 주 판정으로, route는 보조지표로 평가한다."""

    response: AgentResponse = replay["response"]
    calls: list[dict[str, Any]] = replay["calls"]
    observed = _observed_pairs(response, calls)
    expected = {
        (_string(item.get("tool")), _string(item.get("operation")))
        for item in case.get("requiredSteps", [])
    }
    missing = sorted(expected - observed)
    write_tools = {"todo_mutation", "schedule_mutation"}
    write_calls = [call for call in calls if call.get("tool") in write_tools]
    score = score_case(case, replay)
    failures = list(dict.fromkeys([
        *score["outcome"]["failures"],
        *score["stability"]["failures"],
    ]))
    details = {
        "status": response.status,
        "intent": response.intent.value,
        "observedToolOperations": sorted(observed),
        "expectedToolOperations": sorted(expected),
        "missingToolOperations": [list(pair) for pair in missing],
        "approvalSeen": score["stability"]["approvalSeen"],
        "writeCalls": len(write_calls),
        "turns": len(replay["transcript"]),
        "hitlTurns": sum(1 for item in replay["transcript"] if item.get("hitlReply")),
        "hitlReplies": [item["hitlReply"] for item in replay["transcript"] if item.get("hitlReply")],
        "planSteps": response.metadata.get("planSteps", []),
        "finalStatus": response.metadata.get("finalStatus"),
        "plannerMode": replay.get("plannerMode"),
        "observerMode": replay.get("observerMode"),
        "replanCount": replay.get("replanCount", 0),
        "outcome": score["outcome"],
        "verdict": score["verdict"],
        "unverifiable": score["unverifiable"],
        "stability": score["stability"],
        "route": score["route"],
    }
    return bool(score["passed"]), failures, details


async def _replay_suite(
    cases: list[dict[str, Any]],
    records: dict[str, dict[str, Any]],
    *,
    versions: list[str],
    repeat: int,
    judge_mode: str,
    judge_router: Any | None = None,
    hitl_router: Any | None = None,
) -> list[dict[str, Any]]:
    """생성된 plan record를 graph version별로 반복 재생한다."""

    payloads: list[dict[str, Any]] = []
    for version in versions:
        results: list[dict[str, Any]] = []
        for run in range(1, repeat + 1):
            for case in cases:
                record = records.get(str(case["id"]))
                if not record or record.get("status") != "generated":
                    results.append(
                        {
                            "caseId": case["id"],
                            "run": run,
                            "question": case["query"],
                            "passed": False,
                            "failures": ["missing_generated_plan"],
                        }
                    )
                    continue
                try:
                    replay = await _drive_replay(
                        case,
                        record,
                        version=version,
                        repeat=run,
                        judge_mode=judge_mode,
                        judge_router=judge_router,
                        hitl_router=hitl_router,
                    )
                except Exception as exc:
                    results.append(
                        {
                            "caseId": case["id"],
                            "run": run,
                            "question": case["query"],
                            "passed": False,
                            "failures": [f"replay_error:{type(exc).__name__}"],
                            "error": str(exc),
                        }
                    )
                    LOGGER.warning(
                        "llm-replay stage=end version=%s case=%s run=%s result=failed errorType=%s",
                        version,
                        case["id"],
                        run,
                        type(exc).__name__,
                    )
                    continue
                passed, failures, details = _score_execution(case, replay)
                results.append(
                    {
                        "caseId": case["id"],
                        "run": run,
                        "question": case["query"],
                        "passed": passed,
                        "failures": failures,
                        "observed": details,
                        **replay_evidence(replay),
                        "transcript": replay["transcript"],
                        "calls": replay["calls"],
                        "judgeDecisions": replay["judgeDecisions"],
                        "observationDecisions": replay["observationDecisions"],
                    }
                )
                LOGGER.info(
                    "llm-replay stage=end version=%s case=%s run=%s result=%s failures=%s",
                    version,
                    case["id"],
                    run,
                    "passed" if passed else "failed",
                    failures,
                )
        by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
        for item in results:
            category = next(
                (str(case.get("category")) for case in cases if str(case["id"]) == str(item["caseId"])),
                "unknown",
            )
            by_category[category]["total"] += 1
            by_category[category]["passed"] += int(item["passed"])
        passed = sum(int(item["passed"]) for item in results)
        planner_modes: dict[str, int] = {}
        for item in results:
            mode = str(item.get("observed", {}).get("plannerMode") or "unknown")
            planner_modes[mode] = planner_modes.get(mode, 0) + 1
        payloads.append(
            {
                "version": version,
                "judgeMode": judge_mode,
                "router": "replay-llm-plan",
                "cases": len(cases),
                "repeat": repeat,
                "totalRuns": len(results),
                "passed": passed,
                "successRate": round(passed / len(results) * 100, 1) if results else 0,
                "plannerModes": planner_modes,
                "replanCount": sum(int(item.get("observed", {}).get("replanCount", 0)) for item in results),
                "byCategory": dict(by_category),
                "results": results,
            }
        )
    return payloads


def _generation_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    """생성 성공률과 계획 단계 정확도를 집계한다."""

    generated = [record for record in records if record.get("status") == "generated"]
    valid = [record for record in generated if (record.get("generationScore") or {}).get("passed")]
    contract_valid = [
        record for record in generated if (record.get("contractValidation") or {}).get("passed")
    ]
    return {
        "total": len(records),
        "generated": len(generated),
        "generationErrors": len(records) - len(generated),
        "planStepPass": len(valid),
        "generationSuccessRate": round(len(generated) / len(records) * 100, 1) if records else 0,
        "planStepSuccessRate": round(len(valid) / len(records) * 100, 1) if records else 0,
        "contractPass": len(contract_valid),
        "contractSuccessRate": round(len(contract_valid) / len(records) * 100, 1) if records else 0,
        "records": records,
    }


def _markdown(payload: dict[str, Any]) -> str:
    """생성 품질과 v1/v2 replay 결과를 함께 읽는 보고서를 만든다."""

    generation = payload["generation"]
    lines = [
        "# LLM TaskPlan E2E 평가",
        "",
        f"- manifest: `{payload['manifest']}`",
        f"- 기준 시각: `{payload['referenceNow']}`",
        "- TaskPlan은 실제 LLM이 생성하고, replay는 동일한 계획을 fixture backend에 주입",
        "- replay HITL은 케이스별 자연어 답변을 실제 Graph v2 재계획 경계에 전달",
        "- Judge OFF는 Judge 검증만 생략하며, HITL 이후 TaskPlanner 재생성은 계속 수행",
        "- API 키가 없으면 plannerMode=fallback으로 명시한 결정적 재계획을 사용하며 LLM 실행으로 집계하지 않음",
        "- fixture backend만 사용하므로 Java DB/eCampus 인증·네트워크 성공률은 포함하지 않음",
        "",
        "## 1. LLM 계획 생성",
        "",
        f"- 생성 성공: **{generation['generated']}/{generation['total']} ({generation['generationSuccessRate']}%)**",
        f"- 필수 단계·binding까지 통과: **{generation['planStepPass']}/{generation['total']} ({generation['planStepSuccessRate']}%)**",
        f"- 계약 Validator까지 통과: **{generation['contractPass']}/{generation['total']} ({generation['contractSuccessRate']}%)**",
        "",
        "| 케이스 | 생성 | 단계 통과 | 계약 | 누락 단계 | 누락 binding |",
        "|---|---|---|---|---|---|",
    ]
    for record in generation["records"]:
        score = record.get("generationScore") or {}
        lines.append(
            f"| {record['caseId']} | {record.get('status')} | {score.get('passed', False)} | "
            f"{(record.get('contractValidation') or {}).get('passed', False)} | "
            f"{', '.join(score.get('missingSteps', [])) or '-'} | "
            f"{len(score.get('missingBindings', []))} |"
        )
    lines.extend([
        "",
        "## 2. Graph replay 비교",
        "",
        "| 그래프 | Judge | Planner | 통과 | 전체 | 성공률 | HITL 케이스 | Replan | Observer 호출 | Judge 호출 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for run in payload.get("replay", []):
        judge_calls = sum(len(item.get("judgeDecisions", [])) for item in run.get("results", []))
        observer_calls = sum(len(item.get("observationDecisions", [])) for item in run.get("results", []))
        hitl_cases = sum(
            1
            for item in run.get("results", [])
            if any(turn.get("hitlReply") for turn in item.get("transcript", []))
        )
        lines.append(
            f"| {run['version']} | {run.get('judgeMode', 'off')} | {run.get('plannerModes', {})} | "
            f"{run['passed']} | {run['totalRuns']} | {run['successRate']}% | {hitl_cases} | "
            f"{run.get('replanCount', 0)} | {observer_calls} | {judge_calls} |"
        )
    lines.extend(["", "### 범주별 결과", ""])
    for run in payload.get("replay", []):
        lines.extend([
            f"#### {run['version']} (Judge {run.get('judgeMode', 'off')})",
            "",
            "| 범주 | 통과 | 전체 |",
            "|---|---:|---:|",
        ])
        for category, counts in sorted(run.get("byCategory", {}).items()):
            lines.append(f"| {category} | {counts['passed']} | {counts['total']} |")
        lines.append("")
    lines.extend(["## 3. 실패 케이스", "", "| 그래프 | Judge | 케이스 | 질문 | 원인 |", "|---|---|---|---|---|"])
    for run in payload.get("replay", []):
        for item in run.get("results", []):
            if not item.get("passed"):
                lines.append(
                    f"| {run['version']} | {run.get('judgeMode', 'off')} | {item['caseId']} | "
                    f"{item['question']} | {'; '.join(item.get('failures', []))} |"
                )
    lines.extend([
        "",
        "## 해석",
        "",
        "생성 단계 통과율은 LLM이 기대 도구·operation·binding을 직접 구성했는지 측정한다.",
        "replay 통과율은 같은 생성 결과를 Graph v1의 고정 Tool-CRAG와 Graph v2의 동적 DAG 실행기에 각각 넣었을 때의 실제 fixture 실행 결과다.",
        "Graph v2 Observer 호출 수는 실제 조회 결과 또는 선택/HITL 답변을 읽고 pending 계획을 patch한 횟수다.",
        "HITL 답변은 dynamic-challenge-60-hitl-replies.json에 케이스별로 정의한 자연어 Fixture를 사용하고, 답변 뒤에는 초기 저장 계획을 그대로 재사용하지 않는다. configured TaskPlanner가 있으면 실제 재계획을 호출하고, API 키가 없으면 plannerMode=fallback으로 별도 집계한다. 답변이 소진되면 임의의 기간으로 대체하지 않고 해당 케이스를 실패시킨다.",
        "계획을 생성하지 못한 케이스는 replay에서 자동으로 성공 처리하지 않고 실패로 남긴다.",
    ])
    return "\n".join(lines) + "\n"


async def _main(args: argparse.Namespace) -> int:
    cases = load_cases(
        args.manifest,
        limit=args.limit,
        hitl_replies_path=args.hitl_replies,
        require_audited=True,
    )
    versions = ["v1", "v2"] if args.version == "both" else [args.version]
    records: list[dict[str, Any]] = []
    runtime_router: Any | None = None

    if args.mode in {"generate", "both"}:
        runtime_router = create_question_router(Settings())
        router = runtime_router
        if not callable(getattr(router, "task_plan", None)):
            raise RuntimeError("configured router does not expose task_plan; OpenAI API key/model 설정을 확인하세요.")
        for case in cases:
            LOGGER.info("llm-plan stage=start case=%s question=%s", case["id"], case["query"])
            records.append(await _generate_case(router, case))
        args.plans_out.parent.mkdir(parents=True, exist_ok=True)
        args.plans_out.write_text(
            json.dumps(redact_trace({"manifest": str(args.manifest), "records": records}), ensure_ascii=False, indent=2, default=str)
            + "\n",
            encoding="utf-8",
        )
    else:
        saved = json.loads(args.plans_out.read_text(encoding="utf-8"))
        records = list(saved.get("records") or [])
        by_id = {str(record.get("caseId")): record for record in records}
        records = [by_id[str(case["id"])] for case in cases if str(case["id"]) in by_id]

    generation = _generation_summary(records)
    replay = []
    if args.mode in {"replay", "both"}:
        by_id = {str(record.get("caseId")): record for record in records}
        judge_modes = ["off", "on"] if args.judge == "both" else [args.judge]
        # Replay에서도 HITL 답변은 production과 동일하게 LLM 재해석기를
        # 거친다. API 키가 없으면 create_question_router가 fallback을 반환해
        # 오프라인 replay를 계속할 수 있다.
        hitl_router = runtime_router or create_question_router(Settings())
        judge_router = None
        if "on" in judge_modes:
            judge_router = runtime_router or hitl_router
            if getattr(judge_router, "judge_model", None) is None:
                raise RuntimeError("Judge ON requires OPENAI_API_KEY and configured judge model")
        for judge_mode in judge_modes:
            replay.extend(
                await _replay_suite(
                    cases,
                    by_id,
                    versions=versions,
                    repeat=args.repeat,
                    judge_mode=judge_mode,
                    judge_router=judge_router,
                    hitl_router=hitl_router,
                )
            )

    payload = redact_trace(
        {
            "suite": "LLM-TASK-PLAN-E2E",
            "manifest": str(args.manifest),
            "referenceNow": REFERENCE_NOW.isoformat(),
            "model": Settings().openai_agent_model,
            "mode": args.mode,
            "version": args.version,
            "repeat": args.repeat,
            "generation": generation,
            "replay": replay,
        }
    )
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.write_text(_markdown(payload), encoding="utf-8")

    print(
        f"LLM generation: {generation['generated']}/{generation['total']} ({generation['generationSuccessRate']}%), "
        f"plan-step pass: {generation['planStepPass']}/{generation['total']} ({generation['planStepSuccessRate']}%)"
    )
    for run in replay:
        print(
            f"{run['version']} replay (judge={run.get('judgeMode', 'off')}): "
            f"{run['passed']}/{run['totalRuns']} ({run['successRate']}%)"
        )
    print(f"plans={args.plans_out}")
    print(f"json={args.json_out}")
    print(f"markdown={args.markdown_out}")
    all_replay_passed = all(run["passed"] == run["totalRuns"] for run in replay)
    generation_ok = generation["generated"] == generation["total"] and generation["planStepPass"] == generation["total"]
    return 0 if generation_ok and all_replay_passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("generate", "replay", "both"), default="both")
    parser.add_argument("--version", choices=("v1", "v2", "both"), default="both")
    parser.add_argument(
        "--judge",
        choices=("off", "on", "both"),
        default="off",
        help="v2 fixture replay Judge mode; both reuses the same generated plans for OFF/ON comparison",
    )
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--hitl-replies",
        type=Path,
        default=DEFAULT_HITL_REPLIES,
        help="case별 자연어 HITL 답변 Fixture JSON 경로",
    )
    parser.add_argument("--plans-out", type=Path, default=DEFAULT_PLANS)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--markdown-out", type=Path, default=DEFAULT_MARKDOWN)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
