# Graph v2 LLM TaskPlan 생성 전환 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Graph v2에서 LLM이 도구 실행 단계·의존성·결과 binding까지 직접 작성한 TaskPlan을 생성하고, 코드 검증 후 실행하도록 전환한다.

**Architecture:** 기존 Graph v1의 `IntentPlan → select_tools()` 고정 보정 경로는 그대로 둔다. Graph v2는 먼저 LLM IntentPlan을 받고, v2 전용 Tool-CRAG에서 후보 도구의 allowlist와 계약만 확인한 뒤, 별도 structured-output LLM이 `LLMTaskPlanDecision`을 반환한다. 코드 Validator는 계획을 수정하지 않고 DAG·계약·binding·승인만 검사하며, 실패 시 LLM TaskPlan을 한 번 재생성한다.

**Tech Stack:** Python 3.11+, Pydantic v2, LangChain `ChatOpenAI.with_structured_output`, LangGraph `StateGraph`/`MessagesState`, pytest/pytest-asyncio, 기존 in-memory fixture backend.

**Spec:** `docs/superpowers/specs/2026-09-08-agent-graph-v2-llm-task-planning-design.md`

## Global Constraints

- Graph v1의 라우팅·의존성·응답 계약은 변경하지 않는다.
- Graph v2 LLM 출력은 `LLMTaskPlanDecision`으로만 받으며 임의 Python/SQL 실행은 허용하지 않는다.
- Graph v2 Tool-CRAG는 후보 도구 allowlist·operation 계약만 검증하고 의존성·binding을 삽입하지 않는다.
- Code Validator는 누락 값을 추정하거나 operation을 바꾸지 않고 `allow`/`clarify`/`deny`만 반환한다.
- 변경 도구는 사용자 승인 전 실행하지 않는다.
- TaskPlan repair는 요청당 최대 1회로 제한한다.
- 기존 오프라인 fallback과 오래된 테스트용 router는 명시적인 호환 경로로만 유지하고 실제 LLM 경로와 구분해 로그에 남긴다.
- 비밀키·쿠키·원문 인증정보는 계획·로그·평가 JSON에 저장하지 않는다.

---

### Task 1: LLM TaskPlan 출력 계약 추가

**Files:**
- Modify: `agent/src/serinder_agent/task_plan.py`
- Test: `agent/tests/test_task_plan.py`

**Interfaces:**
- Produces `TaskPlanStepDecision`, `LLMTaskPlanDecision`, `TaskPlanGenerationRequest`.
- `TaskPlanStepDecision` fields: `id`, `tool`, `operation`, `args`, `depends_on`, `input_bindings`, `output_keys`, `requires_approval`.
- `LLMTaskPlanDecision` fields: `goal`, `summary`, `confidence`, `steps`.
- `TaskPlanGenerationRequest` fields: `question`, `intent_plan`, `conversation_history`, `request_now`, `current_plan`, `feedback`.

- [ ] **Step 1: Write the failing schema tests**

```python
def test_llm_task_plan_decision_has_no_runtime_status() -> None:
    decision = LLMTaskPlanDecision.model_validate({
        "goal": "notice_detail",
        "summary": "검색 후 상세 조회",
        "confidence": 0.9,
        "steps": [{
            "id": "search_notice",
            "tool": "academic_search",
            "operation": "search",
            "args": {"query": "폭력예방교육"},
            "outputKeys": ["selectedNotice.id"],
            "requiresApproval": False,
        }],
    })
    assert decision.steps[0].model_dump().get("status") is None


def test_task_plan_generation_request_keeps_current_plan_and_feedback() -> None:
    request = TaskPlanGenerationRequest(
        question="현재 계획을 고쳐줘",
        intentPlan={"intent": "notice_detail"},
        currentPlan={"goal": "notice_detail", "summary": "old", "steps": [], "confidence": 0.5, "source": "llm"},
        feedback=["binding source가 없음"],
    )
    assert request.current_plan is not None
    assert request.feedback == ["binding source가 없음"]
```

