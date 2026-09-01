"""LangGraph definition for the first two-tool read-only Agent."""

from __future__ import annotations

import logging
from typing import Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from .backend_client import BackendError
from .config import Settings
from .formatters import format_agent_response
from .models import AgentIntent, AgentQueryRequest, AgentResponse, RouteDecision
from .router import create_question_router
from .tools import AgentTools, create_agent_tools


logger = logging.getLogger(__name__)


class QuestionRouter(Protocol):
    async def classify(self, question: str) -> RouteDecision:
        """Classify the question into a supported intent."""


class AgentState(TypedDict, total=False):
    question: str
    intent: AgentIntent
    router_source: str
    tool: str | None
    data: Any
    error_code: str | None
    response: AgentResponse


def build_graph(client, cookie: str, router: QuestionRouter | None = None):
    """Compile the route -> tool -> format graph for one authenticated request."""

    active_router = router or create_question_router(Settings())
    active_tools: AgentTools = create_agent_tools(client, cookie)

    async def route_node(state: AgentState) -> dict[str, Any]:
        decision = await active_router.classify(state["question"])
        return {"intent": decision.intent, "router_source": decision.source}

    async def notice_node(state: AgentState) -> dict[str, Any]:
        try:
            data = await active_tools.get_notice_list.ainvoke({})
            return {"tool": "get_notice_list", "data": data}
        except BackendError as exc:
            return {"tool": "get_notice_list", "error_code": exc.code}
        except Exception as exc:
            logger.exception("notice tool failed: %s", type(exc).__name__)
            return {"tool": "get_notice_list", "error_code": "AGENT_TOOL_ERROR"}

    async def planner_node(state: AgentState) -> dict[str, Any]:
        try:
            data = await active_tools.get_planner_items.ainvoke({"question": state["question"]})
            return {"tool": "get_planner_items", "data": data}
        except BackendError as exc:
            return {"tool": "get_planner_items", "error_code": exc.code}
        except Exception as exc:
            logger.exception("planner tool failed: %s", type(exc).__name__)
            return {"tool": "get_planner_items", "error_code": "AGENT_TOOL_ERROR"}

    def route_after_classification(state: AgentState) -> str:
        return {
            AgentIntent.NOTICE_LIST: "get_notice_list",
            AgentIntent.PLANNER_LIST: "get_planner_items",
            AgentIntent.UNSUPPORTED: "format_result",
        }.get(state.get("intent", AgentIntent.UNSUPPORTED), "format_result")

    def format_node(state: AgentState) -> dict[str, Any]:
        response = format_agent_response(
            intent=state.get("intent", AgentIntent.UNSUPPORTED),
            tool=state.get("tool"),
            data=state.get("data"),
            router_source=state.get("router_source", "fallback"),
            error_code=state.get("error_code"),
        )
        return {"response": response}

    builder = StateGraph(AgentState)
    builder.add_node("route_question", route_node)
    builder.add_node("get_notice_list", notice_node)
    builder.add_node("get_planner_items", planner_node)
    builder.add_node("format_result", format_node)
    builder.add_edge(START, "route_question")
    builder.add_conditional_edges(
        "route_question",
        route_after_classification,
        {
            "get_notice_list": "get_notice_list",
            "get_planner_items": "get_planner_items",
            "format_result": "format_result",
        },
    )
    builder.add_edge("get_notice_list", "format_result")
    builder.add_edge("get_planner_items", "format_result")
    builder.add_edge("format_result", END)
    return builder.compile()


async def run_agent(
    question: str,
    cookie: str,
    client,
    router: QuestionRouter | None = None,
) -> AgentResponse:
    """Run one isolated graph execution and return its response envelope."""

    request = AgentQueryRequest(question=question)
    graph = build_graph(client, cookie, router=router)
    result = await graph.ainvoke({"question": request.question})
    return result["response"]
