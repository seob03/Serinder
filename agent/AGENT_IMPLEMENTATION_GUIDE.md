# Agent 구현 가이드

이 문서는 이번 변경의 전체 흐름과 파일별 역할을 한 번에 읽을 수 있도록 정리한
공부용 가이드다. Agent의 원본 데이터는 Java 백엔드가 갖고, Python Agent는
질문 해석·도구 선택·HITL·실행 순서·응답 포맷을 담당한다.

## 1. 전체 실행 흐름

```mermaid
flowchart LR
    U[사용자 질문] --> API[FastAPI query]
    API --> H[SQLite 대화 기록 복원]
    H --> P[LLM structured plan]
    P -->|실패| F[Fallback router]
    P --> C[Tool-CRAG 계약 검증]
    F --> C
    C -->|필드 부족| I[HITL 입력]
    I --> RI[LLM HITL 재해석]
    RI --> C
    C -->|조회| R[Read wave 실행]
    R -->|독립 도구| RP[병렬 실행]
    R -->|의존 도구| RS[선행 결과 후 순차 실행]
    RS -->|공지 후보 다수| NS[공지 선택 HITL]
    NS --> RS
    C -->|수정·삭제| TS[Todo 후보 조회·선택 HITL]
    C -->|쓰기| D[변경 초안]
    TS --> D
    D --> A{승인}
    A -->|승인| W[Mutation 순차 실행]
    A -->|취소| X[취소 응답]
    W --> V[저장 결과 검증]
    RP --> O[응답 포맷]
    V --> O
    O --> M[AIMessage + SQLite 저장]
```

1. `POST /v1/agent/query`가 Cookie에서 owner를 계산하고 thread를 확보한다.
2. SQLite에서 직전 메시지를 읽어 최근 대화(최대 12개)를 LLM 문맥에 넣는다.
3. LLM은 `intent`, `toolCandidates`, `operation`, `mutationDomain`, `slots`, `dateSpec`을
   `LLMRouteDecision` 구조로 반환한다. API 키나 schema 오류가 있으면 fallback으로
   내려간다.
   `ROUTER_FEW_SHOT_EXAMPLES`는 복합 조회, 미배치 필터, 공지 검색·상세 경계,
   Todo CRUD와 시간표 move/resize를 대비 예시로 고정한다. `todoQuery` 오염이나
   generic 공지 단서처럼 계약 위반이 감지되면 최대 한 번
   `ROUTER_REPAIR_SYSTEM_PROMPT`로 원문과 첫 결과를 함께 재해석한다.
4. Tool-CRAG는 LLM 후보를 고정 catalog와 계약으로 재검증한다. LLM이 말한 도구를
   그대로 실행하지 않으며, 누락 필드는 HITL로 보낸다.
5. 독립 read는 한 wave에서 병렬 실행하고, `academic_search → academic_detail`나
   `planner_query → schedule_analysis`처럼 의존성이 있는 read는 선행 결과가 생긴
   뒤 다음 wave에서 실행한다.
6. 공지 검색 결과가 여러 건이면 상세 ID를 미리 요구하지 않고 후보 선택 interrupt를
   먼저 보여준다. 선택한 ID를 주입한 뒤 `academic_detail`을 호출한다.
7. 수정·삭제는 `todo_resolve` 후보를 최대 5개 보여준 뒤 선택한 내부 ID만 mutation에
   전달한다. 쓰기 전에는 항상 승인 interrupt가 있다.
8. 각 실행은 `HumanMessage`, `ToolMessage`, `AIMessage`로 LangGraph 상태에 남고,
   FastAPI callback이 동일 메시지를 SQLite에 보존한다.

세부 흐름과 파일별 해설은 다음 문서로 나누어 정리했다.

- [`docs/agent-flow.md`](docs/agent-flow.md): 최종 그래프 Mermaid와 단계별 흐름
- [`docs/router.md`](docs/router.md): few-shot 라우터·DateSpec·Tool-CRAG
- [`docs/graph.md`](docs/graph.md): LangGraph wave·HITL·메시지 상태
- [`docs/storage.md`](docs/storage.md): MemorySaver·SQLite 채팅방 영속화
- [`docs/frontend.md`](docs/frontend.md): 채팅방 사이드바와 결과 렌더링

## 2. 날짜 해석

자연어 날짜를 정규식으로 바로 ISO로 바꾸지 않는다. LLM이 다음처럼 **의미**만
`DateSpec`에 채운다.

