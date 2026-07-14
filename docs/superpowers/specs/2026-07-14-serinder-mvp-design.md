# 세린더 MVP 설계

## 1. 목적

세린더(세종캘린더)는 세종대학교 eCampus에서 내보낸 ICS 일정을 강좌별 월간 캘린더와 오늘 할 일 목록으로 정리하는 학생용 웹 서비스다. 사용자는 학교 일정의 완료 여부와 개인 메모를 기록하고, 원하는 날짜에 개인 할 일을 자유롭게 추가할 수 있다.

MVP의 성공 기준은 다음 핵심 흐름이 안정적으로 동작하는 것이다.

1. 사용자가 일반 이메일과 비밀번호로 가입하고 로그인한다.
2. eCampus에서 받은 ICS 파일을 업로드한다.
3. 강좌별 색상이 적용된 일정을 월간 캘린더에서 확인한다.
4. 오늘 할 일을 완료 처리하고 학교 일정에 개인 메모를 남긴다.
5. 개인 할 일을 자유롭게 생성, 수정, 삭제한다.
6. 같은 ICS 또는 갱신된 ICS를 다시 업로드해도 중복이 생기지 않고 기존 완료 상태와 메모가 유지된다.

## 2. MVP 범위

### 포함

- 일반 이메일 및 비밀번호 회원가입, 로그인, 로그아웃
- 세션 쿠키 기반 인증
- ICS 파일 수동 업로드
- ICS 일정의 강좌별 분류와 색상 표시
- 데스크톱 중심 월간 캘린더
- 오늘 할 일 목록과 진행률
- 학교 일정의 완료 처리 및 개인 메모
- 개인 할 일 생성, 수정, 삭제, 완료 처리
- 강좌별 필터와 색상 변경
- ICS 재업로드 시 원본 일정 갱신 및 사용자 상태 보존
- 가져오기 이력과 결과 요약

### 제외

- 캘린더 URL을 이용한 자동 동기화
- 이메일 소유 인증과 비밀번호 재설정 메일
- Google, Kakao 등 소셜 로그인
- 모바일 우선 최적화
- 알림, 푸시, 외부 캘린더 내보내기

모바일에서는 기본 기능이 깨지지 않는 반응형 화면만 제공한다. URL 자동 동기화와 이메일 인증은 다음 단계에서 추가한다.

## 3. 기술 구성

### 프런트엔드

- React
- TypeScript
- Vite
- 데스크톱 우선 반응형 레이아웃
- 서버 API를 단일 데이터 원본으로 사용

### 백엔드

- Spring Boot
- Java 21
- Spring MVC
- Spring Security
- Spring Data JPA
- Bean Validation
- PostgreSQL

### 인증

이메일과 비밀번호로 가입한다. MVP에서는 이메일 인증 없이 즉시 계정을 활성화한다. 비밀번호는 Spring Security `PasswordEncoder`로 단방향 해시하여 저장한다.

로그인 상태는 Spring Security의 서버 세션과 HttpOnly 쿠키로 유지한다. 프런트엔드는 인증 토큰을 JavaScript 저장소에 보관하지 않는다. 상태 변경 요청은 CSRF 보호를 적용한다. 운영 환경에서는 Secure 쿠키와 HTTPS를 필수로 사용한다.

## 4. 시스템 경계

프런트엔드는 화면 표현, 사용자 입력, 낙관적 UI 피드백을 담당한다. 백엔드는 인증, 사용자 데이터 격리, ICS 검증과 파싱, 병합 규칙, 영속화를 담당한다. PostgreSQL이 일정과 사용자 상태의 최종 데이터 원본이다.

개발 환경에서는 Vite 개발 프록시가 `/api` 요청을 Spring Boot로 전달한다. 운영 환경에서는 정적 프런트엔드와 API를 같은 사이트 출처로 제공해 세션 쿠키와 CSRF 구성을 단순하게 유지한다.

백엔드의 주요 모듈은 다음과 같이 분리한다.

- `auth`: 가입, 로그인, 로그아웃, 현재 사용자
- `calendarimport`: 파일 검증, ICS 파싱, 가져오기 이력
- `event`: 학교 원본 일정 조회와 병합
- `eventstate`: 완료 상태와 개인 메모
- `todo`: 개인 할 일 관리
- `course`: 강좌 분류, 필터, 표시 색상

ICS 라이브러리는 `calendarimport` 내부 어댑터 뒤에 둔다. 라이브러리를 변경해도 서비스 계층의 병합 규칙과 API 계약은 바뀌지 않게 한다.

## 5. 데이터 모델

### User

- `id`
- `email` — 소문자로 정규화, 고유 값
- `password_hash`
- `email_verified` — MVP에서는 `false`
- `created_at`, `updated_at`

### Course

- `id`, `user_id`
- `name`
- `color`
- `created_at`, `updated_at`

사용자와 정규화한 강좌명 조합은 고유하다. ICS `CATEGORIES`의 첫 번째 값을 강좌명으로 사용하고, 없으면 `미분류` 강좌로 넣는다.