- [ ] **Step 2: Run the focused tests and verify the schema is missing**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_task_plan.py`

Expected: FAIL because the three LLM-generation models do not exist.

- [ ] **Step 3: Add the models without a runtime status field**

```python
class TaskPlanStepDecision(BaseModel):
    id: str
    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list, alias="dependsOn")
    input_bindings: list[StepInputBinding] = Field(default_factory=list, alias="inputBindings")
    output_keys: list[str] = Field(default_factory=list, alias="outputKeys")
    requires_approval: bool = Field(default=False, alias="requiresApproval")
    model_config = ConfigDict(populate_by_name=True)


class LLMTaskPlanDecision(BaseModel):
    goal: str
    summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    steps: list[TaskPlanStepDecision] = Field(default_factory=list)


class TaskPlanGenerationRequest(BaseModel):
    question: str
    intent_plan: IntentPlan = Field(alias="intentPlan")
    conversation_history: list[Any] = Field(default_factory=list, alias="conversationHistory")
    request_now: datetime | None = Field(default=None, alias="requestNow")
    current_plan: TaskPlan | None = Field(default=None, alias="currentPlan")
    feedback: list[str] = Field(default_factory=list)
    model_config = ConfigDict(populate_by_name=True)
```

Also export all three names from `__all__` and keep `TaskStep.status` only on the internal execution model.

- [ ] **Step 4: Run focused tests**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_task_plan.py`

Expected: PASS.

- [ ] **Step 5: Commit the isolated contract change**

```bash
git -c core.fsmonitor=false add agent/src/serinder_agent/task_plan.py agent/tests/test_task_plan.py
git -c core.fsmonitor=false commit -m "feat: LLM TaskPlan 출력 계약 추가"
```

### Task 2: v2 Tool-CRAG를 검증 전용 경계로 분리

**Files:**
- Modify: `agent/src/serinder_agent/crag.py`
- Test: `agent/tests/test_crag.py`
- Test: `agent/tests/test_crag_quality.py`

**Interfaces:**
- Produces `validate_tool_candidates(plan: IntentPlan) -> ToolCandidateValidation`.
- `ToolCandidateValidation` fields: `status`, `allowed_tools`, `rejected_tools`, `reason`.
- Existing `select_tools()` remains the Graph v1 compatibility path and keeps its dependency expansion unchanged.

- [ ] **Step 1: Write tests proving v2 validation does not add dependencies**

```python
def test_validate_tool_candidates_does_not_insert_notice_search() -> None:
    plan = IntentPlan(
        intent=AgentIntent.NOTICE_DETAIL,
        toolCandidates=["academic_detail"],
        slots={"noticeId": "n-1"},
        source="llm",
    )
    result = validate_tool_candidates(plan)
    assert result.status == "allow"
    assert result.allowed_tools == ["academic_detail"]


def test_validate_tool_candidates_rejects_unknown_tool() -> None:
    plan = IntentPlan(intent=AgentIntent.COMPOSITE_READ, toolCandidates=["made_up_tool"], source="llm")
    result = validate_tool_candidates(plan)
    assert result.status == "deny"
    assert result.rejected_tools == ["made_up_tool"]
```

- [ ] **Step 2: Run the focused CRAG tests and verify the new API is missing**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_crag.py tests/test_crag_quality.py`

Expected: FAIL because `validate_tool_candidates` and `ToolCandidateValidation` are missing.

- [ ] **Step 3: Implement allowlist-only candidate validation**

```python
class ToolCandidateValidation(BaseModel):
    status: Literal["allow", "clarify", "deny"]
    allowed_tools: list[str] = Field(default_factory=list, alias="allowedTools")
    rejected_tools: list[str] = Field(default_factory=list, alias="rejectedTools")
    reason: str | None = None
    model_config = ConfigDict(populate_by_name=True)


