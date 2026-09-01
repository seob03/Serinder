"""LLM-first intent routing with a deliberately narrow fallback."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage

from .config import Settings
from .models import AgentIntent, LLMRouteDecision, RouteDecision


logger = logging.getLogger(__name__)

ROUTER_SYSTEM_PROMPT = """
너는 Serinder 학업 도우미의 질문 라우터다.
사용자 질문을 아래 세 intent 중 정확히 하나로 분류한다.

- notice_list: eCampus 공지, 공지사항, 새로 올라온 안내, 현재 공지 목록을 묻는 질문
- planner_list: 시간표, 수업 일정, Todo, 할 일, 캘린더에 등록된 일정을 묻는 질문
- unsupported: 위 두 범위에 속하지 않는 질문

공지 원문을 요약하거나 일정을 직접 답하지 말고 intent만 반환한다.
질문에 두 영역이 함께 언급되면 사용자가 실제로 조회하라고 요청한 대상을 우선한다.
확신할 수 없으면 unsupported를 선택한다.
""".strip()


class StructuredRouterModel(Protocol):
    async def ainvoke(self, messages: list[Any]) -> Any:
        """Return a structured ``intent`` object."""


def fallback_route_question(question: str) -> AgentIntent:
    """Conservative offline classifier used only when the LLM is unavailable."""

    text = question.strip().lower()
    planner_words = ("시간표", "일정", "todo", "할 일", "캘린더", "수업")
    notice_words = ("공지", "공지사항", "안내", "게시글", "새로 올라온")

    if any(word in text for word in planner_words):
        return AgentIntent.PLANNER_LIST
    if any(word in text for word in notice_words):
        return AgentIntent.NOTICE_LIST
    return AgentIntent.UNSUPPORTED


def route_question(question: str) -> AgentIntent:
    """Backward-compatible synchronous access to the offline fallback.

    Runtime graph execution uses :class:`LLMQuestionRouter`; this helper stays
    small and deterministic for unit tests and emergency/offline checks.
    """

    return fallback_route_question(question)


class FallbackQuestionRouter:
    source = "fallback"

    async def classify(self, question: str) -> RouteDecision:
        return RouteDecision(intent=fallback_route_question(question), source="fallback")


class LLMQuestionRouter:
    """Ask an LLM for a strict intent and fall back on provider failures."""

    source = "llm"

    def __init__(self, model: StructuredRouterModel, fallback: FallbackQuestionRouter | None = None):
        self._model = model
        self._fallback = fallback or FallbackQuestionRouter()

    async def classify(self, question: str) -> RouteDecision:
        try:
            raw = await self._model.ainvoke(
                [
                    SystemMessage(content=ROUTER_SYSTEM_PROMPT),
                    HumanMessage(content=question),
                ]
            )
            parsed = raw if isinstance(raw, LLMRouteDecision) else LLMRouteDecision.model_validate(raw)
            return RouteDecision(intent=parsed.intent, source="llm")
        except Exception as exc:  # provider/network/schema errors must not break the read-only flow
            logger.warning("LLM route failed; using fallback classifier: %s", type(exc).__name__)
            return await self._fallback.classify(question)


def create_question_router(settings: Settings):
    """Create an LLM router when configured, otherwise the offline router."""

    if not settings.openai_api_key:
        return FallbackQuestionRouter()

    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(
        api_key=settings.openai_api_key,
        model=settings.openai_chat_model,
        temperature=0,
    ).with_structured_output(LLMRouteDecision)
    return LLMQuestionRouter(model)
