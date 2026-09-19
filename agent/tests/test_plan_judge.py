import pytest

from serinder_agent.models import ToolName, ToolOperation
from serinder_agent.plan_judge import JudgeGateDecision, judge_gate, review_task_plan
from serinder_agent.task_plan import TaskPlan, TaskStep


def _plan(*steps: TaskStep, source: str = "llm") -> TaskPlan:
    return TaskPlan(
        goal="테스트",
        summary="테스트",
        confidence=0.9,
        source=source,
        steps=list(steps),
    )


def _read(step_id: str = "list") -> TaskStep:
    return TaskStep(id=step_id, tool=ToolName.ACADEMIC_LIST, operation=ToolOperation.LIST)


def _delete() -> TaskStep:
    return TaskStep(
        id="delete",
        tool=ToolName.TODO_MUTATION,
        operation=ToolOperation.DELETE,
        args={"itemId": "todo-1"},
        requires_approval=True,
    )


def test_judge_gate_skips_simple_read() -> None:
    decision = judge_gate(_plan(_read()), validation=None)

    assert isinstance(decision, JudgeGateDecision)
    assert decision.required is False


def test_judge_gate_requires_review_for_dependency_and_mutation() -> None:
    decision = judge_gate(
        _plan(_read("search"), _delete()),
        validation=None,
        hitl_changed=True,
    )

    assert decision.required is True
    assert "multiple_steps" in decision.reasons
    assert "risky_mutation" in decision.reasons
    assert "hitl_changed" in decision.reasons


@pytest.mark.asyncio
async def test_review_task_plan_uses_structured_judge_result() -> None:
    class FakeJudge:
        async def ainvoke(self, messages):
            return {
                "verdict": "approve",
                "reason": "단계와 의존성이 일치합니다.",
                "feedback": [],
                "missing_fields": [],
            }

    result = await review_task_plan(FakeJudge(), _plan(_read()), question="공지 목록 보여줘")

    assert result.verdict == "approve"
    assert result.feedback == []


@pytest.mark.asyncio
async def test_judge_reviews_only_pending_mutations_and_accepts_observer_values() -> None:
    class CapturingJudge:
        def __init__(self):
            self.messages = None

        async def ainvoke(self, messages):
            self.messages = messages
            return {"verdict": "approve", "reason": "구체 변경 확인"}

    judge = CapturingJudge()
    plan = _plan(
        _read("read_notice"),
        TaskStep(
            id="create",
            tool=ToolName.TODO_MUTATION,
            operation=ToolOperation.CREATE,
            args={"title": "교육 이수", "dueDate": "2026-09-30"},
            dependsOn=["read_notice"],
            requiresApproval=True,
        ),
    )

    result = await review_task_plan(
        judge,
        plan,
        question="공지 기한으로 Todo 생성",
        step_results={"read_notice": {"notice": {"content": "9월 30일까지"}}},
        step_statuses={"read_notice": "succeeded", "create": "pending"},
    )

    assert result.verdict == "approve"
    prompt = judge.messages[0].content
    payload = judge.messages[1].content
    assert "Observer 추출이라는 이유로 revise하지 않는다" in prompt
    assert "pendingMutations" in payload
    assert "taskPlan" not in payload
