import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import build_graph, run_agent
from serinder_agent.formatters import format_state_response
from serinder_agent.models import AgentIntent, IntentPlan, RouteDecision, ToolOperation


class CompositeBackend:
    def __init__(self):
        self.calls = []
        self.write_calls = []

    async def get_notice_list(self, cookie):
        self.calls.append("academic_list")
        return {
            "notices": [{"id": "notice-1", "title": "개강 안내", "body": "내용"}],
            "lastSyncedAt": None,
        }

    async def search_notices(self, cookie, query, **kwargs):
        self.calls.append("academic_search")
        return {"notices": [{"id": "notice-1", "title": "개강 안내", "body": "내용"}], "query": query}

    async def get_notice_detail(self, cookie, notice_id):
        self.calls.append("academic_detail")
        return {"id": notice_id, "title": "개강 안내", "body": "내용"}

    async def get_planner_items(self, cookie, planner_range, include_completed=True, **kwargs):
        self.calls.append("planner_query")
        return {"scheduled": [{"id": "event-1", "title": "수업"}], "library": [], "from": "2026-09-07", "to": "2026-09-13"}

    async def get_todo_candidates(self, cookie):
        self.calls.append("todo_resolve")
        return {
            "items": [
                {
                    "id": "todo-1",
                    "title": "복습",
                    "courseName": "운영체제",
                    "scheduledDate": "2026-09-10",
                    "inLibrary": True,
                }
            ]
        }

    async def get_sync_status(self, cookie):
        self.calls.append("sync_status")
        return {"lastSyncedAt": None}

    async def create_todo(self, cookie, payload):
        self.write_calls.append(("create_todo", payload))
        return {"id": "todo-1", "title": payload["title"]}

    async def update_todo(self, cookie, todo_id, payload):
        self.write_calls.append(("update_todo", todo_id, payload))
        return {"id": todo_id, **payload}

    async def delete_todo(self, cookie, todo_id):
        self.write_calls.append(("delete_todo", todo_id))
        return {"id": todo_id, "deleted": True}

    async def mutate_schedule(self, cookie, todo_id, payload):
        self.write_calls.append(("schedule_mutation", todo_id, payload))
        return {"id": todo_id, **payload}


class CompositeRouter:
    async def plan(self, question):
        from serinder_agent.models import IntentPlan

        return IntentPlan(
            intent=AgentIntent.COMPOSITE_READ,
            tool_candidates=["academic_list", "planner_query"],
            slots={"from": "2026-09-07", "to": "2026-09-13"},
            source="llm",
        )

    async def classify(self, question):
        return RouteDecision(intent=AgentIntent.COMPOSITE_READ, source="llm")


class CreateRouter:
    async def plan(self, question):
        from serinder_agent.models import IntentPlan

        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation"],
            operation=ToolOperation.CREATE,
            slots={"title": "복습"},
            source="fallback",
        )

    async def classify(self, question):
        return RouteDecision(intent=AgentIntent.TODO_CREATE, source="fallback")


class DeleteRouter:
    async def plan(self, question):
        from serinder_agent.models import IntentPlan

        return IntentPlan(
            intent=AgentIntent.TODO_DELETE,
            tool_candidates=["todo_mutation"],
            operation=ToolOperation.DELETE,
            slots={"itemId": "todo-1"},
            source="llm",
        )


class ScheduledCreateRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation", "schedule_mutation"],
            operation=ToolOperation.CREATE,
            slots={"title": "회의"},
            source="fallback",
        )

    async def classify(self, question):
        return RouteDecision(intent=AgentIntent.TODO_CREATE, source="fallback")


class SparseScheduledCreateRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation", "schedule_mutation"],
            operation=ToolOperation.CREATE,
            # A real structured LLM response owns the date/time semantics;
            # this fixture intentionally omits only the title for HITL.
            slots={
                "date": "2026-09-04",
                "start": "2026-09-04T10:00:00+09:00",
                "duration": 60,
            },
            source="llm",
        )


class SummaryRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.DEADLINE_SUMMARY,
            tool_candidates=["deadline_summary"],
            slots={"from": "2026-09-07", "to": "2026-09-13"},
            source="llm",
        )


