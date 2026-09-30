# Serinder LangGraph Agent

Serinder의 Python Agent는 **Graph v3 단일 실행 경로**를 사용한다. LLM은 목표와 다음 행동의 의미만 선택하고, 도구 매핑·인자 정규화·승인·실행·저장 결과 검증은 코드가 담당한다. 데이터와 권한의 기준은 로그인된 사용자의 Java 백엔드다.

외부 API는 별도 버전 접두사 없이 `/agent/*` 경로를 사용하며, 모든 요청은 Graph v3로 실행된다.

## 실행 구조

```mermaid
flowchart LR
    U[사용자 요청] --> G[GoalPlan]
    G --> A[ActionDecision]
    A --> C[Compiler]
    C --> H{추가 입력·승인 필요?}
    H -->|예| I[HITL interrupt/resume]
    I --> C
    H -->|아니요| E[Tool Execution]
    E --> F[Typed Fact + Provenance]
    F --> P[Progression]
    P -->|다음 행동| A
    P -->|쓰기 완료| R[Read-back 검증]
    R --> O[최종 응답]
    P -->|조회 완료| O
```

- `GoalPlan`: 요청을 독립 목표와 의존 관계로 나눈다.
- `ActionDecision`: 현재 목표와 검증된 Fact를 바탕으로 다음 행동 하나를 선택한다.
- `Compiler`: 허용된 도구·operation·인자 계약으로 변환한다.
- `Execution`: 인증된 백엔드 도구만 호출한다.
- `Progression`: 목표별 성공·실패·의존성 상태를 판정한다.
- `Read-back`: 쓰기 후 실제 저장 상태를 다시 조회해 완료를 검증한다.

## 지원 도구

| 구분 | 도구 |
| --- | --- |
| 공지 | `academic_list`, `academic_search`, `academic_detail` |
| 과목·동기화 | `course_context`, `sync_status` |
| 일정 조회 | `planner_query`, `deadline_summary`, `schedule_analysis` |
| Todo·시간표 변경 | `todo_resolve`, `todo_mutation`, `schedule_mutation` |

Java 백엔드의 `get_notice_list`, `get_planner_items` 등 실제 메서드는 위 도구의 실행 어댑터가 호출한다. 브라우저의 `Cookie`를 인증 경계로 사용하고, 쓰기 요청에는 Cookie의 URL 디코딩된 `XSRF-TOKEN`을 `X-XSRF-TOKEN`으로 전달한다. Cookie와 CSRF 값은 그래프 상태·도구 인자·로그에 저장하지 않는다.

## 실행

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

API 키가 없으면 자연어 계획을 생성할 수 없으므로 요청은 명시적인 오류로 종료한다. v1/v2 그래프나 규칙 기반 라우터로 우회하지 않는다.

```bash
curl http://127.0.0.1:8200/health
curl -X POST http://127.0.0.1:8200/agent/query \
  -H 'Content-Type: application/json' \
  -H 'Cookie: JSESSIONID=로그인_세션' \
  -d '{"question":"이번 주 시간표와 Todo 보여줘"}'
```

## 검증

```bash
cd /Users/seob/Desktop/Serinder/agent
./.venv/bin/pytest -q
./.venv/bin/python scripts/evaluate_graph_v3_e2e.py --mode dry
```

실제 60문항 평가는 유료 모델 호출을 명시적으로 허용해야 한다.

```bash
./.venv/bin/python scripts/evaluate_graph_v3_e2e.py \
  --mode run --allow-llm --versions v3 \
  --output evaluations/v3-run.json
```

## Phoenix 추적

Phoenix는 점수를 높이는 도구가 아니라, 목표 생성·LLM 호출·도구 실행·HITL·저장 검증 중 어디서 실패했는지 확인하는 로컬 추적 도구다.

`agent/.env.phoenix`에 연결 정보를 두면 평가 실행 시 자동으로 읽는다. 이미
프로세스 환경에 설정된 값이 있으면 해당 값이 우선한다.

```dotenv
SERINDER_PHOENIX_ENABLED=1
PHOENIX_PROJECT_NAME=serinder-test
PHOENIX_COLLECTOR_ENDPOINT=https://<phoenix-host>/v1/traces
PHOENIX_API_KEY=<api-key>
```

같은 프로젝트의 trace는 계속 누적된다. 대신 각 평가 suite는 자동 생성된
`evaluation_run_id`와 Phoenix session으로 묶이므로 GUI에서 실행별로 필터링할 수 있다.

```bash
./.venv/bin/python scripts/evaluate_graph_v3_e2e.py \
  --mode run --allow-llm --versions v3 --cases DC01 \
  --output evaluations/phoenix-v3-DC01.json
```

기본값은 질문·응답 원문을 숨긴다. 로컬 Phoenix에서만 원문이 필요하면 `SERINDER_PHOENIX_CAPTURE_CONTENT=1`을 추가한다.
