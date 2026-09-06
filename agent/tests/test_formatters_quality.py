from serinder_agent.formatters import format_state_response
from serinder_agent.models import AgentIntent


def test_deadline_summary_response_includes_sorted_deadline_entries():
    response = format_state_response({
        "intent": AgentIntent.DEADLINE_SUMMARY,
        "router_source": "llm",
        "tool_results": {
            "planner_query": {"scheduled": [], "library": []},
            "deadline_summary": {
                "from": "2026-09-07",
                "to": "2026-09-13",
                "count": 2,
                "deadlines": [
                    {"id": "a", "title": "운영체제 과제", "deadline": "2026-09-08T18:00:00+09:00"},
                    {"id": "b", "title": "복습", "deadline": "2026-09-10T23:59:00+09:00"},
                ],
            },
        },
        "data": {},
    })

    assert response.status == "completed"
    assert response.data["deadlineSummary"]["deadlines"][0]["title"] == "운영체제 과제"
    assert response.metadata["deadlineCount"] == 2


def test_schedule_analysis_response_includes_conflicts_and_free_slots():
    response = format_state_response({
        "intent": AgentIntent.SCHEDULE_ANALYSIS,
        "router_source": "llm",
        "tool_results": {
            "planner_query": {"scheduled": [], "library": []},
            "schedule_analysis": {
                "conflicts": [{"items": ["a", "b"]}],
                "freeSlots": [{"start": "2026-09-07T13:00:00+09:00", "end": "2026-09-07T14:00:00+09:00"}],
            },
        },
        "data": {},
    })

    assert response.data["scheduleAnalysis"]["conflicts"]
    assert response.data["scheduleAnalysis"]["freeSlots"]
    assert "빈 시간 1개" in response.answer


def test_planner_only_composite_response_does_not_claim_notice_data():
    response = format_state_response({
        "intent": AgentIntent.COMPOSITE_READ,
        "router_source": "llm",
        "tool_results": {
            "planner_query": {"scheduled": [{"id": "a"}], "library": [{"id": "b"}]},
        },
        "data": {},
    })

    assert response.answer == "일정 1개와 미배치 Todo 1개를 확인했어요."