### ImportedEvent

- `id`, `user_id`, `course_id`
- `source_uid`
- `summary`, `description`
- `starts_at`, `ends_at` — `ends_at`은 없을 수 있음
- `source_last_modified`
- `source_status` — `ACTIVE` 또는 `ARCHIVED`
- `last_seen_import_id`
- `created_at`, `updated_at`

사용자와 `source_uid` 조합은 고유하다. `starts_at`과 `ends_at`은 UTC 기준 시각으로 저장하고 화면에서 `Asia/Seoul`로 변환한다. 날짜만 있는 ICS 항목은 종일 일정으로 별도 표시한다.

### EventState

- `id`, `user_id`, `event_id`
- `completed`
- `completed_at`
- `note`
- `created_at`, `updated_at`

한 사용자 일정당 상태는 하나만 존재한다. 학교 원본과 별도 테이블에 저장해 재가져오기가 사용자 상태를 덮어쓰지 못하게 한다.

### PersonalTodo

- `id`, `user_id`
- `title`, `note`
- `due_at`
- `all_day`
- `completed`, `completed_at`
- `created_at`, `updated_at`

개인 할 일은 제목, 날짜와 시간, 메모를 자유롭게 수정할 수 있다.

### ImportHistory

- `id`, `user_id`
- `original_filename`
- `status` — `PROCESSING`, `SUCCEEDED`, `FAILED`
- `created_count`, `updated_count`, `archived_count`, `skipped_count`
- `error_summary`
- `imported_at`

ICS 원문 파일과 사용자의 로컬 파일 경로는 저장하지 않는다.

## 6. ICS 가져오기와 병합

1. 서버가 인증 사용자, 확장자, 콘텐츠 형식, 파일 크기를 검증한다.
2. 캘린더를 파싱하고 각 VEVENT를 내부 명령 객체로 정규화한다.
3. `DTSTART`, `DTEND`, `LAST-MODIFIED`의 시간대와 UTC 표기를 해석한다.
4. 강좌를 `CATEGORIES`에서 찾고, 새 강좌에는 충돌이 적은 기본 색상을 배정한다.
5. 사용자 ID와 `UID` 조합으로 기존 학교 일정을 찾는다.
6. 새 `UID`는 생성하고 기존 `UID`는 학교 원본 필드만 갱신한다.
7. 완료 여부, 완료 시각, 개인 메모는 변경하지 않는다.
8. 수동 업로드 파일을 사용자의 현재 eCampus 일정 스냅샷으로 취급한다. 새 파일에 없는 기존 `ACTIVE` 학교 일정은 삭제하지 않고 `ARCHIVED`로 바꾼다. 보관된 `UID`가 이후 파일에 다시 나타나면 `ACTIVE`로 복원한다.
9. VEVENT가 하나도 없는 파일은 실수로 전체 일정을 보관 처리하지 않도록 거절한다.
10. 성공 시 생성, 변경, 보관, 복원, 건너뜀 개수를 반환한다.

현재 eCampus 샘플은 `UID`, `SUMMARY`, `DTSTART`, `DTEND`, `CATEGORIES`, `LAST-MODIFIED`를 제공하고 완료 여부는 제공하지 않는다. 그러므로 완료 상태는 전적으로 세린더가 관리한다.

전체 파일이 ICS 구조가 아니거나 캘린더 자체가 손상되면 아무 일정도 저장하지 않는다. 정상 캘린더 안의 개별 VEVENT에 `UID` 또는 시작 시각이 없으면 해당 항목만 건너뛰고 결과에 이유를 포함한다. 데이터베이스 처리 중 오류가 발생하면 해당 가져오기 트랜잭션 전체를 되돌린다.

같은 파일을 반복 업로드해도 사용자와 `UID` 고유 제약 및 멱등 병합으로 중복이 생기지 않는다. eCampus에서 일부 기간만 내보낸 파일을 올리면 해당 파일을 현재 스냅샷으로 간주하므로, 업로드 결과 화면에서 기존 활성 일정이 보관될 개수를 명확히 안내한다.

## 7. 화면 설계

### 인증 화면

가입과 로그인을 한 화면의 명확한 탭 또는 별도 경로로 제공한다. 가입은 이메일, 비밀번호, 비밀번호 확인을 받는다. 이메일 중복, 비밀번호 정책, 잘못된 로그인 정보를 필드 가까이 안내한다.

### 빈 상태와 일정 가져오기

로그인 후 일정이 없으면 ICS 파일을 끌어놓거나 선택할 수 있는 시작 화면을 보여준다. 파일 업로드 전 형식과 제한을 안내하고, 완료 후 생성, 변경, 건너뜀 결과를 요약한다.

### 데스크톱 대시보드

승인된 균형형 레이아웃을 사용한다.

- 상단: 세린더 로고, 일정 가져오기, 사용자 메뉴
- 왼쪽: 캘린더·전체 할 일·완료 일정 보기, 강좌별 필터와 색상
- 중앙: 월간 캘린더와 월 이동, 오늘 이동
- 오른쪽: 선택 날짜의 할 일, 완료 진행률, 빠른 개인 할 일 추가

