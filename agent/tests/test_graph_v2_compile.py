from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph_v2 import build_graph_v2
from serinder_agent.models import AgentIntent, IntentPlan


class Router:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(intent=AgentIntent.NOTICE_LIST, tool_candidates=["academic_list"], source="llm")


class Backend:
    async def get_notice_list(self, cookie):
        return {"notices": []}


def test_graph_v2_contains_static_dynamic_execution_nodes() -> None:
    graph = build_graph_v2(Backend(), "cookie", router=Router(), checkpointer=MemorySaver())
    nodes = set(graph.get_graph().nodes)

    assert {
        "build_task_plan",
        "validate_task_plan",
        "judge_gate",
        "find_ready_steps",
        "execute_ready_steps",
        "draft_mutations",
        "apply_mutations",
        "verify_plan",
        "format_plan_result",
    } <= nodes
