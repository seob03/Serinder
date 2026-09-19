import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph_v2 import run_agent_v2
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation


class Router:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation", "schedule_mutation"],
            operation=ToolOperation.CREATE,
            slots={"title": "회의", "date": "2026-09-09", "start": "10:00", "duration": 60},
            source="llm",
        )


class Backend:
    def __init__(self):
        self.calls = []

    async def create_todo(self, cookie, payload):
        self.calls.append("create")
        return {"id": "todo-1", "title": payload["title"]}

    async def mutate_schedule(self, cookie, todo_id, payload):
        self.calls.append("place")
        raise RuntimeError("fixture placement failure")


@pytest.mark.asyncio
async def test_graph_v2_waits_for_approval_and_reports_partial_failure() -> None:
    backend = Backend()
    saver = MemorySaver()

    pending = await run_agent_v2(
        "회의를 내일 오전 10시에 추가해줘",
        "cookie",
        backend,
        router=Router(),
        checkpointer=saver,
        thread_id="v2-write",
    )

    assert pending.status == "awaiting_approval"
    assert backend.calls == []

    final = await run_agent_v2(
        "승인",
        "cookie",
        backend,
        router=Router(),
        checkpointer=saver,
        thread_id="v2-write",
        resume="승인",
    )

    assert final.status == "completed"
    assert final.metadata["finalStatus"] == "partial"
    assert backend.calls == ["create", "place"]


@pytest.mark.asyncio
async def test_graph_v2_accepts_frontend_approval_payload_before_writing() -> None:
    backend = Backend()
    saver = MemorySaver()

    pending = await run_agent_v2(
        "회의를 내일 오전 10시에 추가해줘",
        "cookie",
        backend,
        router=Router(),
        checkpointer=saver,
        thread_id="v2-frontend-approval",
    )

    assert pending.status == "awaiting_approval"
    assert backend.calls == []

    final = await run_agent_v2(
        "승인",
        "cookie",
        backend,
        router=Router(),
        checkpointer=saver,
        thread_id="v2-frontend-approval",
        resume={"approved": True},
    )

    assert final.status == "completed"
    assert final.metadata["finalStatus"] == "partial"
    assert backend.calls == ["create", "place"]
