import pytest

from serinder_agent.dynamic_planner import DynamicTaskPlanner, TaskPlanningRequest
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation


class NoticeRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            tool_candidates=["academic_search", "academic_detail"],
            slots={"query": "폭력예방교육", "needsDetail": True},
            source="llm",
        )


class CreateScheduleRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=["todo_mutation", "schedule_mutation"],
            operation=ToolOperation.CREATE,
            slots={
                "title": "회의 준비",
                "date": "2026-09-09",
                "start": "10:00",
                "duration": 60,
            },
            source="llm",
        )


class FailingRouter:
    async def plan(self, question, *, history=None, now=None):
        raise RuntimeError("provider unavailable")


class UpdateRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.TODO_UPDATE,
            tool_candidates=["todo_resolve", "todo_mutation"],
            operation=ToolOperation.UPDATE,
            slots={"targetQuery": "과제 복습", "title": "복습 제출"},
            source="llm",
        )


class RepairRouter:
    def __init__(self):
        self.calls = 0

    async def plan(self, question, *, history=None, now=None):
        self.calls += 1
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            tool_candidates=["academic_search", "academic_detail"],
            slots={"query": "폭력예방교육", "needsDetail": True},
            source="llm",
        )


class EmptyCandidateUpdateRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.TODO_UPDATE,
            tool_candidates=[],
            operation=ToolOperation.UPDATE,
            slots={"targetQuery": "과제 복습", "title": "복습 제출"},
            source="llm",
        )


class EmptyCandidateSearchRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_SEARCH,
            tool_candidates=[],
            slots={"query": "폭력예방교육"},
            source="llm",
        )


class EmptyCandidateRecoveryRouter(EmptyCandidateSearchRouter):
    def __init__(self):
        self.recovery_requests = []

    async def recover_tool_candidates(self, request):
        self.recovery_requests.append(request)
        return {"toolCandidates": ["academic_search"]}


@pytest.mark.asyncio
async def test_dynamic_planner_builds_notice_search_detail_dependency() -> None:
    planner = DynamicTaskPlanner(router=NoticeRouter())

    result = await planner.create_plan(
        TaskPlanningRequest(question="폭력예방교육 공지의 기한을 알려줘")
    )

    assert result.status == "allow"
    assert [step.id for step in result.plan.steps] == ["search_notice", "read_notice"]
    assert result.plan.steps[1].depends_on == ["search_notice"]
    assert result.plan.steps[1].input_bindings[0].target_arg == "noticeId"


@pytest.mark.asyncio
async def test_dynamic_planner_builds_create_then_place_dependency() -> None:
    planner = DynamicTaskPlanner(router=CreateScheduleRouter())

    result = await planner.create_plan(
        TaskPlanningRequest(question="내일 오전 10시에 회의 준비를 추가해줘")
    )

    assert result.status == "allow"
    assert [step.operation.value for step in result.plan.steps] == ["create", "place"]
    assert result.plan.steps[1].depends_on == ["create_todo"]
    assert result.plan.steps[1].input_bindings[0].source_path == "todo.id"
    assert all(step.requires_approval for step in result.plan.steps)


@pytest.mark.asyncio
async def test_dynamic_planner_does_not_fallback_to_v1_on_provider_failure() -> None:
    planner = DynamicTaskPlanner(router=FailingRouter())

    result = await planner.create_plan(TaskPlanningRequest(question="복합 일정 계획 세워줘"))

    assert result.status == "failed"
    assert result.plan is None
    assert result.used_v1_fallback is False


@pytest.mark.asyncio
async def test_dynamic_planner_binds_selected_todo_before_update() -> None:
    result = await DynamicTaskPlanner(router=UpdateRouter()).create_plan(
        TaskPlanningRequest(question="과제 복습 제목을 바꿔줘")
    )

    assert result.status == "allow"
    update = result.plan.steps[1]
    assert update.depends_on == ["resolve_todo"]
    assert update.input_bindings[0].source_path == "selectedTodo.id"


@pytest.mark.asyncio
async def test_dynamic_planner_repair_marks_plan_source() -> None:
    router = RepairRouter()
    planner = DynamicTaskPlanner(router=router)
    first = await planner.create_plan(TaskPlanningRequest(question="폭력예방교육 상세"))
    repaired = await planner.repair_plan(
        TaskPlanningRequest(question="폭력예방교육 상세"),
        first.plan,
        first.validation,
        ["검색 결과 의존성 확인"],
    )

    assert repaired.status == "allow"
    assert repaired.plan.source == "llm_repair"
    assert router.calls == 2


@pytest.mark.asyncio
async def test_dynamic_planner_recovers_empty_candidates_for_supported_update() -> None:
    result = await DynamicTaskPlanner(EmptyCandidateUpdateRouter()).create_plan(
        TaskPlanningRequest(question="과제 복습 제목을 바꿔줘")
    )

    assert result.status == "allow"
    assert [step.tool.value for step in result.plan.steps] == ["todo_resolve", "todo_mutation"]


@pytest.mark.asyncio
async def test_dynamic_planner_recovers_empty_candidates_with_router_hook() -> None:
    router = EmptyCandidateRecoveryRouter()
    result = await DynamicTaskPlanner(router).create_plan(
        TaskPlanningRequest(question="폭력예방교육 공지 검색")
    )

    assert result.status == "allow"
    assert [step.tool.value for step in result.plan.steps] == ["academic_search"]
    assert router.recovery_requests
    assert router.recovery_requests[0].question == "폭력예방교육 공지 검색"


@pytest.mark.asyncio
async def test_candidate_recovery_cannot_change_delete_into_create() -> None:
    class WrongSemanticRecoveryRouter:
        async def plan(self, question, *, history=None, now=None):
            return IntentPlan(
                intent=AgentIntent.TODO_DELETE,
                tool_candidates=[],
                operation=ToolOperation.DELETE,
                slots={"targetQuery": "과제 복습"},
                source="llm",
            )

        async def recover_tool_candidates(self, request):
            return {
                "intent": "todo_create",
                "toolCandidates": ["todo_mutation"],
                "operation": "create",
                "slots": {"title": "잘못된 생성"},
            }

    result = await DynamicTaskPlanner(WrongSemanticRecoveryRouter()).create_plan(
        TaskPlanningRequest(question="과제 복습 Todo를 삭제해줘")
    )

    assert result.status == "deny"
    assert result.intent_plan.intent is AgentIntent.TODO_DELETE
    assert [step.operation for step in result.plan.steps] == [ToolOperation.RESOLVE, ToolOperation.DELETE]