def validate_tool_candidates(plan: IntentPlan) -> ToolCandidateValidation:
    candidates = [str(item).strip() for item in plan.tool_candidates if str(item).strip()]
    allowed: list[str] = []
    rejected: list[str] = []
    for candidate in candidates:
        if candidate == "assessment_dates":
            rejected.append(candidate)
            continue
        try:
            ToolName(candidate)
        except ValueError:
            rejected.append(candidate)
            continue
        if candidate not in allowed:
            allowed.append(candidate)
    if rejected:
        return ToolCandidateValidation(status="deny", allowed_tools=allowed, rejected_tools=rejected, reason="허용되지 않은 도구 후보")
    if not allowed:
        return ToolCandidateValidation(status="deny", reason="LLM이 실행할 도구 후보를 제안하지 않았습니다.")
    return ToolCandidateValidation(status="allow", allowed_tools=allowed)
```

Do not call `_normalize_tool_candidates`, `_expand_read_dependencies`, `_spec_for_tool`, or `select_tools` from this function.

- [ ] **Step 4: Run focused tests and the unchanged v1 CRAG suite**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_crag.py tests/test_crag_quality.py`

Expected: PASS; existing `select_tools` dependency tests remain green.

- [ ] **Step 5: Commit the CRAG boundary change**

```bash
git -c core.fsmonitor=false add agent/src/serinder_agent/crag.py agent/tests/test_crag.py agent/tests/test_crag_quality.py
git -c core.fsmonitor=false commit -m "refactor: v2 Tool-CRAG 검증 경계 분리"
```

### Task 3: LLM router에 TaskPlan structured-output 단계 추가

**Files:**
- Modify: `agent/src/serinder_agent/router_impl.py`
- Modify: `agent/src/serinder_agent/router.py`
- Test: `agent/tests/test_router_task_plan.py` (create)

**Interfaces:**
- Add `LLMQuestionRouter.task_plan(request: TaskPlanGenerationRequest) -> LLMTaskPlanDecision`.
- Add `FallbackQuestionRouter.task_plan(request: TaskPlanGenerationRequest) -> LLMTaskPlanDecision` for explicit offline compatibility.
- Add `TASK_PLANNER_SYSTEM_PROMPT`, `TASK_PLANNER_FEW_SHOT_EXAMPLES`, and `_task_planner_system_message()`.
- `create_question_router()` creates a third structured runnable with `LLMTaskPlanDecision` and passes it as `task_plan_model`.

- [ ] **Step 1: Write fake-model tests for direct LLM TaskPlan generation**

```python
class FakeTaskModel:
    def __init__(self, value):
        self.value = value
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return self.value


@pytest.mark.asyncio
async def test_router_returns_llm_task_plan_without_code_dependency_insertion():
    model = FakeTaskModel({
        "goal": "notice_detail",
        "summary": "검색 결과를 상세 조회",
        "confidence": 0.91,
        "steps": [
            {"id": "search", "tool": "academic_search", "operation": "search", "args": {"query": "장학"}},
            {"id": "detail", "tool": "academic_detail", "operation": "detail", "dependsOn": ["search"],
             "inputBindings": [{"targetArg": "noticeId", "sourceStepId": "search", "sourcePath": "selectedNotice.id"}]},
        ],
    })
    router = LLMQuestionRouter(model, task_plan_model=model)
    decision = await router.task_plan(TaskPlanGenerationRequest(
        question="장학 공지 자세히 보여줘",
        intentPlan={"intent": "notice_detail", "toolCandidates": ["academic_search", "academic_detail"], "source": "llm"},
    ))
    assert decision.steps[1].depends_on == ["search"]
    assert decision.steps[1].input_bindings[0].source_step_id == "search"
    assert "TaskPlan" in str(model.messages[0].content)
```

