import pytest
from pydantic import ValidationError

from serinder_agent.models import AgentQueryRequest, PlannerRange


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
