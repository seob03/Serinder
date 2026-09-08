# Graph v2 LLM TaskPlan 생성 전환 설계

## 1. 문제 정의

현재 Graph v2의 `DynamicTaskPlanner`는 LLM이 `IntentPlan`만 만들고, `Tool-CRAG`와 `_task_plan_from_tool_plan()`이 도구 의존성과 실행 단계를 코드로 조립한다. 이 방식은 `academic_search → academic_detail`처럼 이미 알고 있는 조합에는 안정적이지만, 질문마다 달라지는 3~7단계의 순서·결과 전달·조건 분기를 LLM이 직접 설계하지 못한다.

이번 변경의 목적은 Graph v2를 **LLM이 실행 계획 자체를 생성하는 구조**로 전환하는 것이다. Graph v1은 기존 고정 흐름 회귀 기준으로 보존한다.

## 2. 목표

1. LLM이 `IntentPlan`과 별도로 구조화된 `TaskPlan`을 생성한다.
2. 각 TaskPlan 단계에 도구, operation, 인자, `dependsOn`, `inputBindings`, 출력 키, 승인 여부를 명시한다.
3. Tool-CRAG는 도구와 operation의 허용 여부·계약·안전성만 검증하고 의존성을 자동 삽입하지 않는다.
4. Code Validator는 계획을 임의로 보정하지 않고, 잘못된 계획을 거부하거나 재계획 피드백으로 변환한다.
5. Validator 또는 Judge 실패 시 LLM이 TaskPlan을 최대 1회 재생성한다.
6. 승인 전 변경 도구를 호출하지 않고, 실행기는 검증된 ready 단계만 실행한다.
7. 실제 LLM 계획을 저장·재생해 v1 고정 실행과 v2 동적 실행을 분리 평가한다.

## 3. 비목표

- Graph v1의 라우팅·의존성·응답 계약 변경
- 강의계획서에서 시험 날짜를 추출하는 도구 추가
- LLM이 임의의 Python 코드나 SQL을 생성·실행하는 기능
- 무제한 반복·재귀 계획
- 실패한 Java write의 자동 롤백
- 프론트엔드 UI 변경

## 4. 책임 분리

```mermaid
flowchart TD
    U["질문 + 대화 문맥"] --> I["LLM IntentPlan"]
    I --> C["Tool-CRAG 검증<br/>허용 도구·필드·계약"]
    C --> T["LLM TaskPlan<br/>steps·dependsOn·inputBindings"]
    T --> V["Code Validator"]
    V -->|실패| R["LLM TaskPlan Repair 1회"]
    R --> V
    V -->|통과| J["Judge Gate"]
    J -->|승인| X["Ready Step Executor"]
    J -->|수정| R
    X --> X
    X --> A["최종 결과·근거 답변"]
```

### LLM Intent Planner

기존 라우터가 담당한다. 사용자 의도, 도메인, operation, 자연어 필드, 후보 도구를 `IntentPlan`으로 추출한다. 날짜의 상대 표현은 `dateSpec`으로 보존하고, 실행기에서 기준 시각으로 검증한다.

### Tool-CRAG

v2에서는 LLM이 제안한 후보를 허용 목록과 도구 계약에 대조한다. `academic_detail` 앞에 검색을 넣거나 `schedule_analysis` 앞에 planner 조회를 넣는 식의 자동 의존성 삽입은 v2 경로에서 금지한다. 계획에 필요한 단계가 누락되면 `TaskPlan` Validator가 오류로 보고하고 LLM이 다시 계획한다.

v1은 기존 `select_tools()`의 고정 의존성 보정 경로를 계속 사용한다.

### LLM Task Planner

IntentPlan, 원문 질문, 대화 문맥, 허용 도구 계약, 현재 기준 시각을 입력으로 받아 `TaskPlanDecision`을 구조화 출력한다. LLM은 단계의 순서와 의존성뿐 아니라 이전 단계 결과를 다음 단계 인자로 전달하는 바인딩도 직접 작성한다.

### Code Validator

Validator는 의미를 새로 추측하지 않는다. 다음 구조·안전 조건만 결정적으로 검사한다.

- 허용 도구·operation인지
- 단계 ID가 유일한지
- `dependsOn` 대상이 존재하는지
- 순환 의존성이 없는지
- 바인딩 원본이 선행 단계인지
- 바인딩 경로가 원본 output 계약에 있는지
- operation 필수 인자가 args 또는 binding으로 공급되는지
- 변경 단계가 승인을 요구하는지
- 단계 수·바인딩 수가 제한을 넘지 않는지

### LLM Judge

다단계, 도메인 결합, 변경, 모호 대상, Validator 경고가 있는 계획만 의미적으로 검토한다. Judge는 도구를 실행하지 않고 `approve`, `revise`, `clarify`, `deny` 중 하나를 반환한다.

## 5. 계약 모델

```python
class TaskPlanStepDecision(BaseModel):
    id: str
    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    input_bindings: list[StepInputBinding] = Field(default_factory=list)
    output_keys: list[str] = Field(default_factory=list)
    requires_approval: bool = False


class LLMTaskPlanDecision(BaseModel):
    goal: str
    summary: str
    confidence: float
    steps: list[TaskPlanStepDecision]
```

