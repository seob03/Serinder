from datetime import datetime

import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.date_range import resolve_planner_range
from serinder_agent.graph import run_agent
from serinder_agent.models import (
    AgentIntent,
    HITLReinterpretation,
    HITLReinterpretRequest,
    IntentPlan,
)


class PlannerBackend:
    def __init__(self):
        self.received_range = None

    async def get_planner_items(self, cookie, planner_range, include_completed=True, **kwargs):
        self.received_range = planner_range
        return {
            "scheduled": [{"id": "event-1", "title": "수업", "startsAt": "2026-09-02T10:00:00+09:00"}],
            "library": [],
            "from": planner_range.start.isoformat(),
            "to": planner_range.end.isoformat(),
        }


class RouterWithReinterpretation:
    def __init__(self, *, now: datetime):
        self.reinterpret_calls = []
        self.now = now

    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.PLANNER_LIST,
            tool_candidates=["planner_query"],
            slots={},
            source="llm",
        )

    async def reinterpret(self, request: HITLReinterpretRequest):
        self.reinterpret_calls.append(request)
        assert request.original_question == "일정 보여줘"
        assert request.user_reply == "이번 주 기준으로"
        planner_range = resolve_planner_range("이번 주", self.now)
        return HITLReinterpretation(
            slots={
                "from": planner_range.start.isoformat(),
                "to": planner_range.end.isoformat(),
            },
            unresolved_fields=[],
        )


@pytest.mark.asyncio
async def test_graph_reinterprets_hitl_week_answer_before_crag():
    backend = PlannerBackend()
    checkpointer = MemorySaver()
    thread_id = "hitl-week-reinterpret"
    reference_now = datetime.fromisoformat("2026-09-02T10:00:00+09:00")
    router = RouterWithReinterpretation(now=reference_now)

    pending = await run_agent(
        "일정 보여줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
    )
    assert pending.status == "needs_input"
    assert pending.metadata["missingFields"] == ["from", "to"]

    resumed = await run_agent(
        "이번 주 기준으로",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id=thread_id,
        resume={"message": "이번 주 기준으로"},
    )

    assert resumed.status == "completed"
    assert len(router.reinterpret_calls) == 1
    assert resumed.metadata["hitlReinterpretSource"] == "llm"
    expected_range = resolve_planner_range("이번 주", reference_now)
    assert backend.received_range.start == expected_range.start
    assert backend.received_range.end == expected_range.end
