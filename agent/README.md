# Serinder LangGraph Agent

Serinder의 Python Agent는 수동 테스트를 위해 **Graph v3와 v4 실행 경로**를 제공한다. 요청의 `engine` 값으로 경로를 고르며 기본값은 v3다. 데이터와 권한의 기준은 로그인된 사용자의 Java 백엔드다.

외부 API는 별도 버전 접두사 없이 `/agent/*` 경로를 사용한다. 비교 실행은 동일한 `comparisonId`를 가진 v3·v4 요청 두 개를 생성한다.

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
pip install -e '.[dev,observability]'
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

## Graph v4 요청 해석 실험

v4는 실행 workflow는 그대로 두고, 최초 자연어 해석기만 `V4_INTERPRETATION_MODE`로 고른다. 기본값은 `legacy`다. `atomic`은 `InterpretationOutput`의 제한된 kind·status로 구조화하고, 단일 요청만 기존 workflow에 넘긴다. 범위 밖·복합 요청은 쓰기 없이 멈추며, 혼합 요청은 가능한 부분만 진행할지 확인한 뒤 별도의 변경 승인을 받는다. 기존 대기 요청은 저장된 해석 단계로 재개된다.

```bash
# 기존 동작 유지
V4_INTERPRETATION_MODE=legacy uvicorn serinder_agent.main:app --reload --host 127.0.0.1 --port 8200
# 수동 테스트용 atomic 해석 활성화
V4_INTERPRETATION_MODE=atomic uvicorn serinder_agent.main:app --reload --host 127.0.0.1 --port 8200
```

평가 fixture는 60개 기본 문장과 의미 보존 변형 2개씩, 총 180개 질문이다. 먼저 12개 질문(4개 기본 문장 × 3변형)을 2회씩 smoke로 돌린다. 아래 명령에서 `--allow-llm`이 없으면 호출 수만 출력하고 모델을 호출하지 않는다. 실행은 업무 백엔드를 구성하지 않으므로 사용자 데이터를 읽거나 쓰지 않는다. 결과 JSON·Markdown에는 질문·응답 원문과 키·쿠키를 저장하지 않는다.

```bash
cd /Users/seob/Desktop/Serinder/agent
PYTHONPATH=src ./.venv/bin/python scripts/evaluate_v4_interpretation.py --limit 4 --repeats 2 --seed 42
# 비용을 확인한 뒤에만 유료 호출 48회 smoke
PYTHONPATH=src ./.venv/bin/python scripts/evaluate_v4_interpretation.py \
  --limit 4 --repeats 2 --seed 42 --allow-llm \
  --output evaluations/v4-interpretation-smoke.json
# smoke 정상 후 본 평가: 양쪽 parser 합계 1,800회 호출
PYTHONPATH=src ./.venv/bin/python scripts/evaluate_v4_interpretation.py \
  --repeats 5 --seed 42 --allow-llm \
  --output evaluations/v4-interpretation-full.json
```

두 경로는 동일한 모델·추론 설정·기준 시각을 사용하고 호출 순서를 교차한다. `seed`는 순서만 고정하며 모델 출력을 결정적으로 만들지는 않는다. 정답률, 오거절·오수용률, 반복·표현 변형 일관성, 필드 정확도, 재시도·오류율, p50/p95, 토큰을 별도 보고한다. Phoenix 사용 시 `graph.version=v4` 아래 `parser.version`, `interpretation.status`, `operation_kinds`, `case_id`, `repeat`로 비교한다. 입력·출력·캐시 토큰과 지연은 평가 span과 atomic 수동 요청 span에 기록된다.

전환 전에는 핵심 시간표 배치 변형 전부 정답, 범위 밖·혼합 요청의 무승인 쓰기 0건, 기존 단일 기능 정답률 저하 없음, 오거절률 감소를 확인한다. 지연·토큰이 기준선보다 10% 이상 증가하면 자동 전환하지 않는다. 목표 충족 시 `V4_INTERPRETATION_MODE=atomic`으로 재시작하고, 문제 시 `legacy`로 되돌린다. 동일 채팅방의 생성→승인→배치→승인, 누락값 추가 입력, 범위 확인→변경 승인, 취소 및 이전 대기 요청 재개는 프론트에서 수동 확인한다. 평가를 실행하지 않은 상태에서는 개선 수치나 배포 전환을 주장하지 않는다.

## Phoenix 추적

Phoenix는 점수를 높이는 도구가 아니라, 목표 생성·LLM 호출·도구 실행·HITL·저장 검증 중 어디서 실패했는지 확인하는 로컬 추적 도구다. 저장소 루트에서 `docker compose up -d phoenix`로 실행하고 `http://127.0.0.1:6006`에서 확인한다.

프론트 수동 테스트를 추적하려면 Agent 서버 자체에 추적을 켠다.

```bash
SERINDER_PHOENIX_ENABLED=1 \
PHOENIX_PROJECT_NAME=serinder-manual-test \
PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006/v1/traces \
uvicorn serinder_agent.main:app --reload --host 127.0.0.1 --port 8200
```

비교 실행의 두 trace에는 같은 `comparison.id`와 각각의 `graph.version`이 기록된다. Phoenix에서 `comparison.id`로 한 쌍을 찾고 `graph.version`으로 v3·v4를 구분한다. 질문·응답 원문은 기본적으로 숨긴다.

평가 스크립트도 같은 collector를 사용할 수 있다.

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

로컬 Phoenix에서만 원문이 필요하면 `SERINDER_PHOENIX_CAPTURE_CONTENT=1`을 추가한다.
