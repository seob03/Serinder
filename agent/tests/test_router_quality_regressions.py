from datetime import datetime

import pytest

from serinder_agent.crag import select_tools
from serinder_agent.date_range import SEOUL
from serinder_agent.models import (
    AgentIntent,
    IntentPlan,
    LLMRouteDecision,
    ToolName,
    ToolOperation,
)
from serinder_agent.router_impl import LLMQuestionRouter, _router_system_message


def test_route_decision_canonicalizes_unplaced_aliases_without_reparsing_question():
    decision = LLMRouteDecision.model_validate(
        {
            "intent": "planner_list",
            "toolCandidates": ["planner_query"],
            "slots": {"unassignedOnly": True, "placement": "unplaced"},
        }
    )

    plan = decision.to_intent_plan()

    assert plan.slots["unplacedOnly"] is True
    assert "unassignedOnly" not in plan.slots
    assert "placement" not in plan.slots


def test_router_prompt_contains_contrast_examples_for_notice_and_schedule_boundaries():
    prompt = _router_system_message(datetime(2026, 9, 7, 10, 0, tzinfo=SEOUL))

    assert '"unplacedOnly":true' in prompt
    assert '"mutationDomain":"schedule"' in prompt
    assert "공지 본문 자세히 읽어줘" in prompt
    assert "30분으로 줄여줘" in prompt
    assert "이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘" in prompt
    assert "공지에서 수강신청 일정 찾아줘" in prompt


@pytest.mark.asyncio
async def test_router_repairs_structural_query_leakage_once():
    class FakeModel:
        def __init__(self):
            self.calls = 0

        async def ainvoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                return {
                    "intent": "planner_list",
                    "toolCandidates": ["planner_query"],
                    "slots": {"todoQuery": "9월 1일부터 9월 7일까지 과제"},
                    "dateSpec": {
                        "kind": "range",
                        "startDate": "2026-09-01",
                        "endDate": "2026-09-07",
                    },
                }
            return {
                "intent": "planner_list",
                "toolCandidates": ["planner_query"],
                "slots": {"todoQuery": "과제"},
                "dateSpec": {
                    "kind": "range",
                    "startDate": "2026-09-01",
                    "endDate": "2026-09-07",
                },
            }

    model = FakeModel()
    plan = await LLMQuestionRouter(model).plan(
        "9월 1일부터 9월 7일까지 과제 일정만 보여줘",
        now=datetime(2026, 9, 7, 10, 0, tzinfo=SEOUL),
    )

    assert model.calls == 2
    assert plan.slots["todoQuery"] == "과제"


def test_crag_clarifies_generic_notice_detail_query():
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_DETAIL,
        tool_candidates=["academic_search", "academic_detail"],
        slots={"query": "공지"},
    )

    decision = select_tools(plan)

    assert decision.status == "clarify"
    assert "query" in decision.missing_fields


def test_crag_routes_schedule_resize_domain_away_from_todo_update():
    plan = IntentPlan(
        intent=AgentIntent.TODO_UPDATE,
        tool_candidates=["todo_resolve", "todo_mutation"],
        operation=ToolOperation.UPDATE,
        slots={
            "targetQuery": "과제 복습",
            "duration": 30,
            "mutationDomain": "schedule",
        },
    )

    decision = select_tools(plan)

    assert decision.status == "allow"
    assert [call.tool for call in decision.tool_plan.calls] == [
        ToolName.TODO_RESOLVE,
        ToolName.SCHEDULE_MUTATION,
    ]
    assert decision.tool_plan.calls[-1].operation is ToolOperation.RESIZE