- [ ] **Step 2: Run the router test and verify the new constructor/method are missing**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_router_task_plan.py`

Expected: FAIL because the task model and method are not wired.

- [ ] **Step 3: Add the TaskPlan prompt and model invocation**

The prompt must explicitly state:

- return only `goal`, `summary`, `confidence`, `steps`;
- choose only tools from the supplied catalog and use the exact operation enum;
- write every dependency and `inputBinding` yourself; never assume code will add one;
- use only contract output paths such as `selectedNotice.id`, `plannerData`, `selectedTodo.id`, `todo.id`;
- use `requiresApproval=true` on every mutation step;
- keep relative dates in the already-normalized IntentPlan slots/dateSpec;
- do not create `assessment_dates` or unsupported tools;
- an independent read branch may have no dependency and can run in parallel.

Include at least four few-shot examples: search→detail, planner→analysis, resolver→update, and create Todo→place schedule. Pass the original question, IntentPlan JSON, catalog, history, current plan, and feedback in a user message.

```python
async def task_plan(self, request: TaskPlanGenerationRequest) -> LLMTaskPlanDecision:
    model = self._task_plan_model
    if model is None:
        raise RuntimeError("task plan model is not configured")
    prompt = TASK_PLANNER_REPAIR_SYSTEM_PROMPT if request.current_plan else _task_planner_system_message(request)
    raw = await model.ainvoke([
        SystemMessage(content=prompt),
        HumanMessage(content=request.model_dump_json(by_alias=True, exclude_none=True)),
    ])
    parsed = raw if isinstance(raw, LLMTaskPlanDecision) else LLMTaskPlanDecision.model_validate(raw)
    logger.info("agent-task-plan stage=extract result=success steps=%s", [step.id for step in parsed.steps])
    return parsed
```

Do not catch provider errors here; let `DynamicTaskPlanner` return an explicit v2 planning error instead of silently invoking v1.

- [ ] **Step 4: Add offline fallback as an explicitly labeled compatibility path**

`FallbackQuestionRouter.task_plan()` may call the existing `select_tools()` and convert its calls to an `LLMTaskPlanDecision`, but log `source=fallback_compatibility`. This is not used when an LLM task model exists and must never be described as LLM-generated.

- [ ] **Step 5: Wire `create_question_router()`**

```python
task_plan_model = ChatOpenAI(**model_kwargs).with_structured_output(
    LLMTaskPlanDecision,
    method="function_calling",
)
return LLMQuestionRouter(
    model,
    reinterpret_model=reinterpret_model,
    judge_model=judge_model,
    task_plan_model=task_plan_model,
)
```

- [ ] **Step 6: Run router tests and existing router regressions**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_router_task_plan.py tests/test_router.py tests/test_router_few_shot.py tests/test_router_quality_regressions.py`

Expected: PASS.

- [ ] **Step 7: Commit the router TaskPlan generation**

```bash
git -c core.fsmonitor=false add agent/src/serinder_agent/router_impl.py agent/src/serinder_agent/router.py agent/tests/test_router_task_plan.py
git -c core.fsmonitor=false commit -m "feat: LLM TaskPlan 생성 라우터 추가"
```

### Task 4: DynamicTaskPlanner를 LLM 계획 중심으로 전환

**Files:**
- Modify: `agent/src/serinder_agent/dynamic_planner.py`
- Test: `agent/tests/test_dynamic_planner.py`
- Test: `agent/tests/test_dynamic_planner_llm.py` (create)

**Interfaces:**
- `DynamicPlannerRouter.task_plan(request: TaskPlanGenerationRequest) -> LLMTaskPlanDecision`.
- `TaskPlanningResult` gains `intent_plan` and `candidate_validation` fields for traceability.
- Add `_task_plan_from_llm_decision(intent_plan, decision, source) -> TaskPlan`.
- Keep `_task_plan_from_tool_plan()` only as a compatibility adapter for routers that do not expose `task_plan` or for `FallbackQuestionRouter`.

- [ ] **Step 1: Replace conversion-focused tests with a direct LLM decision double**

```python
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
                TaskPlanStepDecision(id="search", tool="academic_search", operation="search", args={"query": "폭력예방교육"}, outputKeys=["selectedNotice.id"]),
                TaskPlanStepDecision(id="detail", tool="academic_detail", operation="detail", dependsOn=["search"], inputBindings=[{"targetArg": "noticeId", "sourceStepId": "search", "sourcePath": "selectedNotice.id"}], outputKeys=["notice.content"]),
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
```