실제 `TaskPlan`은 실행 중 상태(`pending`, `ready`, `running`, `succeeded`, `failed`, `blocked`)를 포함하는 내부 모델로 변환한다. LLM 출력에는 실행 상태를 받지 않고 항상 `pending`으로 초기화한다.

바인딩은 다음 형태를 사용한다.

```json
{
  "targetArg": "noticeId",
  "sourceStepId": "search_notice",
  "sourcePath": "selectedNotice.id"
}
```

실행기는 `sourceStepId` 결과에서 `sourcePath`를 읽어 `targetArg`에 주입한다. 경로가 없거나 결과가 모호하면 해당 단계는 실행되지 않고 HITL 또는 재계획으로 이동한다.

## 6. 생성·검증·복구 흐름

1. Graph v2가 LLM IntentPlan을 생성한다.
2. v2 전용 Tool-CRAG가 후보 도구와 필드만 검사한다.
3. LLM Task Planner가 전체 TaskPlan을 생성한다.
4. Code Validator가 계획의 DAG·계약·바인딩·승인을 검사한다.
5. 오류가 있으면 오류 목록을 포함해 LLM에 TaskPlan을 한 번 재생성 요청한다.
6. 재계획 후에도 실패하면 임의의 의존성을 추가하지 않고 명확한 추가 질문 또는 지원 불가 응답을 반환한다.
7. Judge 대상이면 LLM Judge가 계획 의미를 확인한다.
8. `find_ready_steps`가 모든 선행 단계가 성공한 단계를 찾는다.
9. 읽기 단계는 독립적인 경우 병렬 실행할 수 있고, 변경 단계는 사용자 승인 후 순차 실행한다.
10. 단계 결과를 `step_results[step_id]`에 저장하고 다음 바인딩에 사용한다.
11. 모든 필수 단계가 끝나면 근거와 실행 결과를 조합해 답변한다.

## 7. 승인·HITL 규칙

- `todo_mutation`, `schedule_mutation`은 계획 검증이 끝나도 승인 전 실행하지 않는다.
- 후보가 여러 개면 해당 단계만 `waiting_for_input`으로 중단하고 선택 결과를 TaskPlan에 반영해 재검증한다.
- 필드가 부족하면 LLM이 필요한 값을 자연어로 설명하고 `inputSchema`를 함께 제공한다.
- 사용자의 새 질문이 현재 pending 계획의 목표와 다르면 pending 계획을 폐기하고 새 IntentPlan부터 시작한다.
- 사용자가 취소하면 대기 중인 변경 단계와 하위 의존 단계를 `skipped` 처리한다.

## 8. 로그·저장

요청마다 `requestId`, 계획마다 `planId`를 부여한다. 다음 정보를 민감정보 없이 기록한다.

- IntentPlan 원본과 출처(`llm`, `llm_repair`, `fallback`)
- TaskPlan 원본과 각 단계의 도구·operation·의존성·바인딩
- Validator 오류와 Judge 판정
- 단계별 시작·종료·성공·실패·blocked 상태
- 바인딩 source/target과 추출 성공 여부
- 승인·HITL 입력과 최종 결과

운영 채팅 DB에는 메시지(`HumanMessage`, `AIMessage`, `ToolMessage`)를 저장하고, 계획 원본은 디버깅·평가용 실행 trace로 별도 저장한다. 평가 JSON에는 실제 LLM 응답을 한 번만 기록한 뒤 같은 계획을 재생해 결과를 재현한다.

## 9. 평가 설계

실행 시나리오에 정답 계획을 주입하는 `ScenarioRouter`는 사용하지 않는다.

- 회귀 세트: 기존 고정 흐름 12개
- 동적 도전 세트: v1 고정 의존성으로 처리하기 어려운 48개

동적 도전 질문은 최소 3단계, 도메인 결합, 결과 바인딩, 조건부 승인, 다중 변경 중 하나 이상을 포함한다. 테스트 manifest에는 기대 단계와 postcondition을 기록하되 런타임 계획에는 주입하지 않는다.

각 케이스는 다음 순서로 실행한다.

1. 실제 LLM이 IntentPlan을 생성하고 원본을 저장한다.
2. 같은 IntentPlan을 v1에 넣어 고정 그래프 결과를 기록한다.
3. 같은 IntentPlan과 원문을 v2 Task Planner에 넣어 TaskPlan을 생성한다.
4. TaskPlan의 단계·순서·바인딩을 기대 제약과 비교한다.
5. v2를 실행해 최종 postcondition과 답변 사실을 평가한다.

보고서에는 IntentPlan 정확도, TaskPlan 단계 완전성, 의존성·바인딩 정확도, v1 실행 성공률, v2 실행 성공률, 최종 E2E 성공률을 별도 표시한다.

## 10. 완료 기준

1. v1 기존 테스트와 회귀 세트가 변경 없이 통과한다.
2. v2가 실제 LLM `TaskPlan` 출력만으로 공지 검색→상세, 조회→분석, 생성→배치 등의 순서를 수행한다.
3. v2 Tool-CRAG가 의존성을 자동 삽입하지 않는다.
4. 잘못된 계획은 임의 보정 대신 Validator 오류 또는 LLM repair로 처리한다.
5. 승인 전 변경 API 호출이 없다.
6. 실제 LLM TaskPlan과 단계 실행 trace를 재현 가능한 JSON으로 저장한다.
7. 동적 도전 세트에서 v1과 v2의 계획·실행·최종 결과 차이를 분리해 보고한다.