@pytest.mark.asyncio
async def test_graph_runs_independent_reads_and_returns_composite_data():
    backend = CompositeBackend()

    result = await run_agent(
        "공지와 이번 주 시간표를 같이 보여줘",
        "JSESSIONID=abc",
        backend,
        router=CompositeRouter(),
    )

    assert result.intent is AgentIntent.COMPOSITE_READ
    assert result.status == "completed"
    assert result.data["notices"]
    assert result.data["planner"]["scheduled"]
    assert backend.calls == ["academic_list", "planner_query"]


@pytest.mark.asyncio
async def test_graph_expands_summary_dependency_before_read_execution():
    backend = CompositeBackend()

    result = await run_agent(
        "마감 순서대로 보여줘",
        "JSESSIONID=abc",
        backend,
        router=SummaryRouter(),
    )

    assert result.status == "completed"
    assert backend.calls == ["planner_query"]
    assert result.metadata["toolCalls"] == ["planner_query", "deadline_summary"]


def test_composite_response_surfaces_schedule_analysis_result():
    response = format_state_response(
        {
            "intent": AgentIntent.COMPOSITE_READ,
            "router_source": "llm",
            "tool_results": {
                "planner_query": {"scheduled": [{"id": "event-1"}], "library": []},
                "schedule_analysis": {
                    "conflicts": [{"items": ["event-1", "event-2"]}],
                    "freeSlots": [{"start": "2026-09-07T13:00:00+09:00"}],
                },
            },
            "data": {},
        }
    )

    assert "충돌 1개" in response.answer
    assert response.metadata["conflictCount"] == 1
    assert response.metadata["freeSlotCount"] == 1


@pytest.mark.asyncio
async def test_graph_interrupts_write_before_any_backend_mutation_and_resumes_after_approval():
    backend = CompositeBackend()
    checkpointer = MemorySaver()
    thread_id = "test-write-thread"

    pending = await run_agent(
        "복습 Todo 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=CreateRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )

    assert pending.status == "awaiting_approval"
    assert pending.thread_id == thread_id
    assert backend.write_calls == []

    completed = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=CreateRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"approved": True},
    )

    assert completed.status == "completed"
    assert backend.write_calls[0][0] == "create_todo"


@pytest.mark.asyncio
async def test_graph_delete_intent_executes_delete_operation_after_approval():
    backend = CompositeBackend()
    checkpointer = MemorySaver()
    thread_id = "test-delete-thread"

    pending = await run_agent(
        "todo-1 삭제해줘",
        "JSESSIONID=abc",
        backend,
        router=DeleteRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )

    assert pending.status == "needs_input"
    assert pending.metadata["selectionType"] == "todo"
    assert backend.write_calls == []

    approval_pending = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=DeleteRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"selection": "1"},
    )

    assert approval_pending.status == "awaiting_approval"

    completed = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=DeleteRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"approved": True},
    )

    assert completed.status == "completed"
    assert backend.write_calls == [("delete_todo", "todo-1")]


@pytest.mark.asyncio
async def test_graph_exposes_form_schema_for_scheduled_todo_fields():
    backend = CompositeBackend()
    checkpointer = MemorySaver()
    thread_id = "scheduled-fields-thread"
    pending = await run_agent(
        "회의 일정 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=ScheduledCreateRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )

    assert pending.status == "needs_input"
    schema = pending.metadata["inputSchema"]
    assert schema["type"] == "fields"
    assert [field["name"] for field in schema["fields"]] == ["date", "start", "duration"]
    assert schema["fields"][-1]["defaultValue"] == 60

    approval_pending = await run_agent(
        "입력 완료",
        "JSESSIONID=abc",
        backend,
        router=ScheduledCreateRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"date": "2026-09-04", "start": "10:00", "duration": 60},
    )

    assert approval_pending.status == "awaiting_approval"


@pytest.mark.asyncio
async def test_graph_uses_llm_schedule_slots_without_parser_supplement():
    backend = CompositeBackend()
    checkpointer = MemorySaver()
    thread_id = "scheduled-slot-supplement-thread"

    pending = await run_agent(
        "내일 10시에 일정 하나 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=SparseScheduledCreateRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )

    assert pending.status == "needs_input"
    assert pending.metadata["missingFields"] == ["title"]

    approval_pending = await run_agent(
        "회의 준비",
        "JSESSIONID=abc",
        backend,
        router=SparseScheduledCreateRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"title": "회의 준비"},
    )

    assert approval_pending.status == "awaiting_approval"
    schedule = next(call for call in approval_pending.tool_plan.calls if call.tool.value == "schedule_mutation")
    assert schedule.args["start"].endswith("T10:00:00+09:00")
    assert schedule.args["duration"] == 60
