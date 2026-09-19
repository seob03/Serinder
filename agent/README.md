# Serinder LangGraph Agent

Serinder의 Python Agent 오케스트레이터다. LLM은 질문을 `intent`·`toolCandidates`·`operation`·필드로 구조화하고, 결정론적 Tool-CRAG가 후보 도구와 계약을 검증한 뒤 LangGraph가 조회·승인·쓰기 순서를 실행한다. 데이터와 권한의 기준은 인증된 Java 백엔드다.

## 지원 도구

| 구분 | 도구 |
| --- | --- |
| 공지 | `academic_list`, `academic_search`, `academic_detail` |
| 과목·상태 | `course_context`, `sync_status` |
| 일정 조회 | `planner_query`, `deadline_summary`, `schedule_analysis` |
| Todo 대상 확인·변경 | `todo_resolve`, `todo_mutation`, `schedule_mutation` |

기존 프론트와 호환하기 위해 `get_notice_list`, `get_planner_items` 별칭도 유지한다. 강의계획서에서 시험 날짜를 읽는 `assessment_dates`는 현재 범위에서 제외한다.

## 실행 흐름

라우터의 `toolCandidates`는 LLM이 제안한 도구 이름 목록이고, `operation`은 Todo의
`create`·`update`·`delete` 또는 시간표의 `place`·`move`·`resize`·`remove` 작업이다.
`mutationDomain`은 Todo 메타데이터 변경과 시간표 위치·길이 변경을 구분한다.
few-shot 출력이 날짜·라우팅 문구를 `todoQuery`에 섞거나 generic 공지 단서를 반환하면
최대 한 번 LLM repair를 거친 뒤 Tool-CRAG가 후보를 검증한다. Tool-CRAG는 후보를
실행 가능한 `toolPlan`으로 바꾼다. `todo_delete` 의도에서
작업 유형이 누락돼도 `create`로 추정하지 않고, `delete`로 보정하거나 필드 확인을 요청한다.
Todo 수정·삭제는 단서가 없어도 `todo_resolve`가 후보 첫 페이지를 반환한 뒤 선택을 요청하며,
선택 전에는 `todo_mutation`을 호출하지 않는다.

```mermaid
flowchart TD
    U[질문] --> P[LLM 의도·필드 추출]
    P --> C[Tool-CRAG 계약·필드 검증]
    C -->|누락| H[HITL 질문]
    H --> L[LLM HITL 재해석]
    L --> C
    C -->|조회| R[독립 도구 병렬·의존 도구 순차 실행]
    R --> V[근거·결과 검증]
    V --> A[응답]
    C -->|Todo 수정·삭제| T[실제 Todo 후보 검색]
    T -->|후보 선택 HITL| D[변경 초안]
    C -->|쓰기| D[변경 초안]
    D --> Y{사용자 승인}
    Y -->|거절| A
    Y -->|승인| W[Todo·시간표 순차 저장]
    W --> S[저장 결과 검증]
    S --> A
```

`POST /v1/agent/query`는 브라우저의 `Cookie` 헤더만 인증 경계로 사용한다. 쓰기 요청에는 Cookie의 URL-디코딩한 `XSRF-TOKEN`을 `X-XSRF-TOKEN` 헤더로 전달하고, Cookie와 CSRF 값은 상태·도구 인자·로그에 넣지 않는다. `threadId`를 유지하면 MessagesState와 `MemorySaver`가 HITL 후속 답변을 같은 실행 계획에 이어 붙인다.

## 빠른 시작

```bash
cd /Users/seob/Desktop/Serinder/agent
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
export JAVA_BACKEND_URL=http://localhost:8080
export OPENAI_API_KEY=직접_입력
export OPENAI_AGENT_MODEL=gpt-5.6-luna
export PYTHONPATH=src
uvicorn serinder_agent.main:app --reload --host 127.0.0.1 --port 8200
```

Agent 라우터 기본 모델은 `gpt-5.6-luna`이며, 라우팅 요청과 HITL 재해석 요청 모두
`function_calling` 구조화 출력과 `reasoning_effort=none`으로 실행한다. 두 요청은 서로 다른
Pydantic schema(`LLMRouteDecision`, `HITLReinterpretation`)를 사용하므로 runnable도 분리한다.
공지·일정 조회와 Todo 변경 계획을 빠르게 분류하기 위한 설정이다. `OPENAI_AGENT_MODEL`로
다른 모델을 지정하면 해당 모델에는 기존 결정적 `temperature=0` 설정을 사용한다.

