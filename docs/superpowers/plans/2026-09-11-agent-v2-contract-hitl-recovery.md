# Graph v2 계약·HITL·빈 후보 복구 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Graph v2의 TaskPlan을 도구별 Pydantic 계약으로 강화하고, Fixture E2E의 HITL 재계획 흐름과 빈 `toolCandidates` 복구를 실제 실행 경로와 일치시킨다.

**Architecture:** LLM은 `kind` discriminator를 가진 typed TaskPlan union만 생성한다. 도구 registry는 입력 모델·Result 모델·공개 output path를 소유하고, compiler와 validator가 이를 현재 Graph v2 Executor 경계로 변환·검증한다. Graph v2는 Judge ON/OFF와 관계없이 HITL 답변 후 Planner를 다시 호출하며, 빈 후보는 bounded recovery → CRAG → HITL/unsupported 순서로 처리한다.

**Tech Stack:** Python 3.13, Pydantic v2, LangChain `with_structured_output`, LangGraph `MessagesState`·`MemorySaver`, pytest, 기존 fixture E2E evaluator

**Spec:** `docs/superpowers/specs/2026-09-11-agent-v2-contract-hitl-recovery-design.md`

## Global Constraints

- Graph v2 관련 파일과 테스트만 수정하고 Graph v1의 라우팅·실행 계약은 변경하지 않는다.
- 현재 작업 트리의 기존 수정·미추적 파일은 사용자 작업이므로 reset, 덮어쓰기, 일괄 포맷, 삭제하지 않는다.
- main 병합과 push는 수행하지 않는다.
- 모든 공통 입력 모델은 `ConfigDict(extra="forbid")`를 사용한다.
- `output_keys`는 LLM 출력에서 받지 않고 도구 registry에서 파생한다.
- mutation은 typed operation과 승인 상태를 모두 통과하기 전 backend write를 호출하지 않는다.
- 공지 원문·Cookie·토큰은 로그·fixture 결과에 기록하지 않는다.
- behavior-bearing production code는 failing test를 먼저 실행한 뒤 작성한다.
- 기존 평가 JSON/Markdown은 덮어쓰지 않고 `/private/tmp` 아래 임시 출력으로 비교한다.
- 각 task의 staged diff에는 해당 task의 새 변경만 포함하고, 기존 미커밋 hunk는 stage하지 않는다.

---

### Task 1: Typed 입력·TaskPlan union·계약 registry

**Files:**

- Modify: `agent/src/serinder_agent/task_plan.py`
- Modify: `agent/src/serinder_agent/contracts.py`
- Test: `agent/tests/test_task_plan.py`
- Test: `agent/tests/test_contracts.py`

**Interfaces:**

- Produces `ContractInputModel`, 도구별 input 모델, `TaskPlanStep` discriminated union, `ToolContract.input_model`, `ToolContract.result_model`, `ToolContract.output_paths`.
- Produces `task_plan_step_adapter: TypeAdapter[TaskPlanStep]` and `compile_task_step(step: TaskPlanStep) -> TaskStep` for the current Executor boundary.
- Produces `compile_task_plan(decision: LLMTaskPlanDecision, source: Literal["llm", "llm_repair"]) -> TaskPlan` for Planner callers.
- Keeps `TaskPlan`, `TaskStep`, `StepInputBinding`, `StepExecutionResult` aliases/API available to current Graph v2 code until compiler migration is complete.

- [ ] **Step 1: 현재 계약과 실제 Tool 인자 테스트를 확인하고 failing test를 작성한다.**

```python
def test_todo_update_rejects_create_only_fields() -> None:
    with pytest.raises(ValidationError):
        task_plan_step_adapter.validate_python({
            "kind": "todo_update",
            "id": "update_todo",
            "args": {"title": "새 제목", "unknown": True},
        })


def test_schedule_resize_preserves_resize_semantics() -> None:
    step = task_plan_step_adapter.validate_python({
        "kind": "schedule_resize",
        "id": "resize_schedule",
        "args": {"todoId": "todo-review", "duration": 60},
    })
    assert step.kind == "schedule_resize"
    assert step.args.todo_id == "todo-review"
    assert step.args.duration == 60


def test_task_plan_step_discriminator_rejects_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        task_plan_step_adapter.validate_python({"kind": "todo_mutation", "id": "bad", "args": {}})
```