Add a test where the LLM emits only `academic_detail` and a supplied `noticeId`; assert v2 does not insert `academic_search`. Add a test where the LLM emits a missing dependency and assert `deny`/`repair` rather than an inserted dependency.

- [ ] **Step 2: Run the focused planner tests and verify they fail**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_dynamic_planner.py tests/test_dynamic_planner_llm.py`

Expected: FAIL because `create_plan()` still calls `select_tools()` and does not call `task_plan()`.

- [ ] **Step 3: Implement the LLM-first planning path**

```python
async def create_plan(self, request: TaskPlanningRequest) -> TaskPlanningResult:
    intent_plan = await self._intent_plan(request)
    candidate_validation = validate_tool_candidates(intent_plan)
    if candidate_validation.status != "allow":
        return TaskPlanningResult(
            status=candidate_validation.status,
            intent_plan=intent_plan,
            candidate_validation=candidate_validation,
            reason=candidate_validation.reason,
        )
    if callable(getattr(self.router, "task_plan", None)):
        decision = await self.router.task_plan(TaskPlanGenerationRequest(
            question=request.question,
            intentPlan=intent_plan,
            conversationHistory=request.conversation_history,
            requestNow=request.request_now,
            currentPlan=request.current_plan,
            feedback=request.feedback,
        ))
        plan = _task_plan_from_llm_decision(intent_plan, decision, source="llm")
    else:
        plan = _legacy_task_plan_for_compatibility(intent_plan, request)
    validation = validate_task_plan(plan)
    return TaskPlanningResult(
        status=validation.status,
        plan=plan,
        validation=validation,
        intent_plan=intent_plan,
        candidate_validation=candidate_validation,
        missing_fields=validation.missing_fields,
        reason=validation.issues[0].message if validation.issues else None,
    )
```

The actual LLM path must not call `select_tools()`. Catch intent or TaskPlan provider errors separately and return `PLANNER_ERROR` or `TASK_PLAN_ERROR` with `used_v1_fallback=False`.

- [ ] **Step 4: Implement repair through the same TaskPlan model**

`repair_plan()` creates a `TaskPlanGenerationRequest` with `currentPlan`, validator/Judge feedback, and the original IntentPlan, then calls `router.task_plan()` once. Convert the returned decision with `source="llm_repair"`, validate again, and never use `select_tools()` in this branch. If an old router has only `plan()`, use the compatibility adapter and mark the result `source="fallback"`.

- [ ] **Step 5: Add conversion with no semantic patching**

```python
def _task_plan_from_llm_decision(intent_plan, decision, *, source):
    return TaskPlan(
        goal=decision.goal or intent_plan.intent.value,
        summary=decision.summary,
        confidence=decision.confidence,
        source=source,
        steps=[TaskStep(**step.model_dump(by_alias=True), status=StepStatus.PENDING) for step in decision.steps],
    )
```

Do not add dependencies, output paths, IDs, approval flags, or args in this function. The Validator must report those omissions.

- [ ] **Step 6: Run planner and graph-v2 unit tests**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_dynamic_planner.py tests/test_dynamic_planner_llm.py tests/test_graph_v2_execution.py tests/test_graph_v2_hitl.py tests/test_graph_v2_mutation.py tests/test_graph_v2_compile.py`

Expected: PASS, including old router doubles through the explicit compatibility adapter.

- [ ] **Step 7: Commit the planner transition**

```bash
git -c core.fsmonitor=false add agent/src/serinder_agent/dynamic_planner.py agent/tests/test_dynamic_planner.py agent/tests/test_dynamic_planner_llm.py
git -c core.fsmonitor=false commit -m "feat: Graph v2 LLM TaskPlan 실행 전환"
```

### Task 5: Validator limits and Graph v2 trace integration

