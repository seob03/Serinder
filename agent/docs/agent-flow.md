# Serinder Agent 최종 흐름

이 문서는 현재 `agent/src/serinder_agent` 구현이 질문 한 건을 어떻게 처리하는지
그래프 형태로 설명한다. `assessment_dates`(강의계획서에서 시험일 추출)는 현재
도구 catalog에서 제외한다.

## 그래프

```mermaid
flowchart LR
    U["사용자 질문"] --> API["FastAPI<br/>threadId 확보"]
    API --> H["SQLite 최근 대화 복원"]
    H --> P["LLM structured output<br/>few-shot intent·slots·dateSpec"]
    P -->|계약 위반| PR["LLM repair 1회<br/>원문+첫 결과"]
    PR --> C
    P -->|호출 실패| F["Fallback router"]
    P --> C["Tool-CRAG<br/>catalog·필수 필드·의존성 검증"]
    F --> C

    C -->|필드 부족| HITL["HITL 입력 폼/자연어"]
    HITL --> RP["LLM HITL 재해석<br/>dateSpec·변경 필드"]
    RP --> C

    C -->|조회 허용| R["Read wave"]
    R -->|독립 호출| PAR["academic_list/search<br/>planner_query 등 병렬"]
    R -->|의존 호출| DEP["선행 결과 주입 후 순차"]
    DEP --> S["academic_search"]
    S -->|후보 1개| D["academic_detail"]
    S -->|후보 여러 개| NH["공지 후보 선택 HITL"]
    NH --> D
    DEP --> DS["deadline_summary"]
    DEP --> SA["schedule_analysis"]
    PAR --> EV["Evidence 검증"]
    D --> EV
    DS --> EV
    SA --> EV
    EV --> A["응답 + 결과 목록"]

    C -->|Todo 수정/삭제| TR["todo_resolve<br/>최대 5개 후보"]
    TR --> TH["Todo 선택 HITL"]
    TH --> MD["변경 초안"]
    C -->|Todo 생성/시간표 변경| MD
    MD --> Y{"사용자 승인"}
    Y -->|취소| X["취소 응답"]
    Y -->|승인| W["mutation 순차 실행<br/>create→place 등"]
    W --> WV["저장 결과 검증"]
    WV --> A2["성공/부분 실패 응답"]

    A --> MSG["Human/Tool/AI Message 저장"]
    X --> MSG
    A2 --> MSG
    MSG --> DB["SQLite chat_messages"]
```

## 단계별 책임

1. `main.py`는 Cookie에서 owner hash를 계산하고, 질문이 속한 방을 만든다. DB에
   human 질문을 먼저 저장해 오류가 나도 기록이 남는다.
2. `router_impl.py`의 `LLMQuestionRouter.plan()`이 `LLMRouteDecision`을
   `IntentPlan`으로 바꾼다. `ROUTER_FEW_SHOT_EXAMPLES`는 미배치 필터,
   복합 공지 조회, 기간·검색어 분리, 공지 검색·상세 경계,
   Todo CRUD와 시간표 move/resize를 positive/negative 쌍으로 제공한다.
   명백한 계약 위반일 때만 `ROUTER_REPAIR_SYSTEM_PROMPT`로 최대 한 번 보정하고,
   repair 전후 필드를 `agent-plan stage=repair` 로그에 남긴다.
3. `models.py`의 `mutationDomain`은 Todo 메타데이터 변경과 시간표 위치·길이
   변경을 구분한다. `unassignedOnly`·`placement=unplaced` 같은 provider 별칭은
   의미를 다시 추론하지 않고 `unplacedOnly=true`로만 canonicalize한다.
4. `supplement_intent_plan()`은 LLM 의미를 다시 추측하지 않는다. 날짜는
   `DateSpec`을 `date_resolution.py`에 넘겨 서울 시간대 ISO로 계산하고, LLM의
   `todoQuery`에서는 날짜·라우팅 단어만 제거한다. LLM 장애일 때만 fallback
   parser가 의미 슬롯을 보충한다.
5. `crag.py`는 후보 도구를 dedupe하고 `deadline_summary`·`schedule_analysis`의
   `planner_query` 선행 호출, `academic_search → academic_detail` 의존성을 닫는다.
   식별자 없는 일반적인 `공지` 검색은 allow하지 않고 query HITL로 보낸다.
   `mutationDomain=schedule`이면 Todo update 후보를 시간표 move/resize로 정규화한다.
6. `graph_impl.py`는 독립 read를 `asyncio.gather()`로 병렬 실행하고, dependency가
   있는 call은 다음 wave로 미룬다. 결과를 `ToolMessage` trace로 남긴다.
7. 여러 공지 또는 유사 Todo가 있으면 내부 ID를 사용자에게 요구하지 않는다.
   최대 5개 공개 후보를 보여주고 번호/제목을 받아 내부 ID를 graph state에만
   주입한다.
8. 쓰기 작업은 반드시 approval interrupt를 거친다. 승인 후에는 생성된 Todo ID를
   다음 시간표 배치 call에 전달하고 `verify_results`가 모든 call 성공 여부를
   확인한다.
9. `graph.py`는 같은 `thread_id`의 MemorySaver checkpoint를 이어 붙인다.
   `chat_store.py`는 재시작 뒤에도 방과 `human`·`tool`·`ai` 메시지를 복원한다.

## 도구 조합 예

| 질문 형태 | CRAG 계획 | 실행 순서 |
| --- | --- | --- |
| 이번 주 시간표와 Todo | `planner_query` | planner 한 번 |
| 이번 주 충돌과 빈 시간 | `planner_query + schedule_analysis` | planner → analysis |
| 폭력예방교육 공지 내용 | `academic_search + academic_detail` | search → (선택) detail |
| 마감 빠른 순서 | `planner_query + deadline_summary` | planner → summary |
| 내일 10시에 회의 준비 추가 | `todo_mutation(create) + schedule_mutation(place)` | 승인 → create → place → 검증 |
| 과제 복습 삭제 | `todo_resolve + todo_mutation(delete)` | 후보 조회 → 선택 → 승인 → delete |

## Few-shot·repair·CRAG 경계

| 단계 | 담당 | 하지 않는 일 |
| --- | --- | --- |
| LLM few-shot | 자연어 의도·도구 후보·operation·검색 단서·DateSpec 추출 | 백엔드 호출·승인·임의 ID 생성 |
| LLM repair | 첫 출력의 명백한 계약 위반을 원문과 함께 1회 보정 | 제목·과목을 정규식으로 새로 추측 |
| canonical adapter | 필드 별칭·ISO 형식·허용 enum 정리 | LLM 의미를 다른 Todo 제목으로 덮어쓰기 |
| Tool-CRAG | 필수 필드·의존성·중복·변경 위험 검증 | 모호한 공지나 Todo 임의 선택 |
| HITL | 누락 기간·공지 단서·Todo 후보·승인 수집 | pending 계획과 무관한 값 조용한 병합 |

repair가 실패하면 CRAG가 실행하지 않고 clarify로 종료한다. 날짜의
`dayOffset` 계산은 `date_resolution.py`가 담당하며 자연어 날짜를 백엔드에
전달하지 않는다.
