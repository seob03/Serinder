import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import run_agent
from serinder_agent.models import (
    AgentIntent,
    HITLReinterpretRequest,
    HITLReinterpretation,
    IntentPlan,
    ToolOperation,
)


class TodoBackend:
    def __init__(self):
        self.write_calls = []

    async def get_todo_candidates(self, cookie):
        return {
            "items": [
                {
                    "id": "todo-1",
                    "title": "운영체제 과제1",
                    "courseName": "운영체제",
                    "scheduledDate": "2026-09-10",
                    "inLibrary": True,
                },
                {
                    "id": "todo-2",
                    "title": "운영체제 과제2",
                    "courseName": "운영체제",
                    "scheduledDate": "2026-09-11",
                    "inLibrary": False,
                },
            ]
        }

    async def delete_todo(self, cookie, todo_id):
        self.write_calls.append(("delete_todo", todo_id))
        return {"id": todo_id, "deleted": True}


class DeleteByTitleRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_DELETE,
            tool_candidates=["todo_mutation"],
            operation=ToolOperation.DELETE,
            slots={"targetQuery": "운영체제 과제"},
            source="llm",
        )


class UpdateByTitleRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_UPDATE,
            tool_candidates=["todo_mutation"],
            operation=ToolOperation.UPDATE,
            slots={"targetQuery": "운영체제 과제"},
            source="llm",
        )


class DeleteWithoutClueRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.TODO_DELETE,
            tool_candidates=["todo_mutation"],
            operation=ToolOperation.DELETE,
            slots={},
            source="llm",
        )


class DeleteWithSelectionReinterpretationRouter(DeleteWithoutClueRouter):
    def __init__(self):
        self.reinterpret_calls = []

    async def reinterpret(self, request: HITLReinterpretRequest):
        self.reinterpret_calls.append(request)
        return HITLReinterpretation(slots={"targetQuery": "운영체제 과제2"})


class UpdateWithChangeReinterpretationRouter(UpdateByTitleRouter):
    def __init__(self):
        self.reinterpret_calls = []

    async def reinterpret(self, request: HITLReinterpretRequest):
        self.reinterpret_calls.append(request)
        assert request.selected_todo["title"] == "운영체제 과제1"
        assert request.selected_todo["subject"] == "운영체제"
        assert request.selected_todo["dueDate"] == "2026-09-10"
        return HITLReinterpretation(slots={"changes": {"dueDate": "2026-09-11"}})


@pytest.mark.asyncio
async def test_delete_always_pauses_with_public_todo_candidates_then_uses_selected_id():
    backend = TodoBackend()
    checkpointer = MemorySaver()
    thread_id = "todo-selection-thread"

    pending = await run_agent(
        "운영체제 과제 하나 삭제해줘",
        "JSESSIONID=abc",
        backend,
        router=DeleteByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )

    assert pending.status == "needs_input"
    assert pending.metadata["selectionType"] == "todo"
    assert [option["choice"] for option in pending.metadata["candidateOptions"]] == [1, 2]
    assert all("id" not in option for option in pending.metadata["candidateOptions"])
    assert backend.write_calls == []

    selected = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=DeleteByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"selection": "1"},
    )

    assert selected.status == "awaiting_approval"
    mutation = next(call for call in selected.tool_plan.calls if call.tool.value == "todo_mutation")
    assert mutation.args["itemId"] == "todo-1"
    assert backend.write_calls == []

    completed = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=DeleteByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"approved": True},
    )

    assert completed.status == "completed"
    assert backend.write_calls == [("delete_todo", "todo-1")]


@pytest.mark.asyncio
async def test_update_selects_target_before_asking_for_change_fields():
    backend = TodoBackend()
    checkpointer = MemorySaver()
    thread_id = "todo-update-selection-thread"

    pending = await run_agent(
        "운영체제 과제 수정해줘",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )

    assert pending.status == "needs_input"
    assert pending.metadata["selectionType"] == "todo"

    change_request = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"selection": "1"},
    )

    assert change_request.status == "needs_input"
    assert change_request.pending_question == "선택한 Todo에서 수정할 내용을 알려주세요."

    approval_pending = await run_agent(
        "제목을 복습 제출로 바꿔줘",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"changes": "제목을 복습 제출로 바꿔줘"},
    )

    assert approval_pending.status == "awaiting_approval"
    mutation = next(call for call in approval_pending.tool_plan.calls if call.tool.value == "todo_mutation")
    assert mutation.args["itemId"] == "todo-1"
    assert mutation.args["title"] == "복습 제출"