키를 설정하지 않으면 제한적인 fallback 라우터로 동작한다. Java 백엔드가 먼저 실행 중이어야 하며, 질문 요청에는 로그인 세션 Cookie가 필요하다.

실행 로그는 `agent-request`, `agent-plan`, `agent-crag`, `agent-execution`, `agent-tool`,
`agent-backend`, `agent-backend-http`, `agent-hitl`, `agent-verify`, `agent-response` 순서로
질문·선별 도구·제외 도구·의존성·백엔드 경로·결과를 확인할 수 있다. 세션 Cookie와 CSRF 값은 기록하지 않는다.
HITL 답변이 들어오면 `agent-hitl stage=reinterpret` 로그에서 LLM 재해석 시작·성공 또는
fallback, 대상 필드와 남은 필드를 확인할 수 있다. LLM이 일시적으로 실패하거나 오프라인
라우터를 사용하면 기존 결정적 파서가 자동으로 이어받고, 이후에도 Tool-CRAG가 최종 계약을
검증한다.

```bash
curl http://127.0.0.1:8200/health
curl -X POST http://127.0.0.1:8200/v1/agent/query \
  -H 'Content-Type: application/json' \
  -H 'Cookie: JSESSIONID=로그인_세션' \
  -d '{"question":"이번 주 시간표와 Todo 보여줘"}'
```

## 테스트와 그래프 확인

```bash
cd /Users/seob/Desktop/Serinder/agent
./.venv/bin/pytest -q
./.venv/bin/python scripts/render_graph.py
```

상세한 파일별 설명, 각 노드의 입력·출력, 도구 operation별 필수 필드, HITL 재개 JSON, 백엔드 API 매핑은 [Agent 구현 가이드](AGENT_IMPLEMENTATION_GUIDE.md)에 정리했다. Todo 수정·삭제는 `todo_resolve`가 실제 목록을 검색한 뒤 후보를 항상 보여주고, 선택한 항목만 승인 단계로 넘긴다.

이번 HITL 재해석 작업의 파일별 변경 요약은 구현 가이드의 `파일별 변경 요약` 절에서
확인할 수 있다.

## Phoenix로 v3 평가 추적

Arize Phoenix는 로컬에서 무료로 실행할 수 있다. 점수를 직접 올리는 도구가 아니라,
한 케이스 안에서 목표 생성·LangGraph 노드·LLM 호출·도구 호출 중 어디서 흐름이
끊겼는지 확인하는 용도다. 기본 설정은 질문·응답 본문과 이미지·임베딩을 숨기고,
실행 구조와 `case/version/repeat/score/runnerError` 같은 진단 필드만 전송한다.

먼저 선택 의존성을 설치하고 Phoenix 서버를 실행한다.

```bash
cd /Users/seob/Desktop/Serinder/agent
./.venv/bin/pip install -e '.[dev,observability]'

docker run -d --name serinder-phoenix \
  -p 127.0.0.1:6006:6006 \
  -e PHOENIX_TELEMETRY_ENABLED=false \
  -e PHOENIX_ALLOW_EXTERNAL_RESOURCES=false \
  arizephoenix/phoenix:latest
```

브라우저에서 `http://127.0.0.1:6006`을 열고, 먼저 한 문항만 실행한다. 아래 명령은
실제 모델 API를 호출하므로 API 비용이 발생한다.

```bash
SERINDER_PHOENIX_ENABLED=1 \
PHOENIX_PROJECT_NAME=serinder-v3-DC01 \
PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006/v1/traces \
./.venv/bin/python scripts/evaluate_graph_v3_e2e.py \
  --mode run --allow-llm --versions v3 --cases DC01 \
  --output evaluations/phoenix-v3-DC01.json
```

Phoenix에서 `serinder.evaluation.case` 트레이스를 열면 해당 문항의 하위
LangGraph/LLM spans를 함께 볼 수 있다. 실패 문항은
`serinder.evaluation.runner_error`, `failure_codes`, `typed_plan_observed`,
`compile_observed`로 필터링한다. 질문과 응답 원문까지 로컬 Phoenix에 기록하려는
경우에만 `SERINDER_PHOENIX_CAPTURE_CONTENT=1`을 추가한다. Phoenix를 외부 주소에
노출할 때는 반드시 인증과 보관 정책을 별도로 설정한다.
