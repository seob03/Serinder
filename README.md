# 세린더 (Serinder)

세린더는 eCampus 일정과 학습 자료, 개인 할 일을 함께 관리하는 로컬 실행형 서비스입니다. 세종대학교 계정으로 일회성 동기화를 실행하면 일정은 캘린더에 반영하고 공지·과제·퀴즈·온라인 강의 본문은 pgvector에 저장합니다. 현재 Serinder AI 화면은 별도 RAG 화면이 아니라 Python LangGraph Agent를 통해 공지 목록과 시간표·Todo를 읽기 전용으로 조회합니다.

## 준비물

- Java 17
- Node.js 20 이상과 npm
- Docker 및 Docker Compose
- E2E 테스트용 Playwright Chromium (`cd frontend && npx playwright install chromium`)

## 로컬 실행

저장소 루트에서 PostgreSQL과 로컬 Agent 추적용 Phoenix를 시작합니다.

```bash
docker compose up -d db phoenix
```

저장소 루트에서 로컬 환경 파일을 준비합니다. `.env`는 Git에서 제외됩니다.
파일을 연 뒤 `OPENAI_API_KEY=` 뒤에 자신의 키를 직접 입력하고,
`SPRING_AI_MODEL_EMBEDDING`과 `SPRING_AI_MODEL_CHAT`을 모두 `openai`로
변경합니다.

```bash
cp .env.example .env
```

첫 번째 터미널에서 Java 17로 백엔드를 실행합니다. Spring Boot가 저장소 루트의
`.env`를 자동으로 읽습니다.

```bash
cd backend
./run-java17.sh
```

로컬 개발 중 반복 로그인을 생략하려면 `.env`에 가입한 이메일을 추가하고
백엔드를 개발용 스크립트로 실행합니다. 이 스크립트는 `dev` 프로필과 자동
로그인 옵션을 함께 활성화합니다. 요청이 localhost에서 들어올 때만 해당
계정을 사용합니다.

```properties
SERINDER_DEV_AUTO_LOGIN_EMAIL=가입한 이메일
```

```bash
cd backend
./run-dev.sh
```

OpenAI 키 없이 실행하려면 `.env`에서 `SPRING_AI_MODEL_EMBEDDING`과
`SPRING_AI_MODEL_CHAT`을 `none`으로 설정합니다. 이 경우 캘린더와 Todo,
eCampus 일정 동기화는 실행할 수 있지만, 새 학습 자료의 벡터 저장은 부분
실패로 표시되고 Serinder AI 답변은 사용할 수 없습니다.

두 번째 터미널에서 프론트엔드를 실행합니다. Vite가 `/api` 요청을 `http://localhost:8080`으로 전달합니다.

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

브라우저에서 `http://127.0.0.1:5173`을 엽니다. 종료 후 데이터베이스 컨테이너는 `docker compose down`으로 내릴 수 있으며, 저장 데이터까지 지우려면 `docker compose down -v`를 사용합니다.

세 번째 터미널에서 Python Agent를 실행해야 Serinder AI 화면에서 질문할 수 있습니다. 프론트는 기본적으로 `http://localhost:8200`의 Agent를 호출하며, 다른 주소를 사용할 때만 `VITE_AGENT_API_URL`을 지정합니다.

## Python Agent 1차

공지 목록과 시간표·Todo 조회를 담당하는 LangGraph Agent는 별도 Python 서비스로 실행합니다. LLM은 질문을 도구로 라우팅하는 데만 사용하고, 실제 사용자 데이터는 인증된 Java API에서 읽습니다.

```bash
cd agent
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev,observability]'
export JAVA_BACKEND_URL=http://localhost:8080
export PYTHONPATH=src
export SERINDER_PHOENIX_ENABLED=1
export PHOENIX_PROJECT_NAME=serinder-manual-test
export PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006/v1/traces
uvicorn serinder_agent.main:app --reload --port 8200
```

