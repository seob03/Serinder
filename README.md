# 세린더 (Serinder)

세린더는 eCampus에서 내려받은 ICS 수업 일정과 개인 할 일을 한 달력에서 관리하는 로컬 실행형 MVP입니다. 일정 재가져오기 시 원본 변경을 병합하면서 사용자가 기록한 완료 상태와 메모를 유지합니다.

## 준비물

- Java 21
- Node.js 20 이상과 npm
- Docker 및 Docker Compose
- E2E 테스트용 Playwright Chromium (`cd frontend && npx playwright install chromium`)

## 로컬 실행

저장소 루트에서 PostgreSQL을 시작합니다.

```bash
docker compose up -d db
```

첫 번째 터미널에서 백엔드를 실행합니다.

```bash
cd backend
./mvnw spring-boot:run
```

두 번째 터미널에서 프론트엔드를 실행합니다. Vite가 `/api` 요청을 `http://localhost:8080`으로 전달합니다.

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

브라우저에서 `http://127.0.0.1:5173`을 엽니다. 종료 후 데이터베이스 컨테이너는 `docker compose down`으로 내릴 수 있으며, 저장 데이터까지 지우려면 `docker compose down -v`를 사용합니다.

## 환경 변수

백엔드는 다음 값을 지원합니다. 지정하지 않으면 Compose의 로컬 기본값을 사용합니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `DB_URL` | `jdbc:postgresql://localhost:5432/serinder` | PostgreSQL JDBC URL |
| `DB_USER` | `serinder` | 데이터베이스 사용자 |
| `DB_PASSWORD` | `serinder` | 데이터베이스 비밀번호 |
| `CALENDAR_SUBSCRIPTION_ENCRYPTION_KEY` | 로컬 개발 전용 키 | ICS URL AES-256-GCM 암호화 키(Base64 인코딩한 32바이트). 운영에서는 반드시 고유 키로 교체 |
| `CALENDAR_SUBSCRIPTION_REFRESH_INTERVAL_MS` | `3600000` | 활성 ICS 구독 자동 갱신 간격(밀리초) |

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
- 가져온 일정의 제목·시간·강좌 등 원본 필드는 읽기 전용입니다. 완료 상태와 개인 메모만 사용자가 변경할 수 있습니다.
- 빈 캘린더를 다시 가져와 기존 일정을 한꺼번에 보관 처리하는 동작은 거부됩니다.

## MVP 범위 밖

- 학교 포털 직접 로그인, 자동 동기화, 주기적 백그라운드 가져오기
- 이메일 인증·비밀번호 재설정·소셜 로그인
- 일정 공유, 팀 협업, 알림, 반복 개인 할 일
- 모바일 전용 내비게이션과 네이티브 앱
- 다중 캘린더 공급자 및 외부 캘린더로 내보내기
- 운영 배포, 관측성 대시보드, 백업·복구 자동화
