import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.date_range import resolve_planner_range
from serinder_agent.graph import run_agent
from serinder_agent.graph_impl import _clarification_question, _parse_change_slots, _resume_slots
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation


class Backend:
    def __init__(self):
        self.writes = []

    async def get_notice_list(self, cookie):
        return {"notices": [{"id": "notice-1", "title": "개강 안내"}]}

    async def create_todo(self, cookie, payload):
        self.writes.append(payload)
        return {"id": "todo-1", **payload}


class Router:
    async def plan(self, question):
        if "추가" in question:
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=["todo_mutation"],
                operation=ToolOperation.CREATE,
                slots={"title": "복습"},
            )
            return IntentPlan(intent=AgentIntent.NOTICE_LIST, tool_candidates=["academic_list"])


@pytest.mark.asyncio
async def test_new_question_on_same_thread_drops_previous_mutation_result():
    backend = Backend()
    checkpointer = MemorySaver()
    router = Router()

    pending = await run_agent(
        "복습 추가해줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id="reused-thread",
    )
    assert pending.status == "awaiting_approval"

    approved = await run_agent(
        "승인",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id="reused-thread",
        resume={"approved": True},
    )
    assert approved.status == "completed"

    notice = await run_agent(
        "공지 보여줘",
        "JSESSIONID=abc",
        backend,
        router=router,
        checkpointer=checkpointer,
        thread_id="reused-thread",
    )

    assert notice.intent is AgentIntent.NOTICE_LIST
    assert notice.tool == "get_notice_list"
    assert notice.data["notices"]
    assert "mutations" not in notice.data
    assert notice.metadata["evidenceVerification"]["academic_list"]["status"] == "correct"


def test_resume_slots_parses_korean_week_preset():
    values = _resume_slots("이번주 기준으로", ["from", "to"])
    expected = resolve_planner_range("이번 주")

    assert values == {"from": expected.start.isoformat(), "to": expected.end.isoformat()}


def test_resume_slots_parses_explicit_month_day_range():
    values = _resume_slots("9월 1일부터 9월 7일", ["from", "to"])

    assert values["from"].startswith("2026-09-01T00:00:00")
    assert values["to"].startswith("2026-09-07T23:59:59")


def test_resume_slots_normalizes_natural_schedule_values():
    values = _resume_slots("내일 오전 10시 90분", ["date", "start", "duration"])

    assert values["date"] == resolve_planner_range("내일").start.date().isoformat()
    assert values["start"].endswith("T10:00:00+09:00")
    assert values["duration"] == 90


def test_clarification_question_includes_actionable_examples():
    question = _clarification_question(["date", "start", "duration"], [])

    assert "예: 9월 4일" in question
    assert "예: 오전 10시" in question
    assert "예: 30, 60, 90" in question


def test_change_slots_parse_explicit_date_and_relative_day_shift():
    assert _parse_change_slots(
        "일정을 9월 4일로 바꿔줘",
        base_date="2026-09-03",
    ) == {"dueDate": "2026-09-04"}
    assert _parse_change_slots(
        "일정을 하루 미뤄줘",
        base_date="2026-09-03",
    ) == {"dueDate": "2026-09-04"}