실제 LLM 라우팅을 사용하려면 `OPENAI_API_KEY`와 `OPENAI_AGENT_MODEL`을 설정합니다. `OPENAI_CHAT_MODEL`은 Java 백엔드의 기존 답변 모델과 분리되어 있습니다. 키가 없으면 제한적인 로컬 fallback 라우터로 실행됩니다. 파일별 구조와 Cookie 전달 방식은 [Agent 코드 설명서](agent/README.md)를 참고하세요.

Serinder AI에서 `v3/v4 비교 실행`을 누르면 같은 질문을 두 엔진에 별도 채팅방으로 보내고 하나의 비교 ID를 붙입니다. 결과는 화면에서 나란히 보이며, `http://127.0.0.1:6006`의 `serinder-manual-test` 프로젝트에서 `graph.version`과 `comparison.id`로 필터링할 수 있습니다. 비교 실행은 변경 승인을 이어서 수행하지 않습니다. 나란히 보는 비교 카드는 현재 실행 화면에 유지되고, 새로고침 뒤에는 `[v3]`·`[v4]`로 표시된 개별 채팅방에서 성공 응답을 다시 확인합니다.

## 환경 변수

백엔드는 다음 값을 지원합니다. 지정하지 않으면 Compose의 로컬 기본값을 사용합니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `DB_URL` | `jdbc:postgresql://localhost:5432/serinder` | PostgreSQL JDBC URL |
| `DB_USER` | `serinder` | 데이터베이스 사용자 |
| `DB_PASSWORD` | `serinder` | 데이터베이스 비밀번호 |
| `CALENDAR_SUBSCRIPTION_ENCRYPTION_KEY` | 로컬 개발 전용 키 | ICS URL AES-256-GCM 암호화 키(Base64 인코딩한 32바이트). 운영에서는 반드시 고유 키로 교체 |
| `CALENDAR_SUBSCRIPTION_REFRESH_INTERVAL_MS` | `3600000` | 활성 ICS 구독 자동 갱신 간격(밀리초) |
| `OPENAI_API_KEY` | 없음 | eCampus 자료 임베딩과 Serinder AI 답변에 사용하는 API 키. 로컬 `.env`에만 저장 |
| `SPRING_AI_MODEL_EMBEDDING` | `none` | `openai`로 설정하면 임베딩 모델 활성화 |
| `SPRING_AI_MODEL_CHAT` | `none` | `openai`로 설정하면 답변 모델 활성화 |
| `OPENAI_EMBEDDING_MODEL` | 필수 | 1,536차원 임베딩 모델. 로컬 `.env`에서 지정 |
| `OPENAI_CHAT_MODEL` | 필수 | 읽기 전용 답변 생성 모델. 로컬 `.env`에서 지정 |
| `OPENAI_AGENT_MODEL` | `gpt-5.6-luna` | Python Agent 의도·필드·도구 계획 모델. 로컬 `.env`에서 지정 |
| `OPENAI_CHAT_REASONING_EFFORT` | 필수 | 채팅 모델 추론 수준. Luna의 저지연 기준값은 `none` |
| `JAVA_BACKEND_URL` | `http://localhost:8080` | Python Agent가 호출할 Java 백엔드 주소 |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Python Agent에 접근할 프론트엔드 origin 목록(쉼표 구분) |
| `VITE_AGENT_API_URL` | `http://localhost:8200` | 프론트엔드가 호출할 Python Agent 주소 |
| `SERINDER_PHOENIX_ENABLED` | 비활성 | `1`이면 Agent 요청 trace를 Phoenix로 전송 |
| `PHOENIX_PROJECT_NAME` | `serinder-manual-test` | Phoenix에서 trace를 모을 프로젝트 이름 |
| `PHOENIX_COLLECTOR_ENDPOINT` | `http://127.0.0.1:6006/v1/traces` | Phoenix OTLP HTTP 수집 주소 |
| `SERINDER_PHOENIX_CAPTURE_CONTENT` | 비활성 | `1`일 때만 질문·응답 원문 수집. 로컬 디버깅 외에는 비권장 |
| `ECAMPUS_PORTAL_LOGIN_PAGE_URL` | 세종 포털 로그인 페이지 | 포털 로그인 준비 URL |
| `ECAMPUS_PORTAL_LOGIN_ACTION_URL` | 세종 포털 로그인 처리 페이지 | 포털 로그인 Form 전송 URL |
| `ECAMPUS_PORTAL_REDIRECT_URL` | 빈 값 | 포털의 `rtUrl` 값. 필요할 때 환경별로 설정 |
| `ECAMPUS_SSO_URL` | 집현캠퍼스 `/sso/sso.php` | Moodle 세션 발급 SSO URL |
| `ECAMPUS_EXPORT_URL` | 집현캠퍼스 캘린더 내보내기 페이지 | 자동 ICS export 진입점 |
| `ECAMPUS_DASHBOARD_URL` | 집현캠퍼스 대시보드 | 강좌와 학습 자료 수집 시작점 |

