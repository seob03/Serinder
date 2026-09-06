from datetime import datetime

import pytest

from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation
from serinder_agent.router_impl import LLMQuestionRouter, supplement_intent_plan


class FakeStructuredModel:
    def __init__(self, response):
        self.response = response
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return self.response


@pytest.mark.asyncio
async def test_llm_date_spec_is_resolved_without_parsing_original_sentence():
    model = FakeStructuredModel({
        "intent": "planner_list",
        "toolCandidates": ["planner_query"],
        "dateSpec": {"kind": "relative_day", "dayOffset": 1},
    })
    router = LLMQuestionRouter(model)

    plan = await router.plan(
        "그때 일정 보여줘",
        now=datetime.fromisoformat("2026-09-05T10:00:00+09:00"),
    )
    supplemented = supplement_intent_plan(
        plan,
        "그때 일정 보여줘",
        now=datetime.fromisoformat("2026-09-05T10:00:00+09:00"),
    )

    assert plan.intent is AgentIntent.PLANNER_LIST
    assert supplemented.slots["from"].startswith("2026-09-06T00:00:00+09:00")
    assert supplemented.slots["to"].startswith("2026-09-06T23:59:59")


def test_llm_clock_only_start_is_composed_with_resolved_date():
    """시간만 반환한 provider도 Java에 ISO datetime을 받도록 만든다."""

    plan = IntentPlan(
        intent=AgentIntent.TODO_CREATE,
        tool_candidates=["todo_mutation", "schedule_mutation"],
        operation=ToolOperation.CREATE,
        slots={"title": "회의 준비", "start": "10:00", "duration": 60},
        date_spec={"kind": "relative_day", "dayOffset": 1},
        source="llm",
    )

    supplemented = supplement_intent_plan(
        plan,
        "내일 오전 10시에 회의 준비 일정 추가해줘",
        now=datetime.fromisoformat("2026-09-05T10:00:00+09:00"),
    )

    assert supplemented.slots["date"] == "2026-09-06"
    assert supplemented.slots["dueDate"] == "2026-09-06"
    assert supplemented.slots["start"] == "2026-09-06T10:00:00+09:00"
