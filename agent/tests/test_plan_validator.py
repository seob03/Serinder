import pytest
from pydantic import ValidationError

from serinder_agent.contracts import validate_result_payload
from serinder_agent.models import ToolName, ToolOperation
from serinder_agent.plan_validator import validate_task_plan
from serinder_agent.task_plan import StepInputBinding, TaskPlan, TaskStep


def _plan(*steps: TaskStep) -> TaskPlan:
    return TaskPlan(
        goal="검증 테스트",
        summary="검증",
        confidence=0.9,
        source="llm",
        steps=list(steps),
    )


def _step(step_id: str, tool: ToolName, operation: ToolOperation, **kwargs) -> TaskStep:
    return TaskStep(id=step_id, tool=tool, operation=operation, **kwargs)


def test_validator_rejects_mutation_without_approval() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "create_todo",
                ToolName.TODO_MUTATION,
                ToolOperation.CREATE,
                args={"title": "회의 준비"},
                requires_approval=False,
            )
        )
    )

    assert result.status == "deny"
    assert result.issues[0].code == "mutation_requires_approval"


def test_validator_rejects_unknown_dependency() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "detail",
                ToolName.ACADEMIC_DETAIL,
                ToolOperation.DETAIL,
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="noticeId",
                        sourceStepId="search",
                        sourcePath="selectedNotice.id",
                    )
                ],
            )
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "unknown_dependency" for issue in result.issues)


def test_validator_rejects_dependency_cycle() -> None:
    result = validate_task_plan(
        _plan(
            _step("a", ToolName.ACADEMIC_LIST, ToolOperation.LIST, depends_on=["b"]),
            _step("b", ToolName.ACADEMIC_LIST, ToolOperation.LIST, depends_on=["a"]),
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "dependency_cycle" for issue in result.issues)


def test_validator_accepts_search_detail_binding() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "search",
                ToolName.ACADEMIC_SEARCH,
                ToolOperation.SEARCH,
                args={"query": "폭력예방교육"},
                output_keys=["notices", "selectedNotice.id"],
            ),
            _step(
                "detail",
                ToolName.ACADEMIC_DETAIL,
                ToolOperation.DETAIL,
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="noticeId",
                        sourceStepId="search",
                        sourcePath="selectedNotice.id",
                    )
                ],
                output_keys=["notice"],
            ),
        )
    )

    assert result.status == "allow"
    assert result.issues == []


def test_validator_marks_missing_fields_as_clarify() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "search",
                ToolName.ACADEMIC_SEARCH,
                ToolOperation.SEARCH,
                args={},
            )
        )
    )

    assert result.status == "clarify"
    assert "search.query" in result.missing_fields


def test_validator_defers_dependency_derived_field_during_initial_validation() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "query",
                ToolName.PLANNER_QUERY,
                ToolOperation.QUERY,
                args={"from": "2026-09-07", "to": "2026-09-13"},
                output_keys=["plannerData"],
            ),
            _step(
                "place",
                ToolName.SCHEDULE_MUTATION,
                ToolOperation.PLACE,
                args={},
                depends_on=["query"],
                deferred_args=["todoId", "date", "start", "duration"],
                requires_approval=True,
            ),
        ),
        allow_deferred_inputs=True,
    )

    assert result.status == "allow"
    assert result.missing_fields == []


def test_validator_still_requires_root_deferred_field() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "place",
                ToolName.SCHEDULE_MUTATION,
                ToolOperation.PLACE,
                args={},
                deferred_args=["todoId", "date", "start", "duration"],
                requires_approval=True,
            )
        ),
        allow_deferred_inputs=True,
    )

    assert result.status == "clarify"
    assert "place.todoId" in result.missing_fields


def test_validator_treats_prompt_placeholder_as_missing() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "search",
                ToolName.ACADEMIC_SEARCH,
                ToolOperation.SEARCH,
                args={"query": "<검색어>"},
            )
        )
    )

    assert result.status == "clarify"
    assert "search.query" in result.missing_fields


def test_validator_rejects_unknown_declared_output_key() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "list",
                ToolName.ACADEMIC_LIST,
                ToolOperation.LIST,
                output_keys=["notices", "unknown.path"],
            )
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "unknown_output_key" for issue in result.issues)


def test_validator_requires_binding_source_to_declare_output_key() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "search",
                ToolName.ACADEMIC_SEARCH,
                ToolOperation.SEARCH,
                args={"query": "장학"},
                output_keys=["notices"],
            ),
            _step(
                "detail",
                ToolName.ACADEMIC_DETAIL,
                ToolOperation.DETAIL,
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="noticeId",
                        sourceStepId="search",
                        sourcePath="selectedNotice.id",
                    )
                ],
            ),
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "binding_output_not_declared" for issue in result.issues)


def test_validator_rejects_binding_target_not_in_typed_input() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "search",
                ToolName.ACADEMIC_SEARCH,
                ToolOperation.SEARCH,
                args={"query": "장학"},
                output_keys=["candidates", "selectedNotice.id"],
            ),
            _step(
                "detail",
                ToolName.ACADEMIC_DETAIL,
                ToolOperation.DETAIL,
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="missingNoticeId",
                        sourceStepId="search",
                        sourcePath="selectedNotice.id",
                    )
                ],
            ),
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "binding_target_not_in_input" for issue in result.issues)


def test_validator_rejects_unregistered_result_path() -> None:
    result = validate_task_plan(
        _plan(
            _step(
                "search",
                ToolName.ACADEMIC_SEARCH,
                ToolOperation.SEARCH,
                args={"query": "장학"},
                output_keys=["candidates"],
            ),
            _step(
                "detail",
                ToolName.ACADEMIC_DETAIL,
                ToolOperation.DETAIL,
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="noticeId",
                        sourceStepId="search",
                        sourcePath="deadlines[0].id",
                    )
                ],
            ),
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "unknown_output_binding" for issue in result.issues)


def test_invalid_result_payload_is_rejected_before_binding() -> None:
    with pytest.raises(ValidationError):
        validate_result_payload(
            ToolName.ACADEMIC_SEARCH,
            ToolOperation.SEARCH,
            {"missingTasks": ["x"]},
        )


def test_validator_denies_plan_that_exceeds_step_limit() -> None:
    result = validate_task_plan(
        _plan(
            *[
                _step(f"list_{index}", ToolName.ACADEMIC_LIST, ToolOperation.LIST)
                for index in range(13)
            ]
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "step_limit_exceeded" for issue in result.issues)


def test_validator_denies_plan_that_exceeds_dependency_limit() -> None:
    result = validate_task_plan(
        _plan(
            *[
                _step(f"list_{index}", ToolName.ACADEMIC_LIST, ToolOperation.LIST)
                for index in range(9)
            ],
            _step(
                "join",
                ToolName.ACADEMIC_LIST,
                ToolOperation.LIST,
                depends_on=[f"list_{index}" for index in range(9)],
            ),
        )
    )

    assert result.status == "deny"
    assert any(issue.code == "dependency_limit_exceeded" for issue in result.issues)
