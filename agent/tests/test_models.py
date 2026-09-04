import pytest
from pydantic import ValidationError

from serinder_agent.models import AgentQueryRequest, HITLReinterpretation, HITLReinterpretRequest, PlannerRange
from serinder_agent.graph_impl import _normalize_reinterpreted_slots


def test_agent_query_rejects_blank_question():
    with pytest.raises(ValidationError):
        AgentQueryRequest(question="  ")


def test_agent_query_strips_surrounding_whitespace():
    request = AgentQueryRequest(question="  현재 공지 알려줘  ")

    assert request.question == "현재 공지 알려줘"


def test_planner_range_rejects_end_before_start():
    with pytest.raises(ValidationError):
        PlannerRange(
            start="2026-09-02T00:00:00+09:00",
            end="2026-09-01T00:00:00+09:00",
        )


def test_hitl_reinterpretation_accepts_structured_slots_and_context():
    request = HITLReinterpretRequest(
        originalQuestion="이번 주 일정 보여줘",
        pendingFields=["from", "to"],
        existingSlots={},
        userReply="이번 주 기준으로",
        now="2026-09-04T10:00:00+09:00",
    )
    decision = HITLReinterpretation.model_validate({
        "slots": {
            "from": "2026-08-31T00:00:00+09:00",
            "to": "2026-09-06T23:59:59+09:00",
        },
        "unresolvedFields": [],
    })

    assert request.user_reply == "이번 주 기준으로"
    assert decision.slots["from"].startswith("2026-08-31")


def test_hitl_reinterpretation_drops_internal_ids_and_flattens_changes():
    slots = _normalize_reinterpreted_slots(
        {
            "itemId": "model-must-not-select",
            "changes": {"dueDate": "2026-09-04", "itemId": "another-id"},
        },
        {"_selectedTodoDate": "2026-09-03"},
    )

    assert slots == {"dueDate": "2026-09-04"}
