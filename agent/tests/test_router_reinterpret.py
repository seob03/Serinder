import pytest

from serinder_agent.models import HITLReinterpretRequest
from serinder_agent.router_impl import LLMQuestionRouter


class FakeStructuredModel:
    def __init__(self, response):
        self.response = response
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return self.response


@pytest.mark.asyncio
async def test_llm_router_reinterprets_natural_hitl_answer():
    model = FakeStructuredModel({
        "slots": {"dueDate": "2026-09-04"},
        "unresolvedFields": [],
    })
    route_model = FakeStructuredModel({"intent": "planner_list"})
    router = LLMQuestionRouter(route_model, reinterpret_model=model)
    request = HITLReinterpretRequest(
        originalQuestion="과제 복습 Todo 수정해줘",
        pendingFields=["changes"],
        existingSlots={"_selectedTodoDate": "2026-09-03"},
        userReply="하루 미뤄줘",
        selectedTodo={"title": "과제 복습", "dueDate": "2026-09-03"},
        now="2026-09-04T10:00:00+09:00",
    )

    result = await router.reinterpret(request)

    assert result.slots == {"dueDate": "2026-09-04"}
    prompt = model.messages[-1].content
    assert "과제 복습 Todo 수정해줘" in prompt
    assert "하루 미뤄줘" in prompt
    assert "2026-09-03" in prompt
    assert route_model.messages is None
