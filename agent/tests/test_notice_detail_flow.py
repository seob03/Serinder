import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import run_agent
from serinder_agent.models import AgentIntent, IntentPlan


class NoticeBackend:
    def __init__(self):
        self.detail_ids = []

    async def search_notices(self, cookie, query, **kwargs):
        return {
            "query": query,
            "notices": [
                {"id": "notice-1", "title": "폭력예방교육 안내", "courseName": "교양"},
                {"id": "notice-2", "title": "폭력예방교육 수강 방법", "courseName": "교양"},
            ],
        }

    async def get_notice_detail(self, cookie, *, notice_id=None, external_id=None):
        self.detail_ids.append(notice_id or external_id)
        return {"id": notice_id or external_id, "title": "상세 공지", "body": "본문"}


class NoticeRouter:
    async def plan(self, question, **kwargs):
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            tool_candidates=["academic_search", "academic_detail"],
            slots={"query": "폭력예방교육"},
            source="llm",
        )


@pytest.mark.asyncio
async def test_notice_search_prompts_for_candidate_before_detail():
    backend = NoticeBackend()
    saver = MemorySaver()
    pending = await run_agent(
        "폭력예방교육 내용 알려줘",
        "JSESSIONID=abc",
        backend,
        router=NoticeRouter(),
        checkpointer=saver,
        thread_id="notice-flow",
    )

    assert pending.status == "needs_input"
    assert pending.metadata["selectionType"] == "notice"
    assert backend.detail_ids == []

    completed = await run_agent(
        "1번",
        "JSESSIONID=abc",
        backend,
        router=NoticeRouter(),
        checkpointer=saver,
        thread_id="notice-flow",
        resume={"selection": "1"},
    )

    assert completed.status == "completed"
    assert backend.detail_ids == ["notice-1"]
    assert completed.answer == "상세 공지 원문을 확인했어요."
