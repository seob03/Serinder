import pytest

from serinder_agent.models import IntentPlan
from serinder_agent.plan_observer import PlanObservationRequest
from serinder_agent.router_impl import (
    LLMQuestionRouter,
    _observation_system_message,
    _task_planner_system_message,
)
from serinder_agent.dynamic_planner import CandidateRecoveryRequest
from serinder_agent.task_plan import TaskPlanGenerationRequest


class FakeTaskModel:
    def __init__(self, value):
        self.value = value
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return self.value


@pytest.mark.asyncio
async def test_router_returns_llm_task_plan_with_dependencies_as_returned():
    model = FakeTaskModel(
        {
            "goal": "notice_detail",
            "summary": "검색 결과를 상세 조회",
            "confidence": 0.91,
            "steps": [
                {
                    "id": "search",
                    "tool": "academic_search",
                    "operation": "search",
                    "args": {"query": "장학"},
                    "outputKeys": ["selectedNotice.id"],
                },
                {
                    "id": "detail",
                    "tool": "academic_detail",
                    "operation": "detail",
                    "dependsOn": ["search"],
                    "inputBindings": [
                        {
                            "targetArg": "noticeId",
                            "sourceStepId": "search",
                            "sourcePath": "selectedNotice.id",
                        }
                    ],
                },
            ],
        }
    )
    router = LLMQuestionRouter(model, task_plan_model=model)
    request = TaskPlanGenerationRequest(
        question="장학 공지 자세히 보여줘",
        intentPlan={
            "intent": "notice_detail",
            "toolCandidates": ["academic_search", "academic_detail"],
            "source": "llm",
        },
    )

    decision = await router.task_plan(request)

    assert [step.id for step in decision.steps] == ["search", "detail"]
    assert decision.steps[1].depends_on == ["search"]
    assert decision.steps[1].input_bindings[0].source_step_id == "search"
    assert "TaskPlan" in str(model.messages[0].content)


@pytest.mark.asyncio
async def test_router_task_plan_repair_uses_current_plan_feedback():
    model = FakeTaskModel(
        {
            "goal": "notice_detail",
            "summary": "binding을 보완한 상세 조회",
            "confidence": 0.8,
            "steps": [
                {
                    "id": "detail",
                    "tool": "academic_detail",
                    "operation": "detail",
                    "args": {"noticeId": "notice-1"},
                }
            ],
        }
    )
    router = LLMQuestionRouter(model, task_plan_model=model)
    request = TaskPlanGenerationRequest(
        question="공지 상세 보여줘",
        intentPlan=IntentPlan(
            intent="notice_detail",
            toolCandidates=["academic_detail"],
            slots={"noticeId": "notice-1"},
            source="llm",
        ),
        currentPlan={
            "goal": "notice_detail",
            "summary": "old",
            "steps": [],
            "confidence": 0.5,
            "source": "llm",
        },
        feedback=["필요한 binding을 확인하세요."],
    )

    decision = await router.task_plan(request)

    assert decision.steps[0].args["noticeId"] == "notice-1"
    assert "필요한 binding" in str(model.messages[1].content)


def test_task_planner_rechecks_all_tools_instead_of_following_route_candidates():
    request = TaskPlanGenerationRequest(
        question="공지 내용을 확인하고 마감 전 Todo를 빈 시간에 배치해줘",
        intentPlan={
            "intent": "composite_read",
            "toolCandidates": ["academic_search"],
            "source": "llm",
        },
    )

    prompt = _task_planner_system_message(request)

    assert "toolCandidates는 참고값" in prompt
    assert "원문 질문을 기준으로 필요한 도구를 다시 선택" in prompt
    assert "복합 목표를 단계별 결과로 분해" in prompt


def test_task_planner_prompt_shows_multi_domain_dependency_recipe():
    request = TaskPlanGenerationRequest(
        question="공지 내용을 확인하고 마감 전 Todo를 빈 시간에 배치해줘",
        intentPlan={
            "intent": "composite_read",
            "toolCandidates": ["academic_search"],
            "source": "llm",
        },
    )

    prompt = _task_planner_system_message(request)

    assert "academic_search → academic_detail → planner_query → schedule_analysis → todo_mutation → schedule_mutation" in prompt
    assert "selectedNotice.id" in prompt
    assert "todo.id" in prompt
    assert "requiresApproval=true" in prompt


def test_task_planner_prompt_matches_typed_step_contract():
    request = TaskPlanGenerationRequest(
        question="장학 공지 자세히 보여줘",
        intentPlan={
            "intent": "notice_detail",
            "toolCandidates": ["academic_search", "academic_detail"],
            "source": "llm",
        },
    )

    prompt = _task_planner_system_message(request)

    assert '"kind":"academic_search"' in prompt
    assert '"tool":"' not in prompt
    assert '"operation":"' not in prompt
    assert '"outputKeys":' not in prompt


@pytest.mark.asyncio
async def test_router_observer_reads_results_and_returns_pending_step_patch() -> None:
    model = FakeTaskModel({
        "status": "continue",
        "facts": {"noticeDeadline": "2026-09-30"},
        "stepPatches": [{"stepId": "create", "args": {"dueDate": "2026-09-30"}}],
        "reason": "공지 본문에서 마감일 확인",
    })
    router = LLMQuestionRouter(model, observation_model=model)
    request = PlanObservationRequest(
        question="공지 마감일로 Todo 만들어줘",
        currentPlan={
            "goal": "todo_create",
            "summary": "공지 확인 후 생성",
            "confidence": 0.9,
            "source": "llm",
            "steps": [
                {"id": "detail", "tool": "academic_detail", "operation": "detail",
                 "args": {"noticeId": "n1"}, "outputKeys": ["notice.content"]},
                {"id": "create", "tool": "todo_mutation", "operation": "create",
                 "args": {"title": "교육 이수"}, "dependsOn": ["detail"],
                 "deferredArgs": ["dueDate"], "requiresApproval": True},
            ],
        },
        stepStatuses={"detail": "succeeded", "create": "pending"},
        stepResults={"detail": {"notice": {"content": "이수 기한은 2026년 9월 30일"}}},
    )

    decision = await router.observe(request)

    assert decision.facts["noticeDeadline"] == "2026-09-30"
    assert decision.step_patches[0].args["dueDate"] == "2026-09-30"
    assert "도구 결과" in str(model.messages[0].content)


def test_observer_prompt_distinguishes_tool_derived_and_user_only_values() -> None:
    prompt = _observation_system_message()

    assert "조회 결과에서 알 수 있는 값" in prompt
    assert "사용자만 알 수 있는 값" in prompt
    assert "완료한 단계" in prompt


@pytest.mark.asyncio
async def test_router_recovers_empty_candidates_with_original_question_and_hitl_reply() -> None:
    model = FakeTaskModel({
        "intent": "todo_update",
        "toolCandidates": ["todo_resolve", "todo_mutation"],
        "operation": "update",
        "slots": {"targetQuery": "과제 복습", "title": "복습 제출"},
    })
    router = LLMQuestionRouter(model)
    request = CandidateRecoveryRequest(
        question="과제 복습 제목을 바꿔줘",
        intentPlan={
            "intent": "todo_update",
            "toolCandidates": [],
            "operation": "update",
            "slots": {},
            "source": "llm",
        },
        humanReply="과제 복습을 선택했어",
    )

    recovered = await router.recover_tool_candidates(request)

    assert recovered.tool_candidates == ["todo_resolve", "todo_mutation"]
    assert "과제 복습 제목을 바꿔줘" in str(model.messages[1].content)
    assert "과제 복습을 선택했어" in str(model.messages[1].content)
