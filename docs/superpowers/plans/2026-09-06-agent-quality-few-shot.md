# Agent 라우팅 품질·채팅방 개선 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** LLM few-shot 라우팅과 도구 의존성·결과 포맷·영구 채팅방 사이드바를 안정화한다.

**Architecture:** `router_impl.py`는 예시 기반 구조화 계획과 대화 문맥 압축을 담당하고, `crag.py`는 후보 도구를 고정 계약과 dependency graph로 검증한다. `graph_impl.py`는 wave 실행·HITL·후속 도구 결과를 유지하고 `formatters.py`는 결과 목록을 intent에 맞춰 노출한다. FastAPI의 SQLite chat store/API는 그대로 계정별 thread를 제공하고 React는 이를 왼쪽 베이지 사이드바 목록으로 표현한다.

**Tech Stack:** Python 3.13, FastAPI, LangGraph, LangChain `with_structured_output`, Pydantic, SQLite, React, TypeScript, Vitest.

**Spec:** `docs/superpowers/specs/2026-09-06-agent-quality-few-shot-design.md`

## Global Constraints

- 의도·필드 의미 판단은 LLM few-shot 결과를 우선하고 로컬 코드는 날짜 산술·형식·계약 검증만 수행한다.
- `todoQuery`는 제목·과목 단서만 허용하며 `시간표와`, `미배치`, 날짜·라우팅 문구는 제거한다.
- `academic_search`가 `academic_detail`보다 항상 먼저 실행되고, 후보 하나 자동 선택·여러 후보 HITL 선택을 유지한다.
- 읽기 도구는 planner snapshot을 공유하며 동일 도구를 한 요청에서 중복 호출하지 않는다.
- todo mutation은 `operation=create|update|delete`를 명시하고 누락 시 create로 추정하지 않는다.
- 채팅방은 계정별 독립 `threadId`와 human/ai/tool 메시지 영속성을 유지한다.
- 커밋 메시지는 Conventional Commit 접두사와 간결한 명사형 한국어를 사용한다.

### Task 1: 라우터 few-shot 계약과 출력 정규화

**Files:**
- Modify: `agent/src/serinder_agent/router_impl.py`
- Modify: `agent/src/serinder_agent/router.py`
- Modify: `agent/src/serinder_agent/models.py`
- Test: `agent/tests/test_router_few_shot.py`

**Interfaces:**
- Produces: `_router_system_message(now)`에 few-shot 입력/출력 예시, `LLMQuestionRouter.plan()`의 `IntentPlan` canonicalization.
- Consumes: `LLMRouteDecision`, `DateSpec`, existing history message conversion.

- [ ] **Step 1: Write failing tests** for prompt examples, explicit `operation`, `todoQuery=null` on composite, and DateSpec preservation.
- [ ] **Step 2: Run** `pytest tests/test_router_few_shot.py -q` and confirm the new assertions fail.
- [ ] **Step 3: Add** compact positive/negative examples to the system prompt and normalize aliases (`query`, `noticeQuery`, `todoQuery`, `operation`) without re-parsing semantic titles.
- [ ] **Step 4: Run** the focused tests and the existing router/date tests; confirm all pass.
- [ ] **Step 5: Commit** `feat: Agent few-shot 라우팅 안정화`.

### Task 2: Tool-CRAG dependency and deduplication

**Files:**
- Modify: `agent/src/serinder_agent/crag.py`
- Modify: `agent/src/serinder_agent/contracts.py`
- Modify: `agent/src/serinder_agent/graph_impl.py`
- Test: `agent/tests/test_crag_quality.py`

**Interfaces:**
- Produces: deterministic `select_tools()` plans with deduped calls, search→detail dependency, and intent-aware todo operation.
- Consumes: `IntentPlan`, `ToolCallSpec`, `TOOL_CONTRACTS`.

- [ ] **Step 1: Write failing tests** for planner/deadline dedupe, notice search/detail ordering, and delete-without-operation clarification.
- [ ] **Step 2: Run** `pytest tests/test_crag_quality.py -q` and confirm failure.
- [ ] **Step 3: Implement** dependency expansion and candidate normalization while preserving missing-field HITL instead of defaulting mutation to create.
- [ ] **Step 4: Run** focused CRAG and existing graph tests; confirm pass.
- [ ] **Step 5: Commit** `fix: Tool-CRAG 의존성 중복 정리`.

### Task 3: Read result lists and evidence-safe formatting

**Files:**
- Modify: `agent/src/serinder_agent/formatters.py`
- Modify: `agent/src/serinder_agent/graph_impl.py`
- Modify: `frontend/src/agent/LangGraphAgentChat.tsx`
- Modify: `frontend/src/api/agent.ts`
- Test: `agent/tests/test_formatters_quality.py`
- Test: `frontend/src/agent/LangGraphAgentChat.results.test.tsx`

