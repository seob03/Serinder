import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph_v2 import run_agent_v2
from serinder_agent.models import AgentIntent, IntentPlan


class NoticeRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            tool_candidates=["academic_search", "academic_detail"],
            slots={"query": "학사 공지", "needsDetail": True},
            source="llm",
        )


class NoticeBackend:
    def __init__(self):
        self.details = []

    async def search_notices(self, cookie, query, **kwargs):
        return {"notices": [{"id": "n1", "title": "첫 공지"}, {"id": "n2", "title": "둘째 공지"}]}

    async def get_notice_detail(self, cookie, notice_id=None, external_id=None):
        self.details.append(notice_id or external_id)
        return {"id": notice_id or external_id, "title": "상세 공지", "content": "본문"}


class Router:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(intent=AgentIntent.TODO_CREATE, tool_candidates=["todo_mutation"], source="llm")


class Backend:
    async def create_todo(self, cookie, payload):
        raise AssertionError("approval 전에는 write가 실행되면 안 됨")


@pytest.mark.asyncio
async def test_graph_v2_interrupts_for_missing_title_without_writing() -> None:
    response = await run_agent_v2(
        "Todo 하나 만들어줘",
        "cookie",
        Backend(),
        router=Router(),
        checkpointer=MemorySaver(),
        thread_id="v2-fields",
    )

    assert response.status == "needs_input"
    assert response.metadata["graphVersion"] == "v2"
    assert "title" in response.metadata["missingFields"]


@pytest.mark.asyncio
async def test_graph_v2_selects_ambiguous_notice_before_detail() -> None:
    backend = NoticeBackend()
    saver = MemorySaver()
    pending = await run_agent_v2(
        "공지 상세 보여줘",
        "cookie",
        backend,
        router=NoticeRouter(),
        checkpointer=saver,
        thread_id="v2-notice-selection",
    )

    assert pending.status == "needs_input"
    assert pending.metadata["selectionType"] == "notice"
    assert len(pending.metadata["candidateOptions"]) == 2
    assert backend.details == []

    final = await run_agent_v2(
        "2번",
        "cookie",
        backend,
        router=NoticeRouter(),
        checkpointer=saver,
        thread_id="v2-notice-selection",
        resume="2번",
    )

    assert final.status == "completed"
    assert backend.details == ["n2"]


@pytest.mark.asyncio
async def test_graph_v2_rebuilds_task_plan_after_selection_and_preserves_original_question() -> None:
    class ReplanningRouter(NoticeRouter):
        def __init__(self):
            self.plan_calls = []

        async def plan(self, question, *, history=None, now=None):
            self.plan_calls.append(question)
            return await super().plan(question, history=history, now=now)

    router = ReplanningRouter()
    backend = NoticeBackend()
    saver = MemorySaver()
    await run_agent_v2(
        "공지 상세 보여줘",
        "cookie",
        backend,
        router=router,
        checkpointer=saver,
        thread_id="v2-selection-replan",
    )
    final = await run_agent_v2(
        "2번",
        "cookie",
        backend,
        router=router,
        checkpointer=saver,
        thread_id="v2-selection-replan",
        resume="2번",
    )

    assert final.status == "completed"
    assert len(router.plan_calls) == 2
    assert "사용자 추가 답변: 2번" in router.plan_calls[-1]
    assert final.metadata["originalQuestion"] == "공지 상세 보여줘"


@pytest.mark.asyncio
async def test_graph_v2_recovers_empty_candidates_for_supported_todo_update() -> None:
    class EmptyCandidateRouter:
        async def plan(self, question, *, history=None, now=None):
            return IntentPlan(
                intent=AgentIntent.TODO_UPDATE,
                tool_candidates=[],
                operation="update",
                slots={"targetQuery": "과제 복습", "title": "복습 제출"},
                source="llm",
            )

    class TodoBackend:
        def __init__(self):
            self.calls = []

        async def get_todo_candidates(self, cookie):
            self.calls.append("todo_resolve")
            return [{"id": "todo-1", "title": "과제 복습"}]

        async def update_todo(self, cookie, todo_id, payload):
            self.calls.append("todo_mutation")
            return {"id": todo_id, **payload}

    backend = TodoBackend()
    response = await run_agent_v2(
        "과제 복습 제목을 바꿔줘",
        "cookie",
        backend,
        router=EmptyCandidateRouter(),
        checkpointer=MemorySaver(),
        thread_id="v2-empty-candidates",
    )

    assert response.status == "awaiting_approval"
    assert response.metadata["candidateRecovery"]["source"] == "crag"
    assert backend.calls == ["todo_resolve"]


@pytest.mark.asyncio
async def test_graph_v2_terminates_repeated_identical_hitl_questions() -> None:
    class MissingInfoRouter:
        async def plan(self, question, *, history=None, now=None):
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=["todo_mutation"],
                operation="create",
                slots={},
                source="llm",
            )

    saver = MemorySaver()
    kwargs = {
        "cookie": "cookie",
        "client": Backend(),
        "router": MissingInfoRouter(),
        "checkpointer": saver,
        "thread_id": "v2-hitl-limit",
    }
    first = await run_agent_v2("Todo 만들어줘", resume=None, **kwargs)
    second = await run_agent_v2("답변", resume="답변", **kwargs)
    third = await run_agent_v2("답변", resume="답변", **kwargs)

    assert first.status == "needs_input"
    assert second.status == "needs_input"
    assert third.status == "error"
    assert third.metadata["planningReason"] == "HITL_RETRY_LIMIT"


@pytest.mark.asyncio
async def test_hitl_refreshes_intent_and_preserves_repair_budget():
    from serinder_agent.graph_v2 import build_graph_v2
    from langgraph.types import Command

    class ReplyRouter:
        def __init__(self):
            self.questions = []

        async def plan(self, question, **kwargs):
            self.questions.append(question)
            return IntentPlan(intent=AgentIntent.TODO_CREATE, tool_candidates=["todo_mutation"],
                              slots={"title": "회의 준비"} if "회의 준비" in question else {}, source="llm")

    router = ReplyRouter()
    graph = build_graph_v2(Backend(), "cookie", router=router, checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "hitl-refresh"}}
    await graph.ainvoke({"question": "Todo 생성", "repair_count": 0}, config)
    await graph.ainvoke(Command(resume="제목은 회의 준비"), config)
    state = await graph.aget_state(config)
    assert len(router.questions) == 2
    assert "회의 준비" in router.questions[-1]
    assert state.values["repair_count"] == 0
    assert state.values["hitl_count"] == 1
