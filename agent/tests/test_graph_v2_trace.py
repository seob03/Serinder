import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph_v2 import run_agent_v2
from serinder_agent.models import AgentIntent, IntentPlan
from serinder_agent.task_plan import LLMTaskPlanDecision


class LLMRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_LIST,
            toolCandidates=["academic_list"],
            source="llm",
        )

    async def task_plan(self, request):
        return LLMTaskPlanDecision(
            goal="notice_list",
            summary="공지 목록 조회",
            confidence=0.9,
            steps=[
                {
                    "id": "list_notice",
                    "tool": "academic_list",
                    "operation": "list",
                    "outputKeys": ["notices"],
                }
            ],
        )


class Backend:
    async def get_notice_list(self, cookie):
        return {"notices": [{"id": "n1", "title": "공지"}]}


@pytest.mark.asyncio
async def test_graph_v2_response_contains_intent_and_task_plan_trace():
    response = await run_agent_v2(
        "공지 목록 보여줘",
        "cookie",
        Backend(),
        router=LLMRouter(),
        checkpointer=MemorySaver(),
        thread_id="trace-test",
    )

    assert response.status == "completed"
    assert response.metadata["intentPlan"]["intent"] == "notice_list"
    assert response.metadata["candidateValidation"]["allowedTools"] == ["academic_list"]
    assert response.metadata["taskPlan"]["steps"][0]["id"] == "list_notice"
