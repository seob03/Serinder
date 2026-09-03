import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import run_agent
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation


class Backend:
    def __init__(self):
        self.writes = []

    async def get_notice_list(self, cookie):
        return {"notices": [{"id": "notice-1", "title": "개강 안내"}]}

    async def create_todo(self, cookie, payload):
        self.writes.append(payload)
        return {"id": "todo-1", **payload}


class Router:
    async def plan(self, question):
        if "추가" in question:
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=["todo_mutation"],
                operation=ToolOperation.CREATE,
                slots={"title": "복습"},
            )
            return IntentPlan(intent=AgentIntent.NOTICE_LIST, tool_candidates=["academic_list"])


@pytest.mark.asyncio
async def test_new_question_on_same_thread_drops_previous_mutation_result():
    backend = Backend()
    checkpointer = MemorySaver()
    router = Router()

    pending = await run_agent(
        "복습 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id="reused-thread",
    )
    assert pending.status == "awaiting_approval"

    approved = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id="reused-thread",
        resume={"approved": True},
    )
    assert approved.status == "completed"

    notice = await run_agent(
        "공지 보여줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id="reused-thread",
    )

    assert notice.intent is AgentIntent.NOTICE_LIST
    assert notice.tool == "get_notice_list"
    assert notice.data["notices"]
    assert "mutations" not in notice.data
    assert notice.metadata["evidenceVerification"]["academic_list"]["status"] == "correct"