학교 일정과 개인 할 일은 같은 날짜 목록에 표시하되 출처를 구분한다. 캘린더 일정 선택 시 오른쪽 패널에서 학교 일정의 원본 정보, 개인 메모, 완료 상태를 편집한다. 학교 일정의 제목과 마감 시각은 수정할 수 없다.

개인 할 일은 제목, 날짜, 시간, 메모, 완료 상태를 편집하고 삭제할 수 있다. 일정이 겹치면 강좌 색상과 마감 시각을 유지한 채 셀 안에 쌓고, 표시 공간을 넘으면 `외 N개`로 접는다.

## 8. API 계약

### 인증

- `POST /api/auth/signup`
- `POST /api/auth/login`
- `POST /api/auth/logout`
- `GET /api/auth/me`

### 가져오기와 일정

- `POST /api/calendar-imports` — multipart ICS 업로드
- `GET /api/calendar-imports` — 최근 가져오기 결과
- `GET /api/calendar-items?from={instant}&to={instant}&courseIds={ids}&includeCompleted={boolean}`
- `GET /api/events/{eventId}`
- `PATCH /api/events/{eventId}/state`

### 개인 할 일과 강좌

- `POST /api/todos`
- `PATCH /api/todos/{todoId}`
- `DELETE /api/todos/{todoId}`
- `GET /api/courses`
- `PATCH /api/courses/{courseId}`

`calendar-items` 응답은 `IMPORTED_EVENT`와 `PERSONAL_TODO`를 구분하는 `type` 필드를 가진 합집합이다. 캘린더와 오늘 할 일 패널은 이 응답 하나로 같은 기간의 두 종류 항목을 함께 렌더링한다.

모든 사용자 데이터 API는 인증이 필요하다. 저장소 조회에는 현재 사용자 ID를 항상 포함한다. 다른 사용자의 리소스 ID로 접근하면 `404 Not Found`를 반환해 존재 여부를 노출하지 않는다.

오류 응답은 일관된 `code`, 사용자용 `message`, 필드 오류, 개발용 `traceId`를 제공한다. 내부 예외와 스택 추적은 응답에 포함하지 않는다.

## 9. 제한과 오류 처리

- 업로드 파일 최대 크기: 5MB
- 캘린더당 VEVENT 최대 개수: 5,000개
- 잘못된 확장자나 콘텐츠: 저장 없이 거절
- 손상된 캘린더: 저장 없이 거절
- 개별 항목의 필수 값 누락: 건너뛰고 이유 표시
- 세션 만료: 로그인 화면으로 이동하고 가능한 경우 작성 중 입력을 브라우저에 임시 보존
- 서버 오류: 사용자 메시지와 `traceId` 표시
- 가져오기 동시 실행: PostgreSQL 트랜잭션 단위 advisory lock으로 사용자별 한 건만 허용

## 10. 테스트 전략

### 백엔드 단위 테스트

- ICS 줄 접기와 이스케이프 처리
- UTC, TZID, 종일 일정의 서울 시간 변환
- 신규, 변경, 동일, 누락 일정의 병합
- 재가져오기 후 완료 상태와 메모 보존
- 강좌 분류와 기본 색상 배정
- 파일 크기, 이벤트 개수, 필수 값 검증

### 백엔드 통합 테스트

- Testcontainers PostgreSQL을 사용한 JPA와 고유 제약 검증
- 가입, 로그인, 로그아웃, 세션, CSRF 검증
- 사용자 A가 사용자 B의 일정과 할 일에 접근할 수 없는지 검증
- 가져오기 실패 시 트랜잭션 롤백
- 같은 파일 반복 업로드의 멱등성

### 프런트엔드 테스트

- 월 이동과 오늘 이동
- 강좌 필터와 일정 색상
- 완료 처리와 진행률
- 개인 할 일 생성, 수정, 삭제
- 업로드 결과와 오류 표시
- 세션 만료 처리

### 전체 흐름 테스트

Playwright로 다음 흐름을 검증한다.

1. 가입하고 로그인한다.
2. 샘플 ICS를 업로드한다.
3. 월간 캘린더와 오늘 목록에서 일정을 확인한다.
4. 학교 일정을 완료하고 메모를 남긴다.
5. 개인 할 일을 추가한다.
6. ICS를 다시 업로드한다.
7. 중복이 없고 완료 상태와 메모가 유지되는지 확인한다.

## 11. 다음 단계 확장

다음 단계에서는 사용자가 등록한 eCampus 캘린더 URL을 서버에 암호화해 저장하고, Spring 예약 작업으로 주기적으로 가져온다. URL에 포함된 인증 토큰은 API 응답, 로그, 오류 메시지에 노출하지 않는다. 동기화 작업은 멱등하게 실행하고 사용자별 마지막 성공 시각과 오류 상태를 제공한다.

이후 이메일 인증, 비밀번호 재설정, 알림, 모바일 최적화, 외부 캘린더 연동을 독립 기능으로 추가할 수 있다.