**Files:**
- Modify: `agent/src/serinder_agent/plan_validator.py`
- Modify: `agent/src/serinder_agent/graph_v2.py`
- Test: `agent/tests/test_plan_validator.py`
- Test: `agent/tests/test_graph_v2_trace.py` (create)

**Interfaces:**
- Validator retains `validate_task_plan(plan) -> PlanValidationResult` and adds deterministic limits `MAX_TASK_STEPS=12`, `MAX_INPUT_BINDINGS=24`, `MAX_DEPENDENCIES_PER_STEP=8`.
- Graph v2 state gains `intent_plan` and `candidate_validation` payloads.
- Final response metadata includes `intentPlan`, `candidateValidation`, complete `taskPlan`, validator issues, Judge decision, and step trace.

- [ ] **Step 1: Write failing limit and trace tests**

```python
def test_validator_denies_plan_that_exceeds_step_limit():
    plan = _valid_plan_with_n_steps(13)
    result = validate_task_plan(plan)
    assert result.status == "deny"
    assert any(issue.code == "step_limit_exceeded" for issue in result.issues)


@pytest.mark.asyncio
async def test_graph_v2_response_contains_intent_and_llm_task_plan():
    response = await run_agent_v2(
        "폭력예방교육 공지 상세 보여줘",
        "fixture-session",
        FixtureBackendClient(),
        router=LLMPlanningRouter(),
        checkpointer=MemorySaver(),
        thread_id="trace-test",
    )
    assert response.metadata["intentPlan"]["intent"] == "notice_detail"
    assert response.metadata["taskPlan"]["steps"]
```

- [ ] **Step 2: Run focused tests and verify they fail**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_plan_validator.py tests/test_graph_v2_trace.py`

Expected: FAIL because limits and trace fields are not implemented.

- [ ] **Step 3: Add deterministic structural limits**

Count all steps, each step’s dependencies, and all bindings before normal contract checks. Add `PlanValidationIssue` errors with codes `step_limit_exceeded`, `dependency_limit_exceeded`, and `binding_limit_exceeded`. Do not truncate the plan or remove offending entries.

- [ ] **Step 4: Save IntentPlan and candidate validation in Graph v2 state**

`build_task_plan()` stores the serialized `result.intent_plan` and `result.candidate_validation`, while `repair_task_plan_node()` replaces the plan and keeps the latest intent trace. Log:

```text
agent-plan stage=intent source=llm intent=... candidates=...
agent-crag-v2 stage=validate status=allow candidates=... rejected=...
agent-task-plan stage=extract planId=... steps=...
```

- [ ] **Step 5: Include the complete trace in `format_plan_result_node()`**

Add `intentPlan`, `candidateValidation`, and `taskPlan` to `AgentResponse.metadata` while preserving existing `planSteps`, `stepResults`, and `stepErrors` keys for clients.

- [ ] **Step 6: Run the focused and full existing suite**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_plan_validator.py tests/test_graph_v2_trace.py tests/test_graph_v2_*.py`

Expected: PASS.

- [ ] **Step 7: Commit validation and trace integration**

```bash
git -c core.fsmonitor=false add agent/src/serinder_agent/plan_validator.py agent/src/serinder_agent/graph_v2.py agent/tests/test_plan_validator.py agent/tests/test_graph_v2_trace.py
git -c core.fsmonitor=false commit -m "feat: Graph v2 계획 검증 로그 확장"
```

### Task 6: Actual-LLM dynamic E2E evaluator and replay artifacts

**Files:**
- Create: `agent/scripts/evaluate_llm_task_plan_e2e.py`
- Modify: `agent/evaluations/dynamic-challenge-60-cases.json` only if schema metadata is needed (do not change question semantics)
- Create: `agent/evaluations/llm-task-plan-e2e-results.json` (generated)
- Create: `agent/evaluations/llm-task-plan-e2e-report.md` (generated)
- Test: `agent/tests/test_llm_task_plan_evaluator.py` (create)

