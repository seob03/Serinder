# Serinder LangGraph Agent 1차

이 디렉터리는 Serinder의 첫 번째 Python Agent다. 현재 범위는 읽기 전용 두 가지다.

1. 저장된 eCampus 공지 목록 조회
2. 시간표 일정과 미배치 Todo 조회

## 먼저 이해할 전체 흐름

```mermaid
flowchart LR
    B[브라우저\n질문 + Cookie] --> A[FastAPI\n/v1/agent/query]
    A --> R[LLM 라우터\n구조화된 intent]
    R -->|notice_list| NT[get_notice_list]
    R -->|planner_list| PT[get_planner_items]
    R -->|unsupported| U[지원 범위 안내]
    NT --> J[Java 백엔드 GET API]
    PT --> J
    J --> DB[(PostgreSQL의 사용자 데이터)]
    NT --> F[결과 포맷터]
    PT --> F
    U --> F
    F --> A
```

핵심은 LLM이 데이터를 직접 읽거나 답변을 지어내지 않는다는 점이다.

- LLM은 질문을 `notice_list`, `planner_list`, `unsupported` 중 하나로만 분류한다.
- LangGraph는 분류 결과에 해당하는 도구 하나만 실행한다.
- 도구는 기존 Java 백엔드의 인증된 GET API를 호출한다.
- Java 백엔드가 현재 로그인한 사용자 데이터와 DB 접근을 계속 소유한다.
- 마지막 짧은 안내 문장은 결정론적 포맷터가 만들고, 조회 결과는 `data`로 함께 반환한다.

따라서 이것은 “LLM을 안 쓰는 Agent”가 아니다. **판단은 LLM, 실행은 도구, 데이터 권한은 Java**로 분리한 구조다. OpenAI 키가 없거나 LLM 호출이 실패하면 제한적인 키워드 fallback으로 전환해 로컬 테스트가 중단되지 않도록 했다. 운영에서 실제 LLM 라우팅을 확인하려면 `OPENAI_API_KEY`를 설정하면 된다.

## 파일별 역할

| 파일 | 역할 |
| --- | --- |
| `src/serinder_agent/main.py` | FastAPI 앱, CORS, Cookie 검사, `/health`, `/v1/agent/query` |
| `src/serinder_agent/graph.py` | LangGraph 상태와 노드·조건부 분기 정의 |
| `src/serinder_agent/router.py` | 구조화된 LLM intent 분류와 실패 시 fallback |
| `src/serinder_agent/tools.py` | `get_notice_list`, `get_planner_items` LangChain 도구 생성 |
| `src/serinder_agent/backend_client.py` | Java 백엔드 GET API 호출, 오류 정규화 |
| `src/serinder_agent/date_range.py` | `오늘`, `내일`, 기본 이번 주 범위 계산 |
| `src/serinder_agent/formatters.py` | 프론트가 받는 답변·메타데이터 생성 |
| `src/serinder_agent/models.py` | 요청, 응답, intent, 날짜 범위 Pydantic 계약 |
| `src/serinder_agent/config.py` | 환경 변수와 `.env` 설정 |

## LangGraph 코드 읽는 순서

처음에는 `main.py`부터 읽으면 된다.

### 1. API가 브라우저 Cookie를 받는다

`POST /v1/agent/query`는 사용자 ID를 받지 않는다. 브라우저가 이미 로그인한 세션의 `Cookie` 헤더를 읽고, Cookie가 없으면 즉시 `401`을 반환한다.

```python
cookie = request.headers.get("cookie", "")
return await run_agent(payload.question, cookie, backend_client, router=router)
```

이 Cookie는 `create_agent_tools()`에 묶인다. 그래서 LLM이 도구를 선택할 때 사용자 ID나 다른 세션 값을 만들어낼 수 없다.

### 2. `graph.py`가 상태를 이동시킨다

그래프의 상태는 다음과 같다.

```python
class AgentState(TypedDict, total=False):
    question: str
    intent: AgentIntent
    router_source: str
    tool: str | None
    data: Any
    error_code: str | None
    response: AgentResponse
```

실행 순서는 고정되어 있다.

1. `route_question`: LLM 라우터에 질문 전달
2. `get_notice_list` 또는 `get_planner_items`: 조건부 분기로 도구 하나 실행
3. `format_result`: 결과를 `AgentResponse`로 포장

LangGraph의 핵심 분기는 아래 코드다.

```python
builder.add_conditional_edges(
    "route_question",
    route_after_classification,
    {
        "get_notice_list": "get_notice_list",
        "get_planner_items": "get_planner_items",
        "format_result": "format_result",
    },
)
```

예를 들어 LLM이 `planner_list`를 반환하면 공지 API는 호출되지 않고 `get_planner_items`만 실행된다.

### 3. `router.py`에서 LLM은 intent만 출력한다

LLM에 아래 세 값만 허용한다.

```python
class AgentIntent(StrEnum):
    NOTICE_LIST = "notice_list"
    PLANNER_LIST = "planner_list"
    UNSUPPORTED = "unsupported"
```

`LLMQuestionRouter`는 `ChatOpenAI.with_structured_output(LLMRouteDecision)`를 사용한다. 따라서 “공지 조회를 실행해줘” 같은 자연어를 모델이 자유문장으로 답하는 대신, 다음과 같은 구조만 돌려받는다.