| 사용자 표현 | LLM 출력 예 | 로컬 계산 결과(기준일 2026-09-05) |
| --- | --- | --- |
| 내일 | `{kind: "relative_day", dayOffset: 1}` | `2026-09-06` |
| 다음 주 금요일 | `{kind: "relative_weekday", weekOffset: 1, weekday: 4}` | `2026-09-11` |
| 이번 주 | `{kind: "week", weekOffset: 0}` | 2026-08-31 00:00 ~ 2026-09-06 23:59 |
| 9월 1일부터 9월 7일 | `{kind: "range", startDate: "2026-09-01", endDate: "2026-09-07"}` | 동일 ISO 범위 |

`date_resolution.resolve_date_spec()`는 서울 시간대 기준으로 산술·달력 유효성만
검사한다. 2월 31일처럼 잘못된 값은 인접 날짜로 고치지 않고
`DateResolutionError`를 발생시켜 CRAG/HITL 경로에 남긴다. 시간은 `HH:MM`만
받아 Todo `start`에 붙인다. 기존 provider가 아직 `period=this_week` 또는
`date=내일`을 보내는 경우에만 하위 호환 guardrail이 동작한다.

HITL 답변도 동일하다. `HITLReinterpretRequest`에 원래 질문·pending 필드·선택한
Todo 문맥·답변·현재 시각을 넣고, LLM이 `HITLReinterpretation`을 반환한다. 반환된
`dateSpec`은 같은 resolver를 거친다. LLM 재해석이 실패할 때만 기존의 좁은 parser가
fallback으로 사용된다.

## 3. 도구 catalog와 필수 필드

실행 가능한 도구는 `agent/src/serinder_agent/contracts.py`의
`TOOL_CONTRACTS`가 단일 기준이다. 괄호 안은 해당 작업의 필수 slot이다.

| 도구 | 작업 | 필수 필드 | 설명 |
| --- | --- | --- | --- |
| `academic_list` | `list` | 없음 | 저장된 공지 전체 목록 |
| `academic_search` | `search` | `query` | 제목·본문 후보 검색 |
| `academic_detail` | `detail` | `noticeId` 또는 `externalId` | 공지 한 건 원문 조회; 검색→선택 뒤 ID 주입 |
| `course_context` | `resolve` | `courseId` | 과목 context 조회 |
| `sync_status` | `status` | 없음 | 동기화 상태 |
| `planner_query` | `query` | `from`, `to` | 기간 일정·미배치 Todo |
| `deadline_summary` | `summarize` | `plannerData`, `from`, `to` | planner 결과 마감순 요약 |
| `schedule_analysis` | `analyze` | `plannerData`, `from`, `to` | 충돌·빈 시간 계산 |
| `todo_resolve` | `resolve` | 없음 | 후보 검색; 단서가 없으면 첫 후보 페이지 |
| `todo_mutation` | `create` | `title` | 새 Todo 생성 |
| `todo_mutation` | `update` | `itemId` + 변경 필드 | 선택한 Todo 수정 |
| `todo_mutation` | `delete` | `itemId` | 선택한 Todo 삭제 |
| `schedule_mutation` | `place`/`move` | `todoId`, `date`, `start`, `duration` | Todo 시간표 배치·이동 |
| `schedule_mutation` | `resize` | `todoId`, `duration` | 시간 길이 조절 |
| `schedule_mutation` | `remove` | `todoId` | 시간표 배치 해제 |

`todo_update`·`todo_delete` 의도는 operation이 누락되어도 각각 `update`·`delete`로
안전하게 확정된다. 반대로 일반 `todo_mutation`에 operation이 없으면 `create`로
추정하지 않고 CRAG가 `operation` 누락을 질문한다.

## 4. 채팅방과 메시지 저장

- LangGraph `MemorySaver`는 프로세스 안에서 interrupt 실행 상태를 thread별로
  이어 붙인다. 서버 재시작 뒤에도 보이는 기록은 `ChatStore` SQLite가 담당한다.
- `chat_threads`는 `thread_id`, owner hash, 제목, 생성·갱신 시각을 저장한다.
- `chat_messages`는 `human`, `tool`, `ai` role과 content, name, payload, 시각을
  저장한다. Cookie 원문은 저장하지 않고 `JSESSIONID` SHA-256만 owner key로 쓴다.