**Interfaces:**
- Produces: deadline entries, conflict/free-slot entries, composite requested sections, and stable frontend data type guards.
- Consumes: `deadline_summary`, `schedule_analysis`, `planner_query`, `AgentResponse`.

- [ ] **Step 1: Write failing tests** for deadline item titles/dates, analysis lists, and no unrelated notice section in planner-only responses.
- [ ] **Step 2: Run** focused Python/TypeScript tests and confirm failure.
- [ ] **Step 3: Implement** response data/metadata mapping and React result sections without changing existing API envelope names.
- [ ] **Step 4: Run** focused and full tests; confirm pass.
- [ ] **Step 5: Commit** `feat: Agent 조회 결과 목록 표시`.

### Task 4: HITL and mutation normalization

**Files:**
- Modify: `agent/src/serinder_agent/graph_impl.py`
- Modify: `agent/src/serinder_agent/router_impl.py`
- Modify: `agent/src/serinder_agent/formatters.py`
- Test: `agent/tests/test_hitl_quality.py`

**Interfaces:**
- Produces: search→candidate→detail HITL flow, selected Todo mutation flow, LLM-first HITL reinterpretation with minimal fallback, and normalized create title/date.
- Consumes: `HITLReinterpretRequest`, `PendingAction`, `DateSpec`, `ToolPlan`.

- [ ] **Step 1: Write failing tests** for one/multiple notice candidates, natural-language date HITL, and create title/date consistency.
- [ ] **Step 2: Run** focused tests and confirm failure.
- [ ] **Step 3: Implement** only missing flow transitions and remove parser semantic overrides; preserve local ISO arithmetic guardrails.
- [ ] **Step 4: Run** all Agent tests; confirm pass.
- [ ] **Step 5: Commit** `fix: Agent HITL 흐름 정합성 개선`.

### Task 5: Chat room sidebar UI

**Files:**
- Modify: `frontend/src/agent/LangGraphAgentChat.tsx`
- Modify: `frontend/src/styles/app.css`
- Modify: `frontend/src/api/agent.ts`
- Test: `frontend/src/agent/LangGraphAgentChat.threads.test.tsx`
- Test: `frontend/src/api/agent.threads.test.ts`

**Interfaces:**
- Produces: `AgentThreadSidebar` with create/select/rename/delete actions and current-thread state.
- Consumes: existing `listAgentThreads`, `createAgentThread`, `getAgentThreadMessages`, plus new rename/delete API helpers.

- [ ] **Step 1: Write failing tests** for sidebar rendering, selection, and menu actions.
- [ ] **Step 2: Run** focused Vitest and confirm failure.
- [ ] **Step 3: Add** API helpers and replace the select toolbar with a left beige thread list; keep composer and message rendering unchanged.
- [ ] **Step 4: Run** frontend tests and production build; confirm pass.
- [ ] **Step 5: Commit** `feat: Agent 채팅방 사이드바 관리`.

### Task 6: Trace documentation and graph visualization

**Files:**
- Modify: `agent/scripts/render_graph.py`
- Modify: `agent/README.md`
- Create: `agent/AGENT_IMPLEMENTATION_GUIDE.md` (already present; update sections)
- Create: `agent/docs/agent-flow.md`
- Create: `agent/docs/agent-flow.mmd`
- Test: `agent/tests/test_graph_visualization.py`

**Interfaces:**
- Produces: current graph Mermaid source, rendered artifact command, tool/field workflow documentation, and stage-level log examples.
- Consumes: `build_graph()` node/edge declarations and `TOOL_CONTRACTS`.

- [ ] **Step 1: Write failing test** that Mermaid source names few-shot extract, CRAG, planner, notice chain, HITL, mutation, verification, and formatting nodes.
- [ ] **Step 2: Run** focused test and confirm failure.
- [ ] **Step 3: Update** renderer/docs and add file-by-file one-line change summary.
- [ ] **Step 4: Run** graph renderer and documentation checks.
- [ ] **Step 5: Commit** `docs: Agent 흐름·도구 설명 정리`.

### Task 7: Integrated verification and main merge

**Files:**
- Test: all `agent/tests` and `frontend` Vitest/build commands.

- [ ] **Step 1: Run** `pytest -q` and record output.
- [ ] **Step 2: Run** `npm ci`, `npm test -- --run`, and `npm run build` in `frontend`.
- [ ] **Step 3: Run** representative API smoke tests with fake backend/router and graph render command.
- [ ] **Step 4: Review** diff for unrelated changes and verify logs contain question, candidates, filtered tools, dependencies, tool result summaries, and final status without cookies.
- [ ] **Step 5: Commit** any final test/docs changes using a concise Korean noun-ending message.
- [ ] **Step 6: Merge** `codex/agent-quality-few-shot` into local `main` after verification and report commit hashes.
