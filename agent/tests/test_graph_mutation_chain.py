import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import run_agent
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation


class Backend:
    def __init__(self):
        self.calls = []

    async def create_todo(self, cookie, payload):
        self.calls.append(("create", payload))
        return {"id": "todo-created", **payload}

    async def mutate_schedule(self, cookie, todo_id, payload):
        self.calls.append(("schedule", todo_id, payload))
        return {"id": todo_id, **payload}


class Router:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation", "schedule_mutation"],
            operation=ToolOperation.CREATE,
            slots={
                "title": "복습",
                "date": "2026-09-08",
                "start": "2026-09-08T10:00:00+09:00",
                "duration": 60,
            },
        )


class MissingIdBackend(Backend):
    async def create_todo(self, cookie, payload):
        self.calls.append(("create", payload))
        return {"title": payload.get("title")}


@pytest.mark.asyncio
async def test_create_then_schedule_uses_generated_todo_id_after_one_approval():
    backend = Backend()
    checkpointer = MemorySaver()

    pending = await run_agent(
        "복습을 화요일 오전 10시에 일정으로 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=Router(),
        checkpointer=checkpointer,
        thread_id="mutation-chain",
    )
    assert pending.status == "awaiting_approval"
    assert backend.calls == []
    assert pending.tool_plan is not None
    assert pending.tool_plan.calls[1].operation.value == "place"
    assert pending.tool_plan.calls[1].args["operation"] == "place"

    completed = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=Router(),
        checkpointer=checkpointer,
        thread_id="mutation-chain",
        resume={"approved": True},
    )

    assert completed.status == "completed"
    assert [call[0] for call in backend.calls] == ["create", "schedule"]
    assert backend.calls[1][1] == "todo-created"


@pytest.mark.asyncio
async def test_schedule_is_skipped_when_create_response_has_no_todo_id():
    backend = MissingIdBackend()
    checkpointer = MemorySaver()

    pending = await run_agent(
        "복습을 화요일 오전 10시에 일정으로 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=Router(),
        checkpointer=checkpointer,
        thread_id="mutation-chain-missing-id",
    )
    assert pending.status == "awaiting_approval"

    completed = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=Router(),
        checkpointer=checkpointer,
        thread_id="mutation-chain-missing-id",
        resume={"approved": True},
    )

    assert completed.status == "error"
    assert [call[0] for call in backend.calls] == ["create"]
    assert "DEPENDENCY_FAILED" in completed.metadata["mutationErrors"]
