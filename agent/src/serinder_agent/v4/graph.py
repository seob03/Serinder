"""v4 graph의 읽기 전용 첫 vertical slice."""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from .models import Request
from .presenter import PublicResponse, present
from .workflows import GatherOutcome, RunTrace, WorkflowContext, gather


class GraphV4State(TypedDict, total=False):
    owner: str
    thread_id: str
    request: Request
    context: WorkflowContext
    outcome: GatherOutcome
    response: PublicResponse
    trace: RunTrace


def build_graph_v4(
    client: Any,
    *,
    composer: Any | None = None,
    analyzer: Any | None = None,
    checkpointer: Any | None = None,
    state_store: Any | None = None,
):
    """고정 workflow 읽기를 model helper 없이 실행하는 compiled graph를 만든다.

    composer/analyzer는 이후 graph 확장용 의존성이다. 단순 조회 경로에는 node
    자체를 연결하지 않아 실수로 호출될 수 없다.
    """

    del composer, analyzer

    async def gather_context(state: GraphV4State) -> dict[str, Any]:
        outcome = await gather(state["request"], state["context"], client)
        context = state["context"]
        if outcome.read_result is not None:
            context = context.model_copy(update={
                "read_results": [*context.read_results, outcome.read_result],
            })
        return {"context": context, "outcome": outcome, "trace": outcome.trace}

    def present_result(state: GraphV4State) -> dict[str, PublicResponse]:
        response = present(state["outcome"])
        if state_store is not None and state.get("owner") and state.get("thread_id"):
            state_store.save(state["owner"], state["thread_id"], {
                "request": state["request"],
                "context": state["context"],
                "outcome": state["outcome"],
                "trace": state["trace"],
                "response": response,
            })
        return {"response": response}

    builder = StateGraph(GraphV4State)
    builder.add_node("gather_context", gather_context)
    builder.add_node("present_result", present_result)
    builder.add_edge(START, "gather_context")
    builder.add_edge("gather_context", "present_result")
    builder.add_edge("present_result", END)
    return builder.compile(checkpointer=checkpointer)


__all__ = ["GraphV4State", "build_graph_v4"]