- [ ] **Step 2: typed step과 입력 계약이 없는 상태에서 테스트가 올바른 Pydantic validation failure를 내는지 확인한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_task_plan.py tests/test_contracts.py -q`

Expected: the new tests fail because `TaskPlanStep` is not a discriminated union and unknown input fields are not rejected; existing unrelated tests remain independently diagnosable.

- [ ] **Step 3: 공통 strict input base와 최소 도구별 input 모델을 구현한다.**

```python
class ContractInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class AcademicSearchInput(ContractInputModel):
    query: str = Field(min_length=1, max_length=200)
    course_id: str | None = Field(default=None, alias="courseId")
    top_k: int = Field(default=5, ge=1, le=20, alias="topK")


class TodoCreateInput(ContractInputModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: str | None = Field(default=None, alias="dueDate")
    ends_at: str | None = Field(default=None, alias="endsAt")
    all_day: bool | None = Field(default=None, alias="allDay")


class ScheduleResizeInput(ContractInputModel):
    todo_id: str = Field(min_length=1, alias="todoId")
    duration: int = Field(ge=30, le=1440, multiple_of=30)
```

Implement these strict models against the existing tool adapter argument names: `AcademicListInput`, `AcademicDetailInput`, `PlannerQueryInput`, `DeadlineSummaryInput`, `ScheduleAnalysisInput`, `TodoResolveInput`, `TodoUpdateInput`, `TodoDeleteInput`, `SchedulePlaceInput`, and `ScheduleMoveInput`. Keep `TodoCreateInput`, `TodoUpdateInput`, `TodoDeleteInput`, `SchedulePlaceInput`, `ScheduleMoveInput`, and `ScheduleResizeInput` as separate mutation kinds.

- [ ] **Step 4: `TaskPlanStep` union and registry metadata를 구현한다.**

```python
class AcademicSearchStep(BaseModel):
    kind: Literal["academic_search"]
    id: str = Field(min_length=1)
    args: AcademicSearchInput
    depends_on: list[str] = Field(default_factory=list, alias="dependsOn")
    input_bindings: list[StepInputBinding] = Field(default_factory=list, alias="inputBindings")
    requires_approval: Literal[False] = Field(default=False, alias="requiresApproval")

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


TaskPlanStep = Annotated[
    Union[
        AcademicSearchStep,
        AcademicDetailStep,
        TodoCreateStep,
        TodoUpdateStep,
        TodoDeleteStep,
        SchedulePlaceStep,
        ScheduleMoveStep,
        ScheduleResizeStep,
        AcademicListStep,
        PlannerQueryStep,
        DeadlineSummaryStep,
        ScheduleAnalysisStep,
        TodoResolveStep,
    ],
    Field(discriminator="kind"),
]

task_plan_step_adapter = TypeAdapter(TaskPlanStep)
```

Import `Annotated` and `Union` from `typing`, and `TypeAdapter` from `pydantic` for direct validation of the alias union.

Replace the LLM-facing `args: dict[str, Any]` with the union in `LLMTaskPlanDecision.steps`. Keep a separate compiled/internal `TaskStep` with `args` for the current Executor. Extend `ToolContract` with the typed input class, Result class, and explicit public output paths; derive `output_fields_by_operation` from that registry so callers do not maintain two lists.

- [ ] **Step 5: compiler serialization tests를 추가한다.**

```python
def test_compile_typed_step_derives_output_keys_from_registry() -> None:
    typed = task_plan_step_adapter.validate_python({
        "kind": "academic_search",
        "id": "search_notice",
        "args": {"query": "폭력예방교육"},
    })
    compiled = compile_task_step(typed)
    assert compiled.tool is ToolName.ACADEMIC_SEARCH
    assert compiled.operation is ToolOperation.SEARCH
    assert compiled.output_keys == ["candidates"]
```

- [ ] **Step 6: typed step compiler를 구현하고 focused tests를 통과시킨다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_task_plan.py tests/test_contracts.py -q`

Expected: PASS with no new warnings. Verify `model_dump(mode="json", by_alias=True)` retains the external camelCase aliases used by LangChain tools.

- [ ] **Step 7: task diff만 검토하고 staged 변경을 conventional commit으로 저장한다.**

Run: `git diff -- agent/src/serinder_agent/task_plan.py agent/src/serinder_agent/contracts.py agent/tests/test_task_plan.py agent/tests/test_contracts.py`

Stage only the new hunks with `git add -p`; commit message: `feat: Graph v2 도구별 계약 추가`.

### Task 2: Typed Result와 binding/plan validator 강화

**Files:**

- Modify: `agent/src/serinder_agent/contracts.py`
- Modify: `agent/src/serinder_agent/plan_validator.py`
- Modify: `agent/src/serinder_agent/step_executor.py`
- Test: `agent/tests/test_plan_validator.py`
- Test: `agent/tests/test_step_executor.py`

**Interfaces:**

- Consumes the typed input/step registry from Task 1.
- Produces `validate_result_payload(tool, operation, raw) -> dict[str, Any]`, `resolve_public_output_path(tool, operation, path)`, and validator issue codes for unknown result paths and target fields.

- [ ] **Step 1: binding and Result failure tests를 작성한다.**

```python
def test_validator_rejects_unknown_output_key_before_execution() -> None:
    plan = make_plan(step(
        kind="academic_search",
        id="search",
        args={"query": "폭력예방교육"},
        outputKeys=["missingTasks"],
    ))
    result = validate_task_plan(plan)
    assert result.status == "deny"
    assert any(issue.code == "unknown_output_key" for issue in result.issues)


def test_validator_rejects_unregistered_indexed_binding_path() -> None:
    plan = make_plan(
        search_step,
        detail_step(inputBindings=[{
            "targetArg": "noticeId",
            "sourceStepId": "search",
            "sourcePath": "deadlines[0].id",
        }]),
    )
    result = validate_task_plan(plan)
    assert result.status == "deny"
    assert any(issue.code == "unknown_output_binding" for issue in result.issues)


def test_runtime_result_is_validated_against_tool_result_model() -> None:
    with pytest.raises(ValidationError):
        validate_result_payload(
            ToolName.ACADEMIC_SEARCH,
            ToolOperation.SEARCH,
            {"missingTasks": ["x"]},
        )
```

- [ ] **Step 2: tests가 기존 느슨한 output/binding validator에 대해 red인지 확인한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_plan_validator.py::test_validator_rejects_unknown_output_key_before_execution tests/test_plan_validator.py::test_validator_rejects_unregistered_indexed_binding_path tests/test_step_executor.py::test_runtime_result_is_validated_against_tool_result_model -q`

Expected: FAIL because output paths are currently accepted from the generic dict/legacy contract.

- [ ] **Step 3: operation별 Result 모델과 public path registry를 구현한다.**

```python
class AcademicSearchResult(BaseModel):
    candidates: list[NoticeCandidate] = Field(default_factory=list)


class AcademicDetailResult(BaseModel):
    notice: NoticeResult


class TodoMutationResult(BaseModel):
    todo: TodoResult | None = None
    status: Literal["created", "updated", "deleted"]
```

Implement `PlannerQueryResult`, `DeadlineSummaryResult`, `ScheduleAnalysisResult`, `TodoResolveResult`, and `ScheduleMutationResult` with the real fixture/backend shapes. Register only paths needed by the Graph v2 chains: `candidates`, `selectedNotice.id`, `notice`, `notice.id`, `plannerData`, `scheduled`, `unplaced_todos`, `deadlines`, `conflicts`, `free_slots`, `selectedTodo.id`, `todo`, `todo.id`, `schedule`, `schedule.id`, and `status`. Do not register `missingTasks`, `comparison`, arbitrary indexed paths, or unowned fields.

- [ ] **Step 4: validator가 typed target input과 public source path를 검사하도록 구현한다.**

Implement `resolve_public_output_path()` with a registry lookup, not unrestricted dictionary traversal. Update `validate_task_plan()` to emit `binding_target_not_in_input` when `target_arg` is absent from the typed input model, and to use Result registry paths when checking `source_path`. Preserve `clarify` for missing user fields and `deny` for structural contract violations.

- [ ] **Step 5: Executor가 normalized raw output을 Result 검증 후 저장하도록 구현한다.**

```python
raw = await tool.ainvoke(args)
output = validate_result_payload(step.tool, step.operation, raw)
return StepExecutionResult(stepId=step.id, status="succeeded", output=output)
```

Result validation errors must return `status="failed"`, `errorCode="INVALID_TOOL_RESULT"`, and must not create `step_results` entries that downstream bindings can consume.

- [ ] **Step 6: focused validator, executor, and existing mutation tests를 통과시킨다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_plan_validator.py tests/test_step_executor.py tests/test_tools.py tests/test_mutation_tools.py -q`

Expected: PASS. Run the system-wide test check for callback/error surfaces touched by the Executor: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_graph_v2_execution.py tests/test_graph_v2_mutation.py tests/test_graph_v2_hitl.py -q`.

- [ ] **Step 7: task diff만 stage하고 commit한다.**

Commit message: `fix: Graph v2 결과 binding 검증 강화`.

### Task 3: LLM Planner typed output과 빈 후보 recovery

**Files:**

- Modify: `agent/src/serinder_agent/dynamic_planner.py`
- Modify: `agent/src/serinder_agent/router.py`
- Modify: `agent/src/serinder_agent/router_impl.py` only where the Graph v2 `task_plan` structured-output schema is configured
- Test: `agent/tests/test_dynamic_planner.py`
- Test: `agent/tests/test_router_task_plan.py`

**Interfaces:**

- Consumes `TaskPlanStep` union and Result registry from Tasks 1–2.
- Produces `recover_empty_tool_candidates(request) -> CandidateRecoveryResult` and uses `compile_task_plan()` before returning `TaskPlanningResult.plan`.

`CandidateRecoveryResult` has `status: Literal["recovered", "clarify", "unsupported", "exhausted"]`, `tool_candidates: list[ToolName]`, `missing_fields: list[str]`, `question: str | None`, `attempt: int`, and `fingerprint: str`.

- [ ] **Step 1: recovery and typed planner tests를 작성한다.**

```python
async def test_empty_candidates_for_todo_update_recovers_todo_resolve() -> None:
    router = EmptyCandidateRouter(intent="todo_update", recovery=["todo_resolve"])
    result = await DynamicTaskPlanner(router).create_plan(
        TaskPlanningRequest(question="과제 복습 일정 수정해줘", request_now=NOW)
    )
    assert result.status == "allow"
    assert result.candidate_validation.recovered is True
    assert result.intent_plan.tool_candidates == ["todo_resolve"]


async def test_empty_candidates_for_unsupported_intent_stays_unsupported() -> None:
    router = EmptyCandidateRouter(intent="unsupported", recovery=[])
    result = await DynamicTaskPlanner(router).create_plan(
        TaskPlanningRequest(question="택시를 불러줘", request_now=NOW)
    )
    assert result.status == "deny"


async def test_recovery_fingerprint_stops_repeated_hitl_prompt() -> None:
    router = RepeatingRecoveryRouter()
    result = await DynamicTaskPlanner(router).create_plan(
        TaskPlanningRequest(
            question="과제 복습 일정 수정해줘",
            conversation_history=["어느 과제인지 모르겠어요"],
            feedback=["todoId"],
            request_now=NOW,
        )
    )
    assert result.reason == "CANDIDATE_RECOVERY_EXHAUSTED"
    assert router.recovery_calls <= 2
```

- [ ] **Step 2: 새 테스트가 recovery API가 없는 현재 Planner에서 red인지 확인한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_dynamic_planner.py tests/test_router_task_plan.py -q`

Expected: FAIL at the missing recovery behavior or at the generic planner schema assertion.

- [ ] **Step 3: Graph v2 task-plan structured output을 union wrapper로 연결한다.**

Update the v2 router method to call `with_structured_output(LLMTaskPlanDecision, method="function_calling")` where `LLMTaskPlanDecision.steps` is the typed union. Keep the original question, conversation history, current plan, feedback, and any HITL reply in `TaskPlanGenerationRequest`; do not synthesize missing IDs or convert delete/update to create.

- [ ] **Step 4: bounded empty-candidate recovery를 구현한다.**

Add a v2-only recovery method with an explicit maximum of two attempts. The recovery prompt includes the original question, all conversation history, and previous HITL replies. Accept only candidates in the Graph v2 registry, run `validate_tool_candidates()` after recovery, and map `todo_update` to `todo_resolve` when the target is absent. Return a natural-language clarification with an example when a required field remains missing. Store a stable fingerprint of question + intent + missing fields + candidate set and stop when the same fingerprint repeats.

- [ ] **Step 5: recovery log fields와 tests를 구현한다.**

Log these fields without secrets: `agent-route stage=empty-candidates intent=...`, `agent-route stage=recover selected=...`, `agent-hitl stage=request missing=...`, `agent-plan stage=rebuild source=hitl`, and `agent-route stage=finish reason=...`. Add assertions that the original question and previous HITL reply reach the recovery double.

- [ ] **Step 6: planner/router focused tests를 통과시키고 기존 v2 planner tests를 함께 실행한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_dynamic_planner.py tests/test_dynamic_planner_llm.py tests/test_router_task_plan.py tests/test_plan_validator.py -q`

Expected: PASS with no Graph v1 test changes.

- [ ] **Step 7: task diff만 stage하고 commit한다.**

Commit message: `feat: Graph v2 빈 후보 복구 연동`.

### Task 4: Graph v2 HITL 재계획과 Judge ON/OFF 공통 흐름

**Files:**

- Modify: `agent/src/serinder_agent/graph_v2.py`
- Modify: `agent/src/serinder_agent/plan_observer.py` only for state-preserving replan metadata
- Test: `agent/tests/test_graph_v2_hitl.py`
- Test: `agent/tests/test_graph_v2_execution.py`
- Test: `agent/tests/test_graph_v2_mutation.py`

**Interfaces:**

- Consumes `DynamicTaskPlanner.create_plan()` and `repair_plan()` from Task 3.
- Produces a new `TaskPlan` after semantic/field/candidate HITL, preserves `question`, `changes`, `pending_action`, `conversation_history`, compatible completed read results, and exposes `planRebuilt`, `previousPlanId`, `judgeExecuted`, and `executionMode` in response metadata.

- [ ] **Step 1: existing Graph v2 HITL tests에 red assertions를 추가한다.**

```python
async def test_hitl_resume_rebuilds_plan_instead_of_reusing_plan_id() -> None:
    graph, router = graph_with_replanning_double()
    first = await invoke_until_interrupt(graph, "과제 복습을 옮겨줘")
    resumed = await resume(graph, first, "9월 12일 오전 10시")
    assert router.task_plan_calls == 2
    assert resumed.metadata["planRebuilt"] is True
    assert resumed.metadata["previousPlanId"] == first.metadata["planId"]
    assert resumed.metadata["taskPlan"]["planId"] != first.metadata["planId"]


@pytest.mark.parametrize("judge_enabled", [True, False])
async def test_judge_toggle_only_changes_judge_call(judge_enabled: bool) -> None:
    result = await run_hitl_case(judge_enabled=judge_enabled)
    assert result.metadata["taskPlanRebuiltCount"] == 1
    assert result.metadata["mutationCalls"] == ["schedule_move"]
```

- [ ] **Step 2: 현재 구현이 plan ID 재사용 또는 Judge OFF에서의 재계획 누락으로 red인지 확인한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_graph_v2_hitl.py::test_hitl_resume_rebuilds_plan_instead_of_reusing_plan_id tests/test_graph_v2_hitl.py::test_judge_toggle_only_changes_judge_call -q`

Expected: FAIL with the old plan ID, missing replan call, or missing metadata.

- [ ] **Step 3: HITL resume state를 보존하고 Planner를 다시 호출하도록 Graph nodes/routes를 조정한다.**

On resume, append the HITL answer to `conversation_history`, retain the original `question`, `changes`, `pending_action`, `step_results`, and `step_statuses`, then call `build_task_plan`. Use `current_plan` and completed results in the planning request. Reconcile old and new steps by stable step ID plus tool/operation; reuse only compatible succeeded read steps, reset changed/new steps to pending, and never reuse a succeeded mutation as an unapproved new action.

- [ ] **Step 4: Judge OFF route를 공통 Planner/Validator/Executor path로 통합한다.**

When no Judge model is configured or Judge is disabled, record `judgeExecuted=false` and continue from the same post-validation route used after an approval verdict. Do not bypass `build_task_plan`, `validate_task_plan`, or HITL on resume. When a Judge model is configured, record `judgeExecuted=true` only after `review_task_plan()` actually returns.

- [ ] **Step 5: mutation safety and loop-limit tests를 통과시킨다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_graph_v2_compile.py tests/test_graph_v2_execution.py tests/test_graph_v2_hitl.py tests/test_graph_v2_mutation.py -q`

Expected: PASS; approval-before-write and repeated HITL limit remain enforced.

- [ ] **Step 6: task diff만 stage하고 commit한다.**

Commit message: `fix: Graph v2 HITL 재계획 흐름 정렬`.

### Task 5: Fixture E2E ReplayRouter와 60-case 검증

**Files:**

- Modify: `agent/scripts/evaluate_llm_task_plan_e2e.py`
- Modify: `agent/scripts/evaluate_fixture_e2e.py` only for shared v2 result assertions if required
- Test: `agent/tests/test_llm_task_plan_evaluator.py`
- Test: `agent/tests/test_outcome_fixture.py`
- Test: `agent/tests/test_graph_v2_trace.py`

**Interfaces:**

- Consumes the real Graph v2 build/validate/HITL/Judge flow from Task 4.
- Produces replay metadata that distinguishes actual Judge execution from no-key fallback and records TaskPlan rebuilds, mutation calls, final status, and HITL repeat counts.

- [ ] **Step 1: ReplayRouter regression tests를 작성한다.**

```python
async def test_replay_router_does_not_reuse_initial_plan_after_hitl() -> None:
    router = ReplayRouter(initial_record, task_plan_sequence=[initial_plan, rebuilt_plan])
    first = await router.task_plan(initial_request)
    second = await router.task_plan(hitl_request)
    assert first.plan_id != second.plan_id
    assert router.task_plan_calls == 2
    assert second.steps != first.steps


def test_fixture_result_marks_judge_fallback_without_api_key() -> None:
    result = run_fixture_result(judge_mode="off", execution_mode="fallback")
    assert result["judgeExecuted"] is False
    assert result["executionMode"] == "fallback"
```

Add `run_fixture_result()` as a test-only helper that invokes the existing evaluator entry point with a small in-memory fixture and returns the redacted replay metadata; it does not add a production method.

- [ ] **Step 2: tests가 기존 ReplayRouter의 unconditional initial-plan return에 대해 red인지 확인한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_llm_task_plan_evaluator.py tests/test_outcome_fixture.py -q`

Expected: FAIL because every TaskPlan request currently receives the initial replay plan.

- [ ] **Step 3: ReplayRouter를 request-aware plan sequence/delegate로 구현한다.**

The first request may consume the stored initial plan. Subsequent requests must use the configured replan sequence or call the configured planner delegate with `TaskPlanGenerationRequest`; they cannot return the initial plan based only on a `current_plan` field. Preserve original question and HITL text in the request payload. If a runtime API key is absent, use the fixture fallback and set explicit result metadata/log fields rather than labeling it as an LLM Judge run.

- [ ] **Step 4: Judge ON/OFF and HITL assertions를 evaluator에 연결한다.**

Run the same case driver for both modes. The only expected Judge difference is the review call and its metadata. Assert that both modes rebuild the TaskPlan after HITL, preserve the pending state, call the final mutation at most once, and terminate repeated identical HITL prompts within the configured limit.

- [ ] **Step 5: fixture evaluator unit tests와 focused Graph tests를 통과시킨다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_llm_task_plan_evaluator.py tests/test_outcome_fixture.py tests/test_graph_v2_trace.py tests/test_graph_v2_hitl.py -q`

Expected: PASS.

- [ ] **Step 6: task diff만 stage하고 commit한다.**

Commit message: `test: Graph v2 Fixture HITL 평가 정렬`.

### Task 6: 전체 검증과 결과 보고

**Files:**

- Read/verify: all Graph v2 files changed in Tasks 1–5
- Write only temporary outputs: `/private/tmp/serinder-v2-contract-recovery-*.json`, `/private/tmp/serinder-v2-contract-recovery-*.md`

- [ ] **Step 1: Graph v2 전체 unit/integration test를 실행한다.**

Run:

```bash
cd agent
PYTHONPATH=src ./.venv/bin/pytest \
  tests/test_task_plan.py \
  tests/test_contracts.py \
  tests/test_plan_validator.py \
  tests/test_dynamic_planner.py \
  tests/test_dynamic_planner_llm.py \
  tests/test_step_executor.py \
  tests/test_graph_v2_compile.py \
  tests/test_graph_v2_execution.py \
  tests/test_graph_v2_hitl.py \
  tests/test_graph_v2_mutation.py \
  tests/test_llm_task_plan_evaluator.py \
  tests/test_outcome_fixture.py \
  tests/test_graph_v2_trace.py -q
```

Expected: exit code 0 and zero failures.

- [ ] **Step 2: Graph v1 regression tests를 실행해 범위 보존을 확인한다.**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest tests/test_router.py tests/test_graph.py tests/test_graph_mutation_chain.py tests/test_router_task_plan.py -q`

Expected: existing Graph v1 tests pass; any failure is investigated before claiming completion.

- [ ] **Step 3: 60개 fixture를 Judge ON/OFF로 fresh output에 실행한다.**

Run:

```bash
cd agent
PYTHONPATH=src ./.venv/bin/python scripts/evaluate_llm_task_plan_e2e.py \
  --mode replay \
  --version v2 \
  --judge both \
  --repeat 1 \
  --manifest evaluations/dynamic-challenge-60-cases.json \
  --hitl-replies evaluations/dynamic-challenge-60-hitl-replies.json \
  --plans-out /private/tmp/serinder-v2-contract-recovery-plans.json \
  --json-out /private/tmp/serinder-v2-contract-recovery-results.json \
  --markdown-out /private/tmp/serinder-v2-contract-recovery-report.md
```

Record total cases, pass rate, TaskPlan rebuild count, actual mutation calls, repeated HITL count, Judge calls, fallback executions, and unsupported outcomes. Do not edit existing `agent/evaluations/*` artifacts.

- [ ] **Step 4: diff and scope verification을 수행한다.**

Run:

```bash
git -c core.fsmonitor=false status --short
git diff --check
git diff --stat
```

Confirm only Graph v2 source/tests and the approved design/plan artifacts changed; do not include `.context`, generated evaluation files, or pre-existing user changes in the implementation summary.

- [ ] **Step 5: final report에 evidence를 기록한다.**

Report file-by-file changes, typed input/Result contract inventory, Judge ON/OFF comparison, empty-candidate recovery cases, 60-case before/after metrics, remaining failures, and follow-up criteria. State explicitly that main merge and push were not performed.
