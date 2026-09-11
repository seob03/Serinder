# Graph v2 도구 계약·Fixture HITL·빈 후보 복구 설계

## 1. 범위와 목표

이 설계는 현재 브랜치의 Graph v2에만 적용한다. Graph v1의 라우팅·실행 계약과 기존 API 동작은 변경하지 않는다. 작업 범위는 다음 세 가지다.

1. TaskPlan을 도구별 Pydantic 입력·결과 계약과 discriminated union으로 강화한다.
2. Fixture E2E가 실제 Graph v2의 Planner·HITL·Judge 상태 흐름을 사용하도록 정렬한다.
3. 지원되는 의도에서 `toolCandidates=[]`가 반환되면 제한된 복구·CRAG·HITL 경로를 거친 뒤 진행하도록 한다.

현재 작업 트리의 기존 변경과 무관한 파일, 생성된 평가 결과, Graph v1 파일은 수정하지 않는다. main 병합과 push는 수행하지 않는다.

## 2. 선택한 접근

도구별 입력·결과 모델을 만들고, `kind` discriminator를 가진 TaskPlan step union을 LLM structured output 경계에 전달한다. 내부 Executor에는 컴파일러가 typed step을 기존 실행 인자와 registry에서 파생한 결과 경로로 변환한다.

이 경계는 LLM 출력은 강하게 제한하면서도 Graph v2의 기존 상태 저장·단계 실행·HITL 코드를 점진적으로 유지할 수 있게 한다. 모든 동작을 별도 Planner 모델로 복제하지 않으며, 공통 DAG와 결과 binding 검증은 하나의 Validator가 담당한다.

## 3. 도구별 계약 모델

### 3.1 입력

공통 입력 모델은 `extra="forbid"`를 사용한다. 날짜·시각·분 단위·목록 길이·enum은 Pydantic 제약으로 검증한다.

최소 계약 집합은 다음과 같다.

| kind | 입력 모델 | 의미 |
|---|---|---|
| `academic_list` | `AcademicListInput` | 공지 목록 조회 |
| `academic_search` | `AcademicSearchInput` | 검색어 기반 공지 후보 조회 |
| `academic_detail` | `AcademicDetailInput` | 검색 또는 명시 ID의 공지 상세 조회 |
| `planner_query` | `PlannerQueryInput` | 기간 내 시간표·Todo 조회 |
| `deadline_summary` | `DeadlineSummaryInput` | Planner 결과의 마감 요약 |
| `schedule_analysis` | `ScheduleAnalysisInput` | 충돌·빈 시간 분석 |
| `todo_resolve` | `TodoResolveInput` | Todo 후보 조회·선택 |
| `todo_create` | `TodoCreateInput` | Todo 생성 및 미배치 등록 |
| `todo_update` | `TodoUpdateInput` | 기존 Todo 속성 수정 |
| `todo_delete` | `TodoDeleteInput` | 기존 Todo 삭제 |
| `schedule_place` | `SchedulePlaceInput` | 미배치 Todo를 날짜·시간에 배치 |
| `schedule_move` | `ScheduleMoveInput` | 배치된 Todo의 날짜·시간 이동 |
| `schedule_resize` | `ScheduleResizeInput` | 시작 시각을 유지한 소요 시간 변경 |

Todo mutation과 schedule mutation은 공통 `operation` 문자열로 구분하지 않는다. 기존 외부 형식이 필요한 지점에서는 입력 adapter가 외부 payload를 typed 내부 모델로 변환한다.

### 3.2 계획 union과 컴파일

`TaskPlanStep`은 `kind: Literal[...]`을 discriminator로 갖는 union이다. 각 variant는 typed `args`, 공통 `id`·dependency·binding·approval 메타데이터를 가진다. LLM 출력에는 `output_keys`를 노출하지 않는다.

`compile_task_plan()`은 union을 내부 실행 step으로 변환하며 다음을 수행한다.

- registry에서 operation별 Result 모델과 공개 output path를 찾는다.
- typed args를 현재 Tool adapter가 소비하는 인자로 직렬화한다.
- `output_keys`를 registry에서 파생한다.
- mutation kind에 맞는 `requires_approval`을 강제한다.
- 기존 fixture·test double의 legacy 계획은 명시적인 compatibility adapter로만 수용한다.

## 4. Result·binding 검증

도구 실행 결과는 raw dict를 그대로 다음 단계에 전달하지 않는다. 정상화 adapter를 거친 뒤 operation별 Result 모델로 검증하고, 검증된 모델에서 공개 경로만 추출한다.

최소 Result 계약은 `AcademicSearchResult(candidates)`, `AcademicDetailResult(notice)`, `PlannerQueryResult(scheduled, unplaced_todos)`, `DeadlineSummaryResult(deadlines)`, `ScheduleAnalysisResult(conflicts, free_slots)`, `TodoResolveResult(candidates, selected_todo)`, `TodoMutationResult(todo, status)`, `ScheduleMutationResult(schedule, status)`다.

binding 검증은 다음 순서로 수행한다.

1. source step ID가 현재 계획에 있고 target step의 dependency인지 확인한다.
2. source tool/operation의 Result registry에 source path가 공개되어 있는지 확인한다.
3. target typed input에 target field가 존재하고 binding으로 공급 가능한지 확인한다.
4. 값의 실제 runtime 타입과 null 여부를 재검증한다.

임의 배열 인덱스와 registry에 없는 경로는 허용하지 않는다. 따라서 실제 계약에 등록되지 않은 `deadlines[0].id`, `freeSlots[0].date`, `missingTasks` 등은 실행 전에 구조화된 binding 오류가 된다. 후보 선택은 `selectedNotice.id` 또는 `selectedTodo.id`처럼 선택 단계가 생성한 명시 경로를 사용한다.

