import pytest

from serinder_agent.models import ToolName, ToolOperation
from serinder_agent.step_executor import (
    StepExecutor,
    bind_step_inputs,
    find_ready_steps,
    normalize_tool_result,
)
from serinder_agent.task_plan import StepInputBinding, StepStatus, TaskPlan, TaskStep


def _plan() -> TaskPlan:
    return TaskPlan(
        goal="생성 후 배치",
        summary="테스트",
        confidence=0.9,
        source="llm",
        steps=[
            TaskStep(
                id="create_todo",
                tool=ToolName.TODO_MUTATION,
                operation=ToolOperation.CREATE,
                args={"title": "회의"},
                requires_approval=True,
            ),
            TaskStep(
                id="place_schedule",
                tool=ToolName.SCHEDULE_MUTATION,
                operation=ToolOperation.PLACE,
                args={"date": "2026-09-09", "start": "10:00", "duration": 60},
                depends_on=["create_todo"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="todoId",
                        sourceStepId="create_todo",
                        sourcePath="todo.id",
                    )
                ],
                requires_approval=True,
            ),
        ],
    )


def test_find_ready_steps_requires_satisfied_dependencies() -> None:
    plan = _plan()

    ready = find_ready_steps(plan, {"create_todo": StepStatus.SUCCEEDED, "place_schedule": StepStatus.PENDING})

    assert [step.id for step in ready] == ["place_schedule"]


def test_bind_step_inputs_reads_nested_result_path() -> None:
    bound = bind_step_inputs(
        _plan().steps[1],
        {"create_todo": {"todo": {"id": "todo-1"}}},
    )

    assert bound.args["todoId"] == "todo-1"


def test_normalize_tool_result_exposes_standard_output_paths() -> None:
    output = normalize_tool_result(
        ToolName.ACADEMIC_SEARCH,
        ToolOperation.SEARCH,
        {"notices": [{"id": "notice-1", "title": "공지"}]},
    )

    assert output["selectedNotice"]["id"] == "notice-1"
    assert output["selectedNotice.id"] == "notice-1"


@pytest.mark.asyncio
async def test_step_executor_invokes_one_tool_and_normalizes_result() -> None:
    class FakeTool:
        async def ainvoke(self, args):
            assert args["query"] == "공지"
            return {"notices": [{"id": "notice-1"}]}

    class Tools:
        academic_search = FakeTool()

    executor = StepExecutor(Tools())
    result = await executor.execute_step(
        TaskStep(
            id="search",
            tool=ToolName.ACADEMIC_SEARCH,
            operation=ToolOperation.SEARCH,
            args={"query": "공지"},
        ),
        {},
    )

    assert result.status == "succeeded"
    assert result.output["selectedNotice.id"] == "notice-1"


@pytest.mark.asyncio
async def test_step_executor_rejects_uncontracted_tool_result() -> None:
    class FakeTool:
        async def ainvoke(self, args):
            return {"missingTasks": ["x"]}

    class Tools:
        academic_search = FakeTool()

    executor = StepExecutor(Tools())
    result = await executor.execute_step(
        TaskStep(
            id="search",
            tool=ToolName.ACADEMIC_SEARCH,
            operation=ToolOperation.SEARCH,
            args={"query": "공지"},
        ),
        {},
    )

    assert result.status == "failed"
    assert result.error_code == "INVALID_TOOL_RESULT"


@pytest.mark.asyncio
async def test_step_executor_rejects_invalid_typed_input_before_invocation() -> None:
    class FakeTool:
        called = False

        async def ainvoke(self, args):
            self.called = True
            return {"notices": []}

    tool = FakeTool()

    class Tools:
        academic_search = tool

    result = await StepExecutor(Tools()).execute_step(
        TaskStep(
            id="search",
            tool=ToolName.ACADEMIC_SEARCH,
            operation=ToolOperation.SEARCH,
            args={"query": 123},
        ),
        {},
    )

    assert result.status == "failed"
    assert result.error_code == "INVALID_TOOL_INPUT"
    assert tool.called is False
