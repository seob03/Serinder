"""외부 호출자가 사용하는 공개 라우터 facade.

구현은 ``router_impl.py``에 두고, 이 모듈은 import 호환성과 단독 마감·충돌
질문에 대한 보수적인 fallback 보완만 담당한다. 실제 LLM 사용 여부는 Settings의
API 키와 모델 설정으로 결정된다.
"""

import re

from . import router_impl as _impl
from .router_impl import *  # noqa: F401,F403 - preserve the existing public router surface

from .config import Settings
from .date_range import resolve_planner_range
from .models import AgentIntent, HITLReinterpretation, IntentPlan, LLMRouteDecision, ToolName
from .plan_judge import PlanJudgeDecision
from .plan_observer import PlanObservationDecision
from .task_plan import LLMTaskPlanDecision


# Keep the implementation function before patching the compatibility module.
_base_fallback_intent_plan = _impl.fallback_intent_plan


def fallback_intent_plan(question: str) -> IntentPlan:
    """마감·충돌만 묻는 질문도 planner 조회 계획으로 보완한다."""

    plan = _base_fallback_intent_plan(question)
    if plan.intent is not AgentIntent.UNSUPPORTED:
        return plan
    text = question.strip().lower()
    wants_deadline = any(word in text for word in ("마감", "기한", "d-day", "디데이"))
    wants_analysis = any(word in text for word in ("빈 시간", "남는 시간", "충돌", "겹치", "시간표")) or bool(
        re.search(r"(?<!미)배치", text)
    )
    if not (wants_deadline or wants_analysis):
        return plan
    planner_range = resolve_planner_range(question)
    slots = {"from": planner_range.start.isoformat(), "to": planner_range.end.isoformat()}
    tool_candidates = [ToolName.PLANNER_QUERY.value]
    intent = AgentIntent.PLANNER_LIST
    if wants_deadline:
        tool_candidates.append(ToolName.DEADLINE_SUMMARY.value)
        intent = AgentIntent.DEADLINE_SUMMARY
    if wants_analysis:
        tool_candidates.append(ToolName.SCHEDULE_ANALYSIS.value)
        intent = AgentIntent.SCHEDULE_ANALYSIS if not wants_deadline else AgentIntent.COMPOSITE_READ
    return IntentPlan(intent=intent, tool_candidates=tool_candidates, slots=slots, source="fallback")


def create_question_router(settings: Settings):
    """Create an LLM router with function-calling structured output.

    Function calling is intentional here: ``slots`` is an open-ended field map,
    which cannot satisfy OpenAI's strict JSON-schema ``additionalProperties`` rule.
    """

    # 키가 없을 때는 네트워크를 시도하지 않고 deterministic router를 반환한다.
    if not settings.openai_api_key:
        return FallbackQuestionRouter()

    from langchain_openai import ChatOpenAI

    model_kwargs = _impl._agent_model_kwargs(settings)
    _impl.logger.info(
        "agent-model stage=configured model=%s routing=function_calling reasoningEffort=%s",
        settings.openai_agent_model,
        model_kwargs.get("reasoning_effort", "default"),
    )
    # route plan과 HITL 재해석은 서로 다른 schema이므로 runnable도 분리한다.
    model = ChatOpenAI(**model_kwargs).with_structured_output(
        LLMRouteDecision,
        method="function_calling",
    )
    reinterpret_model = ChatOpenAI(**model_kwargs).with_structured_output(
        HITLReinterpretation,
        method="function_calling",
    )
    judge_model = ChatOpenAI(**model_kwargs).with_structured_output(
        PlanJudgeDecision,
        method="function_calling",
    )
    observation_model = ChatOpenAI(**model_kwargs).with_structured_output(
        PlanObservationDecision,
        method="function_calling",
    )
    task_kwargs = dict(model_kwargs)
    if settings.openai_agent_model.lower().startswith("gpt-5.6"):
        task_kwargs["reasoning_effort"] = settings.openai_task_planner_reasoning_effort
        # GPT-5.6 rejects function tools with non-none reasoning on
        # Chat Completions; route the reasoning-enabled planner through
        # Responses API instead.
        if settings.openai_task_planner_reasoning_effort != "none":
            task_kwargs["use_responses_api"] = True
    _impl.logger.info("agent-model role=task_planner model=%s reasoningEffort=%s",
                      settings.openai_agent_model, task_kwargs.get("reasoning_effort", "default"))
    task_plan_model = ChatOpenAI(**task_kwargs).with_structured_output(
        LLMTaskPlanDecision,
        method="function_calling",
    )
    return LLMQuestionRouter(
        model,
        reinterpret_model=reinterpret_model,
        judge_model=judge_model,
        task_plan_model=task_plan_model,
        observation_model=observation_model,
    )


# 구현 모듈의 기존 함수가 이 facade의 보완 fallback을 바라보도록 연결한다.
_impl.fallback_intent_plan = fallback_intent_plan
fallback_route_question = _impl.fallback_route_question
route_question = _impl.route_question
FallbackQuestionRouter = _impl.FallbackQuestionRouter
LLMQuestionRouter = _impl.LLMQuestionRouter
