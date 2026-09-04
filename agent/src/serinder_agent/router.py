"""Public router API with conservative planner-intent fallback completion."""

from . import router_impl as _impl
from .router_impl import *  # noqa: F401,F403 - preserve the existing public router surface

from .config import Settings
from .date_range import resolve_planner_range
from .models import AgentIntent, HITLReinterpretation, IntentPlan, LLMRouteDecision, ToolName


# Keep the implementation function before patching the compatibility module.
_base_fallback_intent_plan = _impl.fallback_intent_plan


def fallback_intent_plan(question: str) -> IntentPlan:
    """Also route standalone deadline/conflict questions to planner reads."""

    plan = _base_fallback_intent_plan(question)
    if plan.intent is not AgentIntent.UNSUPPORTED:
        return plan
    text = question.strip().lower()
    wants_deadline = any(word in text for word in ("마감", "기한", "d-day", "디데이"))
    wants_analysis = any(word in text for word in ("빈 시간", "남는 시간", "충돌", "겹치", "배치", "시간표"))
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

    if not settings.openai_api_key:
        return FallbackQuestionRouter()

    from langchain_openai import ChatOpenAI

    model_kwargs = _impl._agent_model_kwargs(settings)
    _impl.logger.info(
        "agent-model stage=configured model=%s routing=function_calling reasoningEffort=%s",
        settings.openai_agent_model,
        model_kwargs.get("reasoning_effort", "default"),
    )
    model = ChatOpenAI(**model_kwargs).with_structured_output(
        LLMRouteDecision,
        method="function_calling",
    )
    reinterpret_model = ChatOpenAI(**model_kwargs).with_structured_output(
        HITLReinterpretation,
        method="function_calling",
    )
    return LLMQuestionRouter(model, reinterpret_model=reinterpret_model)


# Existing router classes resolve this global on each call, so they gain the fix too.
_impl.fallback_intent_plan = fallback_intent_plan
fallback_route_question = _impl.fallback_route_question
route_question = _impl.route_question
FallbackQuestionRouter = _impl.FallbackQuestionRouter
LLMQuestionRouter = _impl.LLMQuestionRouter