@pytest.mark.asyncio
async def test_update_accepts_natural_date_change_after_todo_selection():
    backend = TodoBackend()
    checkpointer = MemorySaver()
    thread_id = "todo-update-date-thread"

    pending = await run_agent(
        "과제 복습 일정 수정해줘",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )
    assert pending.status == "needs_input"

    selected = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"selection": "1"},
    )
    assert selected.status == "needs_input"

    approval_pending = await run_agent(
        "일정을 9월 4일로 바꿔줘",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"changes": "일정을 9월 4일로 바꿔줘"},
    )

    assert approval_pending.status == "awaiting_approval"
    mutation = next(call for call in approval_pending.tool_plan.calls if call.tool.value == "todo_mutation")
    assert mutation.args["dueDate"] == "2026-09-04"


@pytest.mark.asyncio
async def test_update_accepts_relative_date_change_after_todo_selection():
    backend = TodoBackend()
    checkpointer = MemorySaver()
    thread_id = "todo-update-relative-date-thread"

    pending = await run_agent(
        "과제 복습 일정 수정해줘",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
    )
    assert pending.status == "needs_input"

    selected = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"selection": "1"},
    )
    assert selected.status == "needs_input"

    approval_pending = await run_agent(
        "일정을 하루 미뤄줘",
        "JSESSIONID=abc",
        backend,
        router=UpdateByTitleRouter(),
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"changes": "일정을 하루 미뤄줘"},
    )

    assert approval_pending.status == "awaiting_approval"
    mutation = next(call for call in approval_pending.tool_plan.calls if call.tool.value == "todo_mutation")
    assert mutation.args["dueDate"] == "2026-09-11"


@pytest.mark.asyncio
async def test_delete_without_target_clue_still_shows_first_candidate_page():
    backend = TodoBackend()
    pending = await run_agent(
        "Todo 삭제해줘",
        "JSESSIONID=abc",
        backend,
        router=DeleteWithoutClueRouter(),
        checkpointer=MemorySaver(),
        thread_id="todo-delete-without-clue",
    )

    assert pending.status == "needs_input"
    assert pending.metadata["selectionType"] == "todo"
    assert [item["title"] for item in pending.metadata["candidateOptions"]] == [
        "운영체제 과제1", "운영체제 과제2"
    ]


@pytest.mark.asyncio
async def test_selection_clue_is_reinterpreted_before_retrying_todo_search():
    backend = TodoBackend()
    router = DeleteWithSelectionReinterpretationRouter()
    checkpointer = MemorySaver()
    thread_id = "todo-selection-reinterpret-thread"

    pending = await run_agent(
        "Todo 삭제해줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
    )
    assert pending.status == "needs_input"

    retry = await run_agent(
        "운영체제 과제2번",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"message": "운영체제 과제2번"},
    )

    assert retry.status == "needs_input"
    assert len(router.reinterpret_calls) == 1
    assert router.reinterpret_calls[0].pending_fields == ["targetQuery"]
    assert retry.metadata["candidateOptions"][0]["title"] == "운영체제 과제2"


@pytest.mark.asyncio
async def test_selected_todo_context_is_sent_when_reinterpreting_change_fields():
    backend = TodoBackend()
    router = UpdateWithChangeReinterpretationRouter()
    checkpointer = MemorySaver()
    thread_id = "todo-change-reinterpret-thread"

    pending = await run_agent(
        "운영체제 과제 수정해줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
    )
    assert pending.status == "needs_input"

    change_prompt = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"selection": "1"},
    )
    assert change_prompt.status == "needs_input"

    approval = await run_agent(
        "날짜를 하루 미뤄줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"changes": "날짜를 하루 미뤄줘"},
    )

    assert approval.status == "awaiting_approval"
    assert len(router.reinterpret_calls) == 1
    mutation = next(call for call in approval.tool_plan.calls if call.tool.value == "todo_mutation")
    assert mutation.args["dueDate"] == "2026-09-11"
