import pytest
from pydantic import ValidationError

from serinder_agent.models import ToolName, ToolOperation
from serinder_agent.task_plan import (
    LLMTaskPlanDecision,
    StepInputBinding,
    TaskPlan,
    TaskPlanGenerationRequest,
    TaskStep,
    compile_task_plan,
    compile_task_step,
    task_plan_step_adapter,
)
from serinder_agent.plan_validator import validate_task_plan


def test_task_plan_serializes_dependency_and_binding() -> None:
    plan = TaskPlan(
        goal="공지를 확인해 Todo 생성",
        summary="공지 검색 뒤 상세 내용 기반 Todo 생성",
        confidence=0.92,
        source="llm",
        steps=[
            TaskStep(
                id="search_notice",
                tool=ToolName.ACADEMIC_SEARCH,
                operation=ToolOperation.SEARCH,
                args={"query": "폭력예방교육"},
                output_keys=["notices"],
                requires_approval=False,
            ),
            TaskStep(
                id="read_notice",
                tool=ToolName.ACADEMIC_DETAIL,
                operation=ToolOperation.DETAIL,
                depends_on=["search_notice"],
                input_bindings=[
                    StepInputBinding(
                        target_arg="noticeId",
                        source_step_id="search_notice",
                        source_path="selectedNotice.id",
                    )
                ],
                output_keys=["notice"],
                requires_approval=False,
            ),
        ],
    )

    dumped = plan.model_dump(mode="json")
    assert dumped["steps"][1]["depends_on"] == ["search_notice"]
    assert dumped["steps"][1]["input_bindings"][0]["target_arg"] == "noticeId"


def test_task_step_defaults_are_independent() -> None:
    first = TaskStep(
        id="first",
        tool=ToolName.ACADEMIC_LIST,
        operation=ToolOperation.LIST,
    )
    second = TaskStep(
        id="second",
        tool=ToolName.ACADEMIC_LIST,
        operation=ToolOperation.LIST,
    )

    first.args["marker"] = "one"
    assert second.args == {}
    assert first.depends_on == []
    assert second.depends_on == []


def test_llm_task_plan_decision_uses_typed_step_without_runtime_status() -> None:
    decision = LLMTaskPlanDecision.model_validate(
        {
            "goal": "notice_detail",
            "summary": "검색 후 상세 조회",
            "confidence": 0.9,
            "steps": [
                {
                    "kind": "academic_search",
                    "id": "search_notice",
                    "args": {"query": "폭력예방교육"},
                    "requiresApproval": False,
                }
            ],
        }
    )

    assert decision.steps[0].kind == "academic_search"
    assert "status" not in decision.steps[0].model_dump()
    assert "outputKeys" not in decision.steps[0].model_dump(by_alias=True)


def test_typed_task_plan_normalizes_legacy_runtime_fields() -> None:
    decision = LLMTaskPlanDecision.model_validate(
        {
            "goal": "notice_search",
            "summary": "공지 검색",
            "confidence": 0.8,
            "steps": [
                {
                    "kind": "academic_search",
                    "id": "search",
                    "tool": "academic_search",
                    "operation": "search",
                    "args": {"query": "장학"},
                    "outputKeys": ["candidates", "selectedNotice.id"],
                }
            ],
        }
    )

    dumped = decision.steps[0].model_dump(by_alias=True)
    assert dumped["kind"] == "academic_search"
    assert "tool" not in dumped
    assert "operation" not in dumped
    assert "outputKeys" not in dumped


@pytest.mark.parametrize(
    ("step", "missing_field"),
    [
        (
            {"kind": "academic_search", "id": "search", "args": {}},
            "search.query",
        ),
        (
            {
                "kind": "todo_create",
                "id": "create",
                "args": {},
                "requiresApproval": True,
            },
            "create.title",
        ),
    ],
)
def test_missing_typed_required_arg_reaches_hitl_validation(
    step: dict[str, object],
    missing_field: str,
) -> None:
    decision = LLMTaskPlanDecision.model_validate(
        {
            "goal": "clarify_required_input",
            "summary": "필수 입력 확인",
            "confidence": 0.7,
            "steps": [step],
        }
    )

    result = validate_task_plan(
        compile_task_plan(decision, source="llm"),
        allow_deferred_inputs=True,
    )

    assert result.status == "clarify"
    assert result.missing_fields == [missing_field]


def test_task_plan_generation_request_keeps_current_plan_and_feedback() -> None:
    request = TaskPlanGenerationRequest(
        question="현재 계획을 고쳐줘",
        intentPlan={
            "intent": "notice_detail",
            "toolCandidates": ["academic_search", "academic_detail"],
            "source": "llm",
        },
        currentPlan={
            "goal": "notice_detail",
            "summary": "old",
            "steps": [],
            "confidence": 0.5,
            "source": "llm",
        },
        feedback=["binding source가 없음"],
    )

    assert request.current_plan is not None
    assert request.feedback == ["binding source가 없음"]


def test_todo_update_rejects_unknown_input_fields() -> None:
    with pytest.raises(ValidationError):
        task_plan_step_adapter.validate_python(
            {
                "kind": "todo_update",
                "id": "update_todo",
                "args": {"title": "새 제목", "unknown": True},
            }
        )


def test_schedule_resize_preserves_resize_semantics() -> None:
    step = task_plan_step_adapter.validate_python(
        {
            "kind": "schedule_resize",
            "id": "resize_schedule",
            "args": {"todoId": "todo-review", "duration": 60},
        }
    )

    assert step.kind == "schedule_resize"
    assert step.args.todo_id == "todo-review"
    assert step.args.duration == 60


def test_task_plan_step_discriminator_rejects_shared_mutation_kind() -> None:
    with pytest.raises(ValidationError):
        task_plan_step_adapter.validate_python(
            {"kind": "todo_mutation", "id": "bad", "args": {}}
        )


def test_legacy_task_plan_rejects_unknown_output_key() -> None:
    with pytest.raises(ValidationError):
        LLMTaskPlanDecision.model_validate(
            {
                "goal": "notice_search",
                "summary": "공지 검색",
                "confidence": 0.8,
                "steps": [
                    {
                        "id": "search",
                        "tool": "academic_search",
                        "operation": "search",
                        "args": {"query": "장학"},
                        "outputKeys": ["missingTasks"],
                    }
                ],
            }
        )


def test_compile_typed_step_derives_output_keys_from_registry() -> None:
    typed = task_plan_step_adapter.validate_python(
        {
            "kind": "academic_search",
            "id": "search_notice",
            "args": {"query": "폭력예방교육"},
        }
    )

    compiled = compile_task_step(typed)

    assert compiled.tool is ToolName.ACADEMIC_SEARCH
    assert compiled.operation is ToolOperation.SEARCH
    assert compiled.output_keys == ["candidates", "selectedNotice.id"]
