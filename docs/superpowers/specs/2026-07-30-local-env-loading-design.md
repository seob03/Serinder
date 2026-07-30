# Serinder 로컬 `.env` 로딩 설계

## 목표

OpenAI API 키와 로컬 실행 설정을 명령줄이나 저장소 설정 파일에 직접 노출하지 않고
Git에서 제외되는 로컬 `.env` 파일로 관리한다.

## 파일과 책임

- `/.env`: 개발자 로컬 비밀값. Git에 포함하지 않는다.
- `/.env.example`: 필요한 변수 이름과 안전한 예시만 제공한다.
- `backend/src/main/resources/application.yml`: Spring Boot의 표준 config import로
  저장소 루트와 백엔드 작업 디렉터리 실행 모두에서 `.env`를 선택적으로 읽는다.
- `backend/run-java17.sh`: Java 17로 백엔드를 실행한다. 비밀값을 직접 읽거나
  출력하지 않고 Spring Boot 설정 로딩에 맡긴다.
- `README.md`: `.env` 준비와 Java 17 실행 방법을 안내한다.

## 설정 값

로컬 `.env`에는 다음 값을 둔다.

```dotenv
OPENAI_API_KEY=
SPRING_AI_MODEL_EMBEDDING=none
SPRING_AI_MODEL_CHAT=none
```

`OPENAI_API_KEY`의 실제 값은 사용자가 로컬 파일에서 직접 입력한다. 예제 파일,
문서, 테스트, 로그에는 실제 키를 기록하지 않는다. 키를 입력한 사용자는 두 모델
값을 `openai`로 변경한다. 빈 키 상태의 기본값은 `none`이므로 로컬 실행과 테스트를
막지 않는다.

## 로딩 방식

Spring Boot의 `spring.config.import`를 사용해 추가 라이브러리 없이 `.env`를
properties 형식으로 읽는다. 다음 두 실행 위치를 지원한다.

- 저장소 루트에서 실행: `./.env`
- `backend` 디렉터리에서 실행: `../.env`

파일은 선택 사항이다. `.env`가 없으면 기존처럼 OpenAI 모델이 비활성화된 상태로
애플리케이션이 실행된다.

## 보안

- 기존 `.gitignore`의 `.env`, `.env.*`, `!.env.example` 규칙을 유지한다.
- 실제 API 키를 저장소 파일이나 명령줄 예시에 넣지 않는다.
- 애플리케이션 로그에서 환경 변수 값이나 전체 설정을 출력하지 않는다.
- `.env.example`에는 빈 값 또는 명백한 placeholder만 둔다.

## 검증

- `.env`와 변형 파일이 Git에서 무시되는지 확인한다.
- `.env.example`은 추적 가능한지 확인한다.
- 테스트용 가짜 키를 가진 `.env`가 Spring Environment에 로딩되는지 검증한다.
- `.env`가 없어도 애플리케이션 설정이 정상적으로 로딩되는지 검증한다.
- 전체 백엔드 테스트를 Java 17에서 실행한다.