**Interfaces:**
- CLI flags: `--manifest`, `--mode {generate,replay,both}`, `--version {v1,v2,both}`, `--repeat`, `--json-out`, `--markdown-out`, `--limit`.
- `generate` calls the configured `gpt-5.6-luna` router once per case, saves raw IntentPlan and TaskPlan decision JSON, and never saves cookies.
- `replay` runs the saved plan against the same fixture backend for deterministic v1/v2 execution comparison.
- Scoring reports separately: IntentPlan validity, TaskPlan structural validity, expected dependency/binding coverage, v1 execution success, v2 execution success, and final postcondition success.

- [ ] **Step 1: Write evaluator unit tests with a fake router and fixture**

```python
def test_score_task_plan_checks_expected_edges_without_reordering():
    case = {"requiredSteps": [{"tool": "academic_search", "operation": "search"}, {"tool": "academic_detail", "operation": "detail"}], "requiredBindings": [{"sourceStep": "search", "sourcePath": "selectedNotice.id", "targetArg": "noticeId"}]}
    plan = TaskPlan(
        goal="notice_detail",
        summary="검색 후 상세 조회",
        confidence=0.9,
        source="llm",
        steps=[
            TaskStep(
                id="search",
                tool="academic_search",
                operation="search",
                args={"query": "장학"},
                output_keys=["selectedNotice.id"],
            ),
            TaskStep(
                id="detail",
                tool="academic_detail",
                operation="detail",
                depends_on=["search"],
                input_bindings=[
                    StepInputBinding(
                        targetArg="noticeId",
                        sourceStepId="search",
                        sourcePath="selectedNotice.id",
                    )
                ],
            ),
        ],
    )
    score = score_task_plan(case, plan)
    assert score["missingBindings"] == []


def test_evaluator_redacts_cookie_from_trace():
    payload = redact_trace({"cookie": "secret", "question": "공지"})
    assert "secret" not in json.dumps(payload)
```

- [ ] **Step 2: Run evaluator unit tests and verify they fail**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q tests/test_llm_task_plan_evaluator.py`

Expected: FAIL because the evaluator module is missing.

- [ ] **Step 3: Implement one-pass LLM generation and raw plan persistence**

For each case, call the route LLM to obtain IntentPlan, then call the TaskPlan LLM with the same IntentPlan and original question. Persist:

```json
{
  "caseId": "DC01",
  "question": "장학 공지 자세히 보여줘",
  "intentPlan": {"intent": "notice_detail", "toolCandidates": ["academic_search", "academic_detail"]},
  "taskPlanDecision": {"goal": "notice_detail", "steps": [{"id": "search", "tool": "academic_search", "operation": "search"}]},
  "source": "llm",
  "model": "gpt-5.6-luna"
}
```

Do not run Java writes during generation. Use a stable reference time and the existing fixture backend for replay.

- [ ] **Step 4: Implement v1/v2 replay using the same generated IntentPlan**

Create replay router doubles that return the saved IntentPlan and, for v2, the saved TaskPlan decision. v1 uses its existing fixed `select_tools` path; v2 uses the new LLM TaskPlan path without ScenarioRouter. Drive HITL selection and approval using each case’s existing `hitlReplies` and record every transcript turn.

- [ ] **Step 5: Implement scoring and Markdown report**

Report a row per case and aggregates for:

- IntentPlan tool/operation validity;
- TaskPlan step completeness;
- dependency and binding correctness;
- v1 final postcondition;
- v2 final postcondition;
- failure reason category and raw plan excerpt.

Clearly label fixture replay versus live Java/eCampus execution, and distinguish plan-generation failures from backend/postcondition failures.

- [ ] **Step 6: Run a 3-case smoke test**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/python scripts/evaluate_llm_task_plan_e2e.py --manifest evaluations/dynamic-challenge-60-cases.json --mode both --version both --limit 3 --repeat 1 --json-out evaluations/llm-task-plan-e2e-smoke.json --markdown-out evaluations/llm-task-plan-e2e-smoke.md`

Expected: the command completes, JSON contains raw IntentPlan/TaskPlan traces, and no cookie appears in output.