Validator 결과는 `allow`, `clarify`, `deny`와 함께 `unknown_output_key`, `unknown_output_binding`, `binding_target_not_in_input`, `invalid_input`, `mutation_requires_approval` 등의 issue code를 제공한다. 구조 오류는 backend 호출 전에 차단하고, 사용자 입력으로 복구할 수 있는 필드만 자연어 HITL로 보낸다.

## 5. Graph v2 HITL·Judge 흐름

초기 요청은 `IntentPlan → TaskPlan → Validator → Judge gate → 실행` 순서를 따른다. Judge ON/OFF는 Judge 의미 검증 호출만 다르게 하며 Planner 생성·Validator·Executor·HITL checkpoint 흐름은 동일하다.

필드 보완·자연어 수정·후보 선택 등 실행 계획에 영향을 주는 HITL 답변은 다음 정보를 유지한 채 TaskPlanner를 다시 호출한다.

- 원본 `question`
- 누적 conversation history와 직전 HITL 답변
- 기존 `changes`, pending action, 완료된 step 결과·상태
- 이전 TaskPlan과 Planner/Validator/Judge feedback

재생성된 계획은 새 `planId`를 갖고, 동일한 완료 read step은 호환되는 경우에만 결과를 재사용한다. 변경되거나 새로 생긴 step은 pending으로 초기화한다. 승인 전 mutation은 재계획 과정에서도 호출하지 않는다. Judge OFF에서도 이 재계획은 생략하지 않는다.

Fixture의 `ReplayRouter`는 최초 계획만 저장된 fixture에서 읽고, 재계획 호출에서는 원 계획을 무조건 반환하지 않는다. 요청 fingerprint와 HITL 문맥에 맞는 재계획 delegate 또는 명시적 계획 sequence를 통해 실제 `DynamicTaskPlanner` 경계를 통과시킨다. API key가 없어 fallback을 사용하는 경우 결과 metadata와 로그에 `judgeExecuted=false`, `executionMode=fallback`을 남긴다.

## 6. 빈 tool candidate 복구

Graph v2 Planner가 `toolCandidates=[]`를 받으면 먼저 intent가 지원 영역인지 판정한다. 지원 의도에서 후보 추론이 가능한 경우 다음을 수행한다.

1. 원본 질문·대화 기록·이전 HITL 답변을 recovery LLM에 전달한다.
2. 제한된 도구 후보만 반환받고 Tool-CRAG registry로 재검증한다.
3. `todo_update`는 `todo_resolve`를 통해 후보 선택으로, `academic_search`는 `academic_search` 후보 조회로 연결한다.
4. 필수 정보가 없으면 내부 필드명 대신 자연어 예시를 포함한 HITL 질문을 반환한다.
5. 동일 질문·필드·후보 fingerprint가 반복되면 최대 재시도 횟수 후 종료 안내를 반환한다.

지원하지 않는 intent, CRAG가 거부한 후보, 제한 횟수 초과는 `unsupported` 또는 명확한 종료 상태로 끝낸다. 이 복구는 실행 중 도구 결과로 새 단계를 무제한 생성하는 기능과 분리한다.

로그에는 원본 질문, IntentPlan, 원본 후보, recovery 여부·후보, CRAG 결과, HITL 문답, TaskPlan 재생성 여부, 최종 종료 사유를 남긴다. 공지 원문·Cookie·토큰은 로그에 남기지 않는다.

## 7. 테스트와 검증

TDD 순서로 각 동작의 failing test를 먼저 관찰한다.

- 계약: `extra="forbid"`, typed field/range/enum, Todo와 schedule operation 분리, union discriminator
- Result/binding: 정상 경로, 미등록 output key, 임의 path, 잘못된 source/target, runtime Result 검증 실패
- 실행 안전성: 검색 결과의 실제 notice ID 상세 조회, Todo 삭제가 생성으로 바뀌지 않음, 승인 전 mutation 미호출
- HITL: Judge ON/OFF 모두 재계획, 원본 질문·변경·pending state 보존, 반복 HITL 종료, 최종 mutation 호출
- 빈 후보: Todo 수정·학술 검색 recovery, 필수 정보 HITL, 진짜 unsupported, recovery retry 상한
- Fixture: 60개 회귀 쿼리를 Judge ON/OFF로 실행하고 TaskPlan 재생성·최종 상태·mutation·반복 HITL을 기록

평가 산출물은 기존 미추적 결과 파일을 덮어쓰지 않도록 임시 경로로 생성해 비교한다. 최종 보고에는 파일별 변경, 계약 목록, Judge ON/OFF 차이, 빈 후보 복구 결과, 60개 전후 수치, 남은 실패와 후속 개선안을 포함한다.

## 8. 완료 기준

- Graph v2의 LLM structured output이 typed TaskPlan union을 사용한다.
- 계약에 없는 output key와 binding path가 실행 전에 차단된다.
- 모든 mutation 의미가 별도 typed step으로 보존된다.
- HITL 이후 기존 계획을 무조건 재사용하지 않고 새 TaskPlan을 생성한다.
- Judge OFF에서도 동일한 Planner·HITL·Executor 흐름이 유지된다.
- 지원되는 빈 후보 요청이 제한된 recovery/HITL로 진행되고 진짜 미지원만 종료된다.
- 지정 테스트와 60개 fixture 평가 결과를 fresh command output으로 확인한다.