- 첫 질문도 HTTP가 만든 thread ID를 LangGraph에 그대로 넘기므로 MemorySaver와
  SQLite가 서로 다른 방을 만들지 않는다.
- AI 결과는 graph가 먼저 가벼운 `AIMessage`를 만들고, HTTP 계층이 같은 ID에 전체
  `AgentResponse` payload를 update한다. 새로고침 시 프론트가 이 payload로 화면을
  복원한다.

### 채팅방 API

| Method | Path | 역할 |
| --- | --- | --- |
| `GET` | `/v1/agent/threads` | 현재 로그인 계정 방 목록 |
| `POST` | `/v1/agent/threads` | 새 독립 `threadId` 생성(선택 제목) |
| `GET` | `/v1/agent/threads/{threadId}/messages` | 방의 typed 메시지 복원 |
| `PATCH` | `/v1/agent/threads/{threadId}` | 제목 수정 |
| `DELETE` | `/v1/agent/threads/{threadId}` | 방과 메시지 삭제 |

프론트 `LangGraphAgentChat`은 처음 열릴 때 방 목록을 읽고, 선택한 방의 메시지를
복원한다. `+`로 새 방을 만들고, 각 질문에는 현재 방의 `threadId`를 함께 보낸다.

## 5. 로그 읽는 순서

```text
agent-request       요청 thread·mode·질문
agent-plan          LLM/fallback intent·toolCandidates·operation·slots
agent-date          DateSpec 계산 성공/실패
agent-crag          selected·filtered·missing·ambiguous
agent-execution     wave별 실행 계획
agent-tool          도구별 시작 인자와 결과 요약/오류 코드
agent-hitl          fields·notice-selection·todo-selection·approval·reset
agent-verify        저장 결과 검증
agent-response      최종 상태·intent·tool·evidence 개수
```

도구 결과 payload 전체나 Cookie/CSRF 원문은 로그에 쓰지 않고 key·개수·오류 코드만
남긴다. LLM 계획 실패 시에는 `errorType`과 마스킹된 provider 메시지가 붙는다.

## 6. 폴더별 핵심 위치

- `agent/src/serinder_agent/`: 실제 Agent 애플리케이션 코드
  - `models.py`: LLM·HITL·도구·날짜·채팅 API 계약
  - `router_impl.py`: few-shot LLM structured output, fallback, DateSpec 보충
  - `crag.py`/`contracts.py`: 도구 선택·의존성·필수 필드 검증
  - `graph_impl.py`: LangGraph 노드와 실행 wave, HITL, ToolMessage
  - `graph.py`: 외부 실행 facade, MemorySaver thread, stale HITL reset
  - `formatters.py`: 여러 도구 결과를 프론트용 응답 envelope와 근거 metadata로 변환
  - `date_resolution.py`: 의미 날짜→검증된 ISO 계산
  - `chat_store.py`: SQLite 방·메시지 영속화
  - `main.py`: FastAPI, Cookie owner 경계, API endpoint
- `frontend/src/api/`: Agent HTTP 타입·호출 함수
- `frontend/src/agent/`: 채팅방 선택, 메시지 복원, 질문·HITL UI
- `frontend/src/styles/`: Agent 채팅방 toolbar와 대화 영역 스타일
- `agent/tests/`, `frontend/src/**/*.test.*`: 계약·날짜·그래프·API·UI 회귀 테스트

## 7. 파일별 변경 요약 (이전 → 현재)