```json
{"intent": "notice_list"}
```

이 결과는 곧바로 도구 실행으로 이어지지 않고 LangGraph의 조건부 edge를 통과한다. LLM 오류, 네트워크 오류, 잘못된 구조화 출력은 `FallbackQuestionRouter`로 넘긴다. fallback은 긴급·오프라인 테스트용이며, 자연어 이해 범위는 LLM보다 좁다.

### 4. `tools.py`에서 인증을 도구에 바인딩한다

도구 입력에는 Cookie나 사용자 ID가 없다.

```python
@tool("get_notice_list")
async def get_notice_list() -> dict[str, Any]:
    return await client.get_notice_list(cookie)
```

```python
@tool("get_planner_items")
async def get_planner_items(question: str) -> dict[str, Any]:
    planner_range = resolve_planner_range(question)
    return await client.get_planner_items(cookie, planner_range, include_completed=True)
```

일정 도구만 질문을 입력으로 받는 이유는 `오늘`, `내일`, 기간 미지정 등의 표현을 조회 기간으로 바꿔야 하기 때문이다.

### 5. `backend_client.py`가 Java API를 호출한다

현재 연결된 API는 다음과 같다.

| Agent 도구 | Java API |
| --- | --- |
| `get_notice_list` | `GET /api/ecampus/notices` |
| `get_planner_items` 일정 | `GET /api/calendar-items?from=...&to=...&includeCompleted=true` |
| `get_planner_items` 미배치 Todo | `GET /api/calendar-items/library` |

두 API 요청 모두 브라우저 Cookie를 `Cookie` 헤더로 전달한다. `401/403`, timeout, 5xx, 잘못된 JSON은 `BackendError`로 바꾼다. 오류 메시지와 로그에는 Cookie를 포함하지 않는다.

### 6. 응답은 자연어와 원본 데이터를 분리한다

예시 응답 구조는 다음과 같다.

```json
{
  "intent": "planner_list",
  "tool": "get_planner_items",
  "answer": "조회 기간 일정 3개와 미배치 항목 2개를 가져왔어요.",
  "data": {
    "scheduled": [],
    "library": [],
    "from": "2026-09-01T00:00:00Z",
    "to": "2026-09-07T14:59:59.999999Z"
  },
  "metadata": {
    "routerSource": "llm",
    "scheduledCount": 3,
    "libraryCount": 2
  }
}
```

프론트는 `answer`를 안내 문구로 사용하고, 실제 카드·목록 렌더링에는 `data`를 사용하면 된다. 이후 RAG 답변을 추가해도 이 조회 도구와 인증 경계는 유지할 수 있다.

## 실행 방법

먼저 저장소 루트에서 PostgreSQL을 켜고 Java 백엔드를 실행한다.

```bash
cd /Users/seob/Desktop/Serinder
docker compose up -d db
cd backend
./run-java17.sh
```

별도 터미널에서 Agent를 실행한다.

```bash
cd /Users/seob/Desktop/Serinder/.worktrees/langgraph-agent-tools/agent
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
export JAVA_BACKEND_URL=http://localhost:8080
export OPENAI_API_KEY=직접_입력
export OPENAI_CHAT_MODEL=gpt-4o-mini
export PYTHONPATH=src
uvicorn serinder_agent.main:app --reload --port 8200
```

`OPENAI_API_KEY`를 설정하지 않아도 Agent 서버는 실행되며 fallback 라우터로 동작한다. 다만 자연어 라우팅 품질을 확인하려면 키를 설정하는 편이 좋다. 기존 `.env`를 사용할 경우 Agent가 실행되는 디렉터리의 `.env` 또는 저장소 루트의 `.env`를 읽는다.

로그인된 브라우저의 Cookie를 넣어 API를 확인한다. Cookie 값은 터미널 기록이나 문서에 저장하지 않는다.

```bash
curl http://localhost:8200/health

curl -X POST http://localhost:8200/v1/agent/query \
  -H 'Content-Type: application/json' \
  -H 'Cookie: JSESSIONID=로그인_세션_값' \
  -d '{"question":"이번 주 시간표와 Todo 보여줘"}'
```

## 테스트

```bash
cd /Users/seob/Desktop/Serinder/.worktrees/langgraph-agent-tools/agent
.venv/bin/python -m pytest -q
```

테스트는 LLM·Java 서버에 실제 연결하지 않고, 구조화된 LLM 출력과 HTTP transport를 가짜 객체로 대체해 다음을 검증한다.

- 빈 질문 거부
- 오늘·내일·이번 주 날짜 범위
- Java API Cookie 전달
- LLM intent 결과에 따른 LangGraph 도구 분기
- LLM 실패 시 fallback
- 지원하지 않는 질문에서 Java API 미호출
- FastAPI의 인증 Cookie 검사

## 아직 하지 않는 것

- 공지 원문 검색과 RAG 답변
- 공지 상세 조회 전용 도구
- 일정 충돌·빈 시간 계산
- Todo·일정 생성, 수정, 삭제
- 외부 웹 검색
- Agent 장기 메모리와 대화 이력 저장

이 항목들은 1차 두 도구가 안정화된 다음 별도의 그래프 노드와 사용자 승인(HITL) 흐름으로 추가하는 것이 안전하다.
