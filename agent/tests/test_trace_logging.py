import logging

import httpx
import pytest

from serinder_agent.backend_client import BackendClient
from serinder_agent.graph import run_agent
from serinder_agent.models import AgentIntent, IntentPlan


class CompositeRouter:
    async def plan(self, question):
        return IntentPlan(
            intent=AgentIntent.COMPOSITE_READ,
            tool_candidates=["academic_list", "planner_query"],
            slots={"from": "2026-09-07", "to": "2026-09-13"},
            source="fallback",
        )


def backend_response(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/ecampus/notices":
        return httpx.Response(200, json={"notices": [], "lastSyncedAt": None}, request=request)
    if request.url.path == "/api/calendar-items/library":
        return httpx.Response(200, json=[], request=request)
    return httpx.Response(200, json=[], request=request)


@pytest.mark.asyncio
async def test_agent_trace_logs_request_crag_execution_and_response(caplog):
    caplog.set_level(logging.INFO, logger="serinder_agent")
    client = BackendClient(
        "http://java.test",
        transport=httpx.MockTransport(backend_response),
    )

    try:
        result = await run_agent(
            "이번 주 공지와 시간표 보여줘",
            "JSESSIONID=secret; MoodleSession=private-token",
            client,
            router=CompositeRouter(),
        )
    finally:
        await client.aclose()

    assert result.status == "completed"
    logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "agent-request stage=start" in logs
    assert "question=이번 주 공지와 시간표 보여줘" in logs
    assert "toolCandidates=" in logs
    assert "filtered=" in logs
    assert "agent-execution stage=summary" in logs
    assert "agent-response stage=end" in logs
    assert "JSESSIONID" not in logs
    assert "MoodleSession" not in logs
    assert "private-token" not in logs