| 파일 | 이전 | 현재 |
| --- | --- | --- |
| `agent/src/serinder_agent/models.py` | 라우팅 계약에 날짜 의미·채팅 모델 없음 | `DateSpec`, thread/message, HITL dateSpec 계약 추가 |
| `agent/src/serinder_agent/date_resolution.py` | 상대 날짜 계산 경로 없음 | DateSpec만 받아 서울 ISO로 계산·검증 |
| `agent/src/serinder_agent/router_impl.py` | 원문 parser/fallback 중심 날짜 보정 | 실패 유형별 few-shot·1회 LLM repair·DateSpec·최근 대화 문맥, parser는 계약 보조 fallback |
| `agent/src/serinder_agent/models.py` | Todo와 시간표 mutation 경계가 operation에만 의존 | `mutationDomain`과 unplaced 슬롯 alias canonicalization 추가 |
| `agent/src/serinder_agent/crag.py` | Todo update와 시간표 변경 후보가 섞일 수 있음 | generic 공지 clarify, schedule move/resize 정규화, resolver ID 주입 계약 추가 |
| `agent/src/serinder_agent/graph_impl.py` | Todo mutation만 후보 선택 후 ID 주입 | 시간표 move/resize도 resolver 후보 선택 후 `todoId` 주입 |
| `agent/tests/test_router_quality_regressions.py` | 60회 평가 실패 유형의 직접 회귀 테스트 없음 | alias·repair·공지 경계·schedule mutation 회귀 테스트 추가 |
| `agent/src/serinder_agent/crag.py` | detail ID가 사전에 없으면 즉시 필드 누락 | search dependency와 pending ID로 후보 선택 후 주입 |
| `agent/src/serinder_agent/graph_impl.py` | 검색과 detail을 독립 호출, typed trace 부족 | 의존 wave·공지 선택 HITL·Human/Tool trace·DateSpec 검증 |
| `agent/src/serinder_agent/graph.py` | 모든 resume을 기존 interrupt에 전달 | 명확히 다른 새 질문이면 stale HITL 취소, 메시지 sink 지원 |
| `agent/src/serinder_agent/formatters.py` | 복합 공지 detail 제목을 최상위에서만 읽음 | 단일·검색 의존 detail payload를 동일하게 표시 |
| `agent/src/serinder_agent/chat_store.py` | 대화 영속 저장소 없음 | owner 격리 SQLite thread/message 저장 및 AI payload 보강 |
| `agent/src/serinder_agent/main.py` | query만 제공, 첫 thread ID 분리 가능 | 방 CRUD, 메시지 조회, 동일 ID로 graph·DB 연결 |
| `agent/src/serinder_agent/config.py` | chat DB 경로 설정 없음 | `AGENT_CHAT_DB_PATH` 기본 경로 추가 |
| `frontend/src/api/agent.ts` | 질문 POST만 호출 | 방 목록·생성·메시지 복원 API와 타입 추가 |
| `frontend/src/agent/LangGraphAgentChat.tsx` | 새로고침 시 exchanges 소실, 단일 thread UI | 방 선택/생성, typed history 복원, 현재 방 질문 전송 |
| `frontend/src/styles/app.css` | 채팅 영역에 방 toolbar 없음 | 채팅방 선택·새 방 toolbar와 반응형 스타일 추가 |
| `agent/tests/test_date_resolution.py` | 날짜 resolver 회귀 테스트 없음 | 상대일·요일·주간·범위·잘못된 날짜 검증 |
| `agent/tests/test_router_date_spec.py` | LLM 날짜 의미→ISO 테스트 없음 | structured DateSpec을 로컬 resolver에 연결하는 테스트 |
| `agent/tests/test_notice_detail_flow.py` | detail ID를 먼저 요구하는 흐름만 검증 | search 후보 선택 후 detail 호출 순서 검증 |
| `agent/tests/test_new_question_hitl.py` | pending HITL 중 새 질문 회귀 테스트 없음 | stale resume 대신 새 intent를 시작하는지 검증 |
| `agent/tests/test_chat_store.py` | 방/메시지 저장·owner 격리만 없음 | role 저장과 idempotent AI payload update 검증 |
| `agent/tests/test_api_threads.py` | thread API 테스트 없음 | 방 CRUD 경계·Cookie 격리·첫 query ID 연결 검증 |
| `agent/tests/test_graph_messages.py` | graph typed message 테스트 없음 | Human/Tool/AI 메시지 생성 검증 |
| `frontend/src/api/agent.threads.test.ts` | 방 API 테스트 없음 | 목록·생성·typed message GET 요청 검증 |
| `frontend/src/agent/LangGraphAgentChat.hitl.test.tsx` | HITL UI만 검증 | persisted room history 복원 회귀 테스트 추가 |
| `agent/docs/*.md` | Agent 내부 흐름을 한 문서에서만 확인 | 라우터·그래프·저장소·프론트 폴더별 해설 분리 |

## 8. 검증 명령

```bash
cd /Users/seob/Desktop/Serinder/agent
./.venv/bin/pytest -q

cd /Users/seob/Desktop/Serinder/frontend
npm test -- --run
npm run build
```

현재 구현 기준 전체 Agent 테스트와 프론트 테스트를 통과하도록 유지한다. 강의
계획서에서 시험 날짜를 읽는 `assessment_dates`는 요구 범위에서 의도적으로 제외되어
있으며, `MemorySaver` 자체는 프로세스 재시작 후 복구되지 않는다는 점을 기억한다.
