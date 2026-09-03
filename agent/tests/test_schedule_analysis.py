import pytest

from serinder_agent.tools import create_agent_tools


class AnalysisBackend:
    pass


@pytest.mark.asyncio
async def test_schedule_analysis_reports_conflicts_and_free_half_hour_slots():
    tools = create_agent_tools(AnalysisBackend(), "JSESSIONID=abc")

    result = await tools.schedule_analysis.ainvoke(
        {
            "plannerData": {
                "scheduled": [
                    {
                        "id": "a",
                        "startsAt": "2026-09-07T09:00:00+09:00",
                        "endsAt": "2026-09-07T10:00:00+09:00",
                    },
                    {
                        "id": "b",
                        "startsAt": "2026-09-07T09:30:00+09:00",
                        "endsAt": "2026-09-07T11:00:00+09:00",
                    },
                ]
            },
            "fromDate": "2026-09-07",
            "toDate": "2026-09-07",
            "workingHours": {"start": "08:00", "end": "12:00"},
            "minSlotMinutes": 30,
        }
    )

    assert len(result["conflicts"]) == 1
    assert any(slot["start"].endswith("08:00:00+09:00") for slot in result["freeSlots"])
    assert any(slot["start"].endswith("11:00:00+09:00") for slot in result["freeSlots"])