- [ ] **Step 7: Run the full 60-case experiment and repeat once**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/python scripts/evaluate_llm_task_plan_e2e.py --manifest evaluations/dynamic-challenge-60-cases.json --mode both --version both --repeat 2 --json-out evaluations/llm-task-plan-e2e-results.json --markdown-out evaluations/llm-task-plan-e2e-report.md`

Expected: report includes v1/v2 comparison, LLM plan-generation metrics, and failure categories. If provider quota/network prevents completion, preserve the partial artifact and report the exact stage and error rather than substituting ScenarioRouter results.

- [ ] **Step 8: Run the full regression suite**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q`

Expected: all pre-existing tests and new evaluator tests pass.

- [ ] **Step 9: Commit evaluator and generated report**

```bash
git -c core.fsmonitor=false add agent/scripts/evaluate_llm_task_plan_e2e.py agent/tests/test_llm_task_plan_evaluator.py agent/evaluations/llm-task-plan-e2e-results.json agent/evaluations/llm-task-plan-e2e-report.md
git -c core.fsmonitor=false commit -m "test: LLM TaskPlan 동적 E2E 평가 추가"
```

### Task 7: Documentation and graph visualization update

**Files:**
- Modify: `agent/docs/graph-v2.md`
- Modify: `agent/docs/agent-graph-v2.mmd`
- Create: `agent/docs/llm-task-plan-flow.md`

**Interfaces:**
- Documentation must explain the exact two-stage LLM flow, validation-only CRAG boundary, repair limit, HITL/approval behavior, fallback compatibility path, and evaluation commands.
- Mermaid graph must show `LLM IntentPlan → Tool-CRAG validation → LLM TaskPlan → Validator → optional Judge/repair → ready executor`.

- [ ] **Step 1: Write a documentation checklist test**

```python
def test_graph_v2_docs_mention_llm_task_plan_and_validation_only_crag():
    text = Path("agent/docs/llm-task-plan-flow.md").read_text()
    assert "LLM TaskPlan" in text
    assert "의존성을 자동 삽입하지" in text
    assert "evaluate_llm_task_plan_e2e.py" in text
```

- [ ] **Step 2: Update docs and Mermaid flow**

Use the implementation’s actual names and metadata keys. Include one request walkthrough for notice search→detail and one for Todo resolve→schedule mutation, marking every LLM, validator, HITL, and executor boundary.

- [ ] **Step 3: Run docs and full tests**

Run: `cd agent && PYTHONPATH=src ./.venv/bin/pytest -q`

Expected: PASS.

- [ ] **Step 4: Commit documentation**

```bash
git -c core.fsmonitor=false add agent/docs/graph-v2.md agent/docs/agent-graph-v2.mmd agent/docs/llm-task-plan-flow.md
git -c core.fsmonitor=false commit -m "docs: Graph v2 LLM 계획 흐름 정리"
```

## Self-Review Checklist

- [ ] Spec requirement 1 is covered by Tasks 1, 3, and 4: LLM generates a separate structured TaskPlan.
- [ ] Spec requirement 2 is covered by Task 1: dependencies, bindings, outputs, and approval are explicit fields.
- [ ] Spec requirement 3 is covered by Task 2: v2 CRAG validates but never injects dependencies; v1 `select_tools()` remains untouched.
- [ ] Spec requirement 4 is covered by Task 5: Validator only reports errors and enforces structural limits.
- [ ] Spec requirement 5 is covered by Task 4: one LLM TaskPlan repair with a hard graph counter.
- [ ] Spec requirement 6 is covered by Tasks 4 and 5: approval boundary and ready-step execution remain enforced.
- [ ] Spec requirement 7 is covered by Task 6: raw LLM plans are persisted and replayed for v1/v2 comparison.
- [ ] No task asks the implementer to infer unspecified behavior; all new functions, fields, limits, commands, and expected outcomes are named.
- [ ] Compatibility fallback is explicitly labeled and cannot be mistaken for successful LLM planning in logs or reports.
