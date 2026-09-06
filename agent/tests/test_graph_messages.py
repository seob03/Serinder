import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import build_graph
from serinder_agent.router import FallbackQuestionRouter


class Backend:
    async def get_planner_items(self, cookie, planner_range, include_completed=True, **kwargs):
        return {
            "scheduled": [],
            "library": [],
            "from": planner_range.start.isoformat(),
            "to": planner_range.end.isoformat(),
        }


@pytest.mark.asyncio
async def test_graph_messages_include_human_tool_and_ai_messages():
    graph = build_graph(
        Backend(),
        "JSESSIONID=abc",
        router=FallbackQuestionRouter(),
        checkpointer=MemorySaver(),
    )

    result = await graph.ainvoke(
        {
            "question": "이번 주 시간표 보여줘",
            "messages": [HumanMessage(content="이번 주 시간표 보여줘")],
        },
        config={"configurable": {"thread_id": "message-test"}},
    )

    messages = result["messages"]
    assert any(isinstance(message, HumanMessage) for message in messages)
    assert any(isinstance(message, ToolMessage) for message in messages)
    assert any(isinstance(message, AIMessage) for message in messages)