운영 환경에서는 기본 자격 증명을 사용하지 마세요.

## 검증

백엔드 전체 검증은 Docker가 실행 중인 환경에서 수행합니다. 저장소의 Maven Wrapper가 단위, MVC, 저장소, 마이그레이션 및 Testcontainers 테스트를 실행합니다.

```bash
cd backend
./mvnw clean verify
```

프론트엔드 컴포넌트 테스트와 프로덕션 빌드는 다음과 같습니다.

```bash
cd frontend
npm ci
npm run test:run
npm run build
```

E2E 테스트는 위의 데이터베이스·백엔드·프론트엔드 서버를 모두 실행한 상태에서 별도 터미널로 수행합니다. 공유 로컬 데이터베이스의 충돌을 피하려고 Chromium 한 개 워커만 사용합니다.

```bash
cd frontend
npm run e2e
```

## 보안과 가져오기 제한

- 인증은 브라우저 세션 쿠키(`JSESSIONID`)를 사용합니다. 쿠키는 `HttpOnly`, `SameSite=Lax`이며 로그인 시 세션 ID가 교체되고 로그아웃 시 폐기됩니다.
- 상태 변경 요청은 `XSRF-TOKEN` 쿠키와 `X-XSRF-TOKEN` 헤더를 사용하는 CSRF 검증을 거칩니다.
- ICS 파일은 최대 5MB이며 한 번에 최대 5,000개 이벤트를 처리합니다.
- ICS 구독 URL은 HTTPS 공개 호스트만 허용하고 AES-256-GCM으로 암호화해 저장합니다. 리다이렉트는 따르지 않으며 응답 본문도 5MB로 제한합니다.
- 가져온 일정의 제목·시간·강좌 등 원본 필드는 읽기 전용입니다. 완료 상태, 중요 표시와 강좌 색상만 사용자가 변경할 수 있습니다.
- 빈 캘린더를 다시 가져와 기존 일정을 한꺼번에 보관 처리하는 동작은 거부됩니다.
- 세종대학교 학번과 비밀번호는 일회성 동기화 요청 동안에만 사용하며 DB에 저장하지 않습니다. 포털·SSO·Moodle 쿠키도 동기화가 끝나면 메모리에서 폐기합니다.
- eCampus 쿠키, 비밀번호와 토큰 값은 로그에 기록하지 않습니다. 일정과 학습 자료 수집 중 한쪽만 실패하면 성공한 결과를 보존하고 응답을 부분 성공으로 표시합니다.
- RAG 검색 SQL은 현재 로그인한 사용자 ID를 문서와 청크 양쪽에 적용합니다. 질문과 답변은 영구 저장하지 않으며 출처 링크는 검색 결과에서 서버가 구성합니다.

## MVP 범위 밖

- 세종 포털 자격 증명을 장기 저장하는 주기적 eCampus 백그라운드 동기화
- AI가 일정이나 Todo를 생성·수정·삭제하는 Agent 기능
- 이메일 인증·비밀번호 재설정·소셜 로그인
- 일정 공유, 팀 협업, 알림, 반복 개인 할 일
- 모바일 전용 내비게이션과 네이티브 앱
- 다중 캘린더 공급자 및 외부 캘린더로 내보내기
- 운영 배포, 관측성 대시보드, 백업·복구 자동화
