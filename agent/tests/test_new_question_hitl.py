import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import run_agent
from serinder_agent.models import AgentIntent, IntentPlan


class Backend:
    async def get_notice_list(self, cookie):
        return {"notices": [{"id": "notice-1", "title": "개강 안내"}], "lastSyncedAt": None}


class Router:
    async def plan(self, question):
        if "공지" in question:
            return IntentPlan(
                intent=AgentIntent.NOTICE_LIST,
                tool_candidates=["academic_list"],
                source="llm",
            )
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation"],
            source="llm",
            # title is intentionally absent so the first request suspends.
        )


@pytest.mark.asyncio
async def test_new_question_restarts_instead_of_resuming_stale_hitl():
    checkpointer = MemorySaver()
    thread_id = "new-question-while-hitl"

    pending = await run_agent(
        "Todo 추가해줘",
        "JSESSIONID=abc",
        Backend(),
        router=Router(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )
    assert pending.status == "needs_input"

    # The client may still send a stale resume payload while the user has
    # already typed a different question. That question must start afresh.
    notice = await run_agent(
        "공지 보여줘",
        "JSESSIONID=abc",
        Backend(),
        router=Router(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"title": "회의"},
    )

    assert notice.status == "completed"
    assert notice.intent is AgentIntent.NOTICE_LIST
    assert notice.data["notices"][0]["title"] == "개강 안내"
