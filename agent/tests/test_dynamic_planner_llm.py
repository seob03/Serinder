import pytest

from serinder_agent.dynamic_planner import DynamicTaskPlanner, TaskPlanningRequest
from serinder_agent.models import AgentIntent, IntentPlan
from serinder_agent.task_plan import LLMTaskPlanDecision, TaskPlanStepDecision


class LLMPlanningRouter:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            toolCandidates=["academic_search", "academic_detail"],
            slots={"query": "폭력예방교육", "needsDetail": True},
            source="llm",
        )

    async def task_plan(self, request):
        return LLMTaskPlanDecision(
            goal="notice_detail",
            summary="검색 후 상세 조회",
            confidence=0.95,
            steps=[
                TaskPlanStepDecision(
                    id="search",
                    tool="academic_search",
                    operation="search",
                    args={"query": "폭력예방교육"},
                    outputKeys=["notices", "selectedNotice.id"],
                ),
                TaskPlanStepDecision(
                    id="detail",
                    tool="academic_detail",
                    operation="detail",
                    dependsOn=["search"],
                    inputBindings=[
                        {
                            "targetArg": "noticeId",
                            "sourceStepId": "search",
                            "sourcePath": "selectedNotice.id",
                        }
                    ],
                    outputKeys=["notice", "notice.id", "notice.content"],
                ),
            ],
        )


class DirectDetailRouter(LLMPlanningRouter):
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            toolCandidates=["academic_detail"],
            slots={"noticeId": "notice-1"},
            source="llm",
        )

    async def task_plan(self, request):
        return LLMTaskPlanDecision(
            goal="notice_detail",
            summary="식별된 공지 상세 조회",
            confidence=0.9,
            steps=[
                TaskPlanStepDecision(
                    id="detail",
                    tool="academic_detail",
                    operation="detail",
                    args={"noticeId": "notice-1"},
                    outputKeys=["notice", "notice.id", "notice.content"],
                )
            ],
        )


@pytest.mark.asyncio
async def test_dynamic_planner_uses_llm_dependencies_as_is():
    result = await DynamicTaskPlanner(LLMPlanningRouter()).create_plan(
        TaskPlanningRequest(question="폭력예방교육 공지 상세")
    )

    assert result.status == "allow"
    assert [step.id for step in result.plan.steps] == ["search", "detail"]
    assert result.plan.steps[1].depends_on == ["search"]
    assert result.plan.steps[1].input_bindings[0].source_path == "selectedNotice.id"


@pytest.mark.asyncio
async def test_dynamic_planner_does_not_insert_search_for_direct_detail():
    result = await DynamicTaskPlanner(DirectDetailRouter()).create_plan(
        TaskPlanningRequest(question="공지 notice-1 상세")
    )

    assert result.status == "allow"
    assert [step.tool.value for step in result.plan.steps] == ["academic_detail"]


class MissingDependencyRouter(LLMPlanningRouter):
    async def task_plan(self, request):
        return LLMTaskPlanDecision(
            goal="notice_detail",
            summary="잘못된 단일 상세 조회",
            confidence=0.4,
            steps=[
                TaskPlanStepDecision(
                    id="detail",
                    tool="academic_detail",
                    operation="detail",
                    outputKeys=["notice.content"],
                )
            ],
        )


@pytest.mark.asyncio
async def test_dynamic_planner_reports_missing_dependency_input_without_inserting_it():
    result = await DynamicTaskPlanner(MissingDependencyRouter()).create_plan(
        TaskPlanningRequest(question="폭력예방교육 공지 상세")
    )

    assert result.status == "clarify"
    assert "detail.noticeId or externalId" in result.missing_fields
