# Serinder 세종 포털·집현캠퍼스 동기화와 RAG 구조

이 문서는 Serinder의 세종대학교 연동 기능이 학번·비밀번호를 받은 순간부터
일정과 검색 자료를 PostgreSQL/pgvector에 저장하고, 읽기 전용 RAG 답변에
사용하기까지의 전체 흐름을 설명한다.

핵심은 다음 두 가지다.

1. 세종 포털과 집현캠퍼스는 별도 계정으로 로그인하지 않는다. 같은 HTTP
   세션이 포털 쿠키를 받은 뒤 eCampus SSO에 진입해 `MoodleSession`을 받는다.
2. 일정은 ICS를 구조화해서 일반 일정 테이블에 저장하고, 공지·과제 설명 같은
   본문 자료만 임베딩하여 pgvector에 저장한다.

## 1. 전체 구조

```mermaid
flowchart TB
    UI["Serinder 연결 화면<br/>학번 + 비밀번호"]
    API["POST /api/ecampus/sync"]
    PORTAL["세종 포털 로그인<br/>PO1_JSESSIONID + ssotoken"]
    SSO["GET /sso/sso.php<br/>MoodleSession"]
    SESSION["인증된 일회성 HTTP 세션"]

    ICS_PAGE["Moodle 캘린더 내보내기 화면"]
    ICS["ICS 다운로드"]
    EVENT_DB["일정 DB<br/>UID 기준 동기화"]

    DASHBOARD["Moodle dashboard.php"]
    COURSES["현재 보이는 강좌 페이지"]
    ACTIVITY["과제·퀴즈·온라인 강의<br/>공지 목록 → 공지 글"]
    DOCUMENT["CollectedDocument"]
    EMBEDDING["Chunk + Embedding"]
    VECTOR_DB["PostgreSQL + pgvector"]

    UI --> API --> PORTAL --> SSO --> SESSION
    SESSION --> ICS_PAGE --> ICS --> EVENT_DB
    SESSION --> DASHBOARD --> COURSES --> ACTIVITY --> DOCUMENT --> EMBEDDING --> VECTOR_DB
```

두 저장 흐름은 목적이 다르다.

| 데이터 | 원본 | 저장 위치 | 조회 방법 |
|---|---|---|---|
| 마감·시험·온라인 강의 일정 | Moodle ICS | 일반 일정/강좌 테이블 | 날짜·사용자 조건 SQL |
| 공지·과제·퀴즈·온라인 강의 본문 | 인증된 Moodle HTML | `ecampus_documents` | 원문 확인·메타데이터 |
| 검색용 본문 조각 | 위 본문을 분할 | `ecampus_document_chunks` | pgvector 유사도 검색 |

일정처럼 날짜와 사용자가 명확한 구조화 데이터는 Vector Search로 찾지 않는다.
반대로 긴 공지 본문이나 과제 설명은 질문 표현과 원문 표현이 달라도 찾을 수
있도록 임베딩 검색을 사용한다.

## 2. API 진입과 일회성 자격 증명

프론트엔드는 현재 Serinder에 로그인한 사용자의 세션을 사용하면서, 요청
본문에 세종 학번과 비밀번호를 한 번 보낸다.

```http
POST /api/ecampus/sync
Content-Type: application/json

{
  "studentId": "학번",
  "password": "비밀번호"
}
```

백엔드는 Serinder 사용자 ID를 현재 인증 정보에서 찾은 뒤 동기화 서비스에
전달한다. 입력 길이도 제한한다.

- 컨트롤러:
  [EcampusSyncController.java](../../backend/src/main/java/com/serinder/ecampus/EcampusSyncController.java)
- 요청 모델:
  [EcampusSyncRequest.java](../../backend/src/main/java/com/serinder/ecampus/EcampusSyncRequest.java)
- 프론트 API:
  [ecampus.ts](../../frontend/src/api/ecampus.ts)

중요한 보안 경계는 `try-with-resources`다.

```java
try (EcampusHttpSession session =
        authenticator.authenticate(studentId, password)) {
    BranchResult schedules = syncSchedules(userId, session);
    BranchResult documents = syncDocuments(userId, session);
    // 결과 반환
}
```

동기화가 끝나거나 예외가 발생하면 `session.close()`가 호출되고 Cookie Store가
비워진다. 학번·비밀번호와 포털/Moodle 쿠키를 DB에 저장하지 않는다.

- 오케스트레이션:
  [EcampusSyncService.java](../../backend/src/main/java/com/serinder/ecampus/EcampusSyncService.java)
- 일회성 세션:
  [EcampusHttpSession.java](../../backend/src/main/java/com/serinder/ecampus/EcampusHttpSession.java)

## 3. 하나의 HTTP 세션이 필요한 이유

`EcampusHttpSession`은 Java `HttpClient`와 `CookieManager`를 한 쌍으로 묶는다.

```java
cookieManager = new CookieManager(null, CookiePolicy.ACCEPT_ALL);
httpClient = HttpClient.newBuilder()
        .cookieHandler(cookieManager)
        .connectTimeout(connectTimeout)
        .followRedirects(HttpClient.Redirect.NORMAL)
        .build();
```

브라우저도 로그인 과정에서 받은 쿠키를 다음 요청에 자동으로 보낸다. Serinder도
같은 동작을 재현해야 하므로 다음 요청을 전부 같은 객체로 수행한다.

```text
포털 로그인 페이지 GET
→ 포털 로그인 Form POST
→ eCampus SSO GET
→ 캘린더 내보내기
→ Dashboard
→ 강좌/활동 상세 페이지
```

요청마다 새 `HttpClient`를 만들면 앞 단계의 쿠키가 사라져 다음 단계는 로그인
페이지로 되돌아가게 된다.

## 4. 세종 포털 로그인

### 4.1 로그인 Form을 먼저 읽는다

포털 로그인 페이지는 다음 기본 주소를 사용한다.

```text
https://portal.sejong.ac.kr/jsp/login/loginSSL.jsp
```

백엔드는 이 페이지를 GET으로 읽고, `id`와 `password` 입력을 가진 실제 Form을
찾는다. 이렇게 하는 이유는 hidden input과 action 주소가 바뀌어도 HTML에
나타난 실제 값에 맞추기 위해서다.

관찰된 Form 필드는 다음과 같았다.

```text
mainLogin, rtUrl, id, password, chkNos
```

파서는 기존 hidden field를 보존한 뒤 아래 세 값을 현재 요청 값으로 덮어쓴다.

```java
Map<String, String> fields = new LinkedHashMap<>(loginForm.fields());
fields.put("id", studentId);
fields.put("password", password);
fields.put("rtUrl", properties.portalRedirectUrl());
```

Form action은 로그인 페이지와 동일한 origin인지 검사한다. HTML이 악의적이거나
잘못된 외부 주소를 가리켜도 학번·비밀번호를 다른 서버로 보내지 않기 위함이다.

### 4.2 Form POST와 쿠키 검증

Form은 `application/x-www-form-urlencoded`로 인코딩하고 로그인 페이지를
`Referer`로 지정해 POST한다. 리다이렉트는 `HttpClient`가 따라간다.

성공 여부를 HTML 문구 하나로 추측하지 않고, 실제로 필요한 두 쿠키가
생겼는지 확인한다.

```text
PO1_JSESSIONID=true
ssotoken=true
```

- `PO1_JSESSIONID`: 세종 포털 로그인 세션
- `ssotoken`: 세종 서비스 사이에서 SSO 인증을 전달하는 토큰

값 자체는 절대 로그에 남기지 않고 존재 여부만 남긴다.

인증 구현:
[EcampusAuthenticator.java](../../backend/src/main/java/com/serinder/ecampus/EcampusAuthenticator.java)

설정:
[application.yml](../../backend/src/main/resources/application.yml)

> 로컬 커밋 `5f25a47`에는 로그인 페이지 동적 Form 파싱, Java 17 호환 변경,
> 인증 단계별 안전 로그가 포함되어 있다. 해당 커밋을 원격에 반영하기 전의
> 브랜치에서는 같은 파일이 더 단순한 직접 POST 버전으로 보일 수 있다.

## 5. 포털에서 집현캠퍼스로 SSO

포털 로그인에 성공한 같은 세션으로 다음 주소를 GET한다.

```text
https://ecampus.sejong.ac.kr/sso/sso.php
```

실제 브라우저에서 확인한 응답은 다음 형태였다.

```http
HTTP/1.1 303 See Other
Location: https://ecampus.sejong.ac.kr
Set-Cookie: MoodleSession=...
```

Java `HttpClient`는 리다이렉트를 따라 최종 Moodle 페이지까지 이동하고,
`CookieManager`는 중간 응답의 `MoodleSession`을 저장한다.

따라서 SSO 성공 조건은 단순 HTTP 200이 아니라 다음 두 가지다.

1. SSO 요청과 리다이렉트가 HTTP 오류 없이 끝났다.
2. Cookie Store에 `MoodleSession`이 생겼다.

최종 인증 상태는 다음과 같다.

```text
PO1_JSESSIONID + ssotoken
        ↓ GET /sso/sso.php
MoodleSession
        ↓
인증된 Moodle HTML 접근 가능
```

Moodle REST의 `/login/token.php`는 사용하지 않는다. 세종 환경에서는 포털 SSO
리다이렉트 때문에 일반 Moodle ID/PW 토큰 발급 흐름이 정상 동작하지 않았고,
공지는 표준 `mod_forum`도 아닌 커스텀 `ubboard`이기 때문이다.

## 6. 동기화는 일정과 검색 자료 두 갈래다

인증이 한 번 성공하면 `EcampusSyncService`가 같은 세션을 순서대로 재사용한다.

```mermaid
sequenceDiagram
    participant U as User
    participant S as EcampusSyncService
    participant M as Moodle
    participant D as PostgreSQL
    participant O as OpenAI Embedding

    U->>S: 학번/PW로 일회성 동기화
    S->>M: Portal login + SSO
    S->>M: Calendar export
    M-->>S: ICS
    S->>D: UID 기준 일정 upsert
    S->>M: Dashboard/강좌/활동 HTML
    M-->>S: 공지·과제·퀴즈·VOD 본문
    S->>O: 본문 chunk embedding
    O-->>S: 1536차원 vector
    S->>D: document + chunks + vectors
    S-->>U: scheduleCount, documentCount, partial
```

응답 모델은 다음 세 필드다.

```json
{
  "scheduleCount": 24,
  "documentCount": 22,
  "partial": false
}
```

`documentCount`는 새로 임베딩한 문서뿐 아니라 내용이 같아 재사용한 문서도
포함한다.

- 응답 모델:
  [EcampusSyncResponse.java](../../backend/src/main/java/com/serinder/ecampus/EcampusSyncResponse.java)
- 결과 화면:
  [EcampusSyncDialog.tsx](../../frontend/src/import/EcampusSyncDialog.tsx)

## 7. 일정 수집: Moodle Calendar → ICS → 일정 DB

### 7.1 내보내기 Form을 브라우저처럼 제출한다

`EcampusCalendarExportClient`는 단순히 과거에 복사한 authtoken URL을 저장하지
않는다.

1. `/calendar/export.php`를 GET한다.
2. 현재 세션의 `sesskey`와 hidden form 값을 HTML에서 읽는다.
3. Form action이 같은 eCampus origin인지 검사한다.
4. `events[exportevents]=all`, `period[timeperiod]=custom`으로 POST한다.
5. 응답이 5MB 이하이고 `BEGIN:VCALENDAR`로 시작하는지 확인한다.

구현:
[EcampusCalendarExportClient.java](../../backend/src/main/java/com/serinder/ecampus/EcampusCalendarExportClient.java)

이 방식은 브라우저의 “캘린더 내보내기” 버튼을 서버가 HTTP 요청으로 재현하는
것이다. 실제 사람이 버튼을 누를 필요는 없다.

### 7.2 ICS의 일정 기준은 DTSTART

각 `VEVENT`에서 최소한 다음 값을 읽는다.

| ICS 필드 | Serinder 의미 |
|---|---|
| `UID` | 다음 동기화에서 같은 일정인지 판별하는 외부 ID |
| `SUMMARY` | 일정 제목 |
| `DESCRIPTION` | 설명 |
| `DTSTART` | 캘린더에 배치할 날짜/시각 |
| `DTEND` | 종료 시각·마감 계산에 사용할 값 |
| `CATEGORIES` | 강좌 이름 |
| `LAST-MODIFIED` | 원본 수정 시각 |

`DTSTART`가 없는 이벤트는 저장하지 않는다. 제목의 `Progress start`나
`Progress stop`은 별도 상태 필드가 아니라 Moodle이 만든 일정 제목의 일부다.
현재 Serinder는 이름을 해석해 날짜를 바꾸지 않고 각 이벤트의 `DTSTART`를
그대로 배치 기준으로 사용한다.

파서:
[IcsParser.java](../../backend/src/main/java/com/serinder/calendarimport/IcsParser.java)

### 7.3 UID 기준 upsert와 과거 일정 보존

한 번의 ICS 안에서 같은 `UID`는 하나로 정규화한다. DB에서는
`userId + sourceUid`로 기존 일정을 찾아 생성·갱신·복원을 결정한다.

eCampus 자동 동기화는 `MissingEventPolicy.KEEP_MISSING`을 사용한다. 현재
eCampus 화면에서 이전 학기 일정이 사라져도 Serinder에서 이미 가져온 일정을
자동으로 보관 처리하지 않기 위함이다.

구현:

- [CalendarImportService.java](../../backend/src/main/java/com/serinder/calendarimport/CalendarImportService.java)
- [CalendarImportTransactionService.java](../../backend/src/main/java/com/serinder/calendarimport/CalendarImportTransactionService.java)

## 8. 검색 자료 수집: Moodle HTML 크롤링

여기서 “크롤링”은 공개 인터넷을 무작정 도는 검색 로봇이 아니다. 사용자가
일회성으로 인증한 세션과 그 사용자의 권한으로, 정해진 eCampus 페이지 구조만
따라가는 제한된 HTML 수집기다.

구현:
[EcampusContentCollector.java](../../backend/src/main/java/com/serinder/ecampus/rag/EcampusContentCollector.java)

### 8.1 강좌 목록

인증된 세션으로 `dashboard.php`를 가져온 뒤 다음 형태의 링크를 찾는다.

```text
/course/view.php?id={courseId}
```

현재 Dashboard에 노출된 강좌가 수집 대상이다. eCampus가 종강한 과목을
Dashboard에서 숨기면 자동 수집도 그 과목을 새로 발견할 수 없다. 이미
Serinder에 저장한 자료를 즉시 지우지는 않는다.

### 8.2 강좌 페이지에서 직접 수집하는 활동

각 강좌 페이지에서는 다음 세 종류만 직접 발견한다.

| 유형 | URL |
|---|---|
| 과제 | `/mod/assign/view.php?id=...` |
| 퀴즈/시험 | `/mod/quiz/view.php?id=...` |
| 온라인 강의 | `/mod/vod/view.php?id=...` |

강의 교안인 `/mod/resource/view.php`와 `/pluginfile.php`는 RAG 자동 수집
대상에서 제외한다.

### 8.3 공지는 반드시 공지 목록을 거친다

강좌 페이지에서 공지는 글 상세 링크를 바로 수집하지 않는다. 먼저 해당 강좌의
공지 게시판 입구만 찾는다.

```text
/mod/ubboard/view.php?id={boardId}
```

단, URL 모양만 맞는 모든 링크를 입구로 인정하지 않는다. Moodle이 강좌의 실제
활동을 감싸는 `.activity.modtype_ubboard` 요소 내부의 링크만 선택한다.

```java
page.select(".activity.modtype_ubboard a[href*=/mod/ubboard/view.php]")
```

따라서 사이트 공통 메뉴의 `view.php?id=1` 같은 게시판 링크는 요청하지 않는다.

그 공지 목록 HTML을 별도로 요청한 뒤, 그 페이지 안에서만 다음 링크를
공지 글로 인정한다.

```text
/mod/ubboard/article.php?id={boardId}&bwid={articleId}
```

```mermaid
flowchart LR
    COURSE["course/view.php"]
    BOARD["ubboard/view.php<br/>공지 목록"]
    ARTICLE["ubboard/article.php<br/>공지 본문"]
    OTHER["사이드바·공통 영역 article.php"]

    COURSE -->|"게시판 입구만"| BOARD
    BOARD -->|"이 페이지에서만 허용"| ARTICLE
    COURSE -.->|"무시"| OTHER
```

관련 제한은 페이지의 path와 활동 유형을 함께 검사한다.

```java
private boolean allowedOnPage(EcampusSourceType sourceType, URI pageUri) {
    String pagePath = pageUri.getPath();
    if (sourceType == NOTICE) {
        return "/mod/ubboard/view.php".equals(pagePath);
    }
    return "/course/view.php".equals(pagePath);
}
```

파서:
[EcampusCourseParser.java](../../backend/src/main/java/com/serinder/ecampus/rag/parser/EcampusCourseParser.java)

#### 기존 오류의 원인

기존 코드는 강좌 HTML 전체에서 URL이 `/mod/ubboard/view.php`인 링크를
모두 공지 게시판 입구로 수집했다. 그래서 강좌 활동이 아닌 사이트 공통 메뉴의
`view.php?id=1`까지 현재 수업의 공지 게시판으로 오인했다.

그 잘못된 게시판 목록에서 `article.php?id=1&bwid=...` 링크가 발견되었고,
수집기는 그 글을 현재 강좌의 공지라고 생각해 요청했다.

그 링크를 요청하면 정상 공지 HTML 대신 다음 메시지가 내려오는 경우가 있었다.

```text
게시물을 볼 수 있는 권한이 없습니다.
```

정상 공지는 `.ubboard_view` 구조를 갖지만 이 권한 페이지에는 제목/본문
selector가 없어서 `NOTICE_TITLE` 또는 `NOTICE_BODY` 파싱 실패가 발생했고,
전체 동기화 결과가 `partial=true`가 되었다.

이제는 두 단계로 방지한다.

1. 강좌 페이지에서는 `.activity.modtype_ubboard` 안의 공지 게시판 입구만
   수집한다.
2. 강좌 페이지의 `article.php`는 처음부터 활동 목록에 넣지 않는다.
3. 실제 공지 목록에서 발견한 글이라도 권한 없음 문구가 있으면
   `NOTICE_UNAVAILABLE`로 표시하고 실패 수에 넣지 않고 건너뛴다.

권한 페이지 감지:
[UbboardDocumentParser.java](../../backend/src/main/java/com/serinder/ecampus/rag/parser/UbboardDocumentParser.java)

## 9. HTML에서 실제로 저장하는 항목

수집한 링크는 모두 다음 공통 모델로 정규화한다.

```java
record CollectedDocument(
    EcampusSourceType sourceType,
    String externalId,
    String externalCourseId,
    String courseName,
    String title,
    String body,
    URI sourceUrl
) {}
```

모델:
[CollectedDocument.java](../../backend/src/main/java/com/serinder/ecampus/rag/CollectedDocument.java)

외부 ID는 제목이 아니라 URL의 안정적인 식별자로 만든다.

```text
ubboard:article:{id}:{bwid}
assign:{id}
quiz:{id}
vod:{id}
```

제목이나 날짜가 바뀌어도 같은 자료로 갱신하기 위해서다.

### 파서별 selector

| 자료 | 제목 selector | 본문 selector |
|---|---|---|
| 공지 | `.ubboard_view .subject h3` | `.ubboard_view .content .text_to_html` |
| 과제 | `.page-header-headings h1`, `#page-header h1` | `.activity-description`, `.intro`, `#intro` |
| 퀴즈 | 위 제목 selector | `.quizinfo`, `.activity-description`, `.intro` |
| 온라인 강의 | 위 제목 selector | `[role=main] .box.vod_info` |

공통 파서는 script, form, button, 숨김 접근성 텍스트, 첨부 영역,
`pluginfile` 링크 등을 제거한다. 페이지 전체를 통째로 Vector DB에 넣지 않고
실제 본문 selector가 비어 있으면 실패시킨다. 잘못된 메뉴·사용자 이름·페이지
공통 문구가 RAG 자료로 오염되는 것을 막기 위해서다.

파서 코드:

- [AbstractDocumentParser.java](../../backend/src/main/java/com/serinder/ecampus/rag/parser/AbstractDocumentParser.java)
- [AssignmentDocumentParser.java](../../backend/src/main/java/com/serinder/ecampus/rag/parser/AssignmentDocumentParser.java)
- [QuizDocumentParser.java](../../backend/src/main/java/com/serinder/ecampus/rag/parser/QuizDocumentParser.java)
- [OnlineLectureDocumentParser.java](../../backend/src/main/java/com/serinder/ecampus/rag/parser/OnlineLectureDocumentParser.java)

## 10. RAG 저장: 원문 → hash → chunk → embedding → pgvector

### 10.1 내용이 같은 문서는 다시 임베딩하지 않는다

`sourceType`, 강좌, 제목, 본문, URL을 정규화해 SHA-256 hash를 만든다.

```text
기존 문서 없음
→ embedding 생성
→ document + chunks INSERT

기존 문서 있고 hash 동일
→ last_synced_at만 갱신
→ UNCHANGED

기존 문서 있고 hash 다름
→ 새 embedding 생성
→ document UPDATE
→ 기존 chunks 삭제 후 새 chunks INSERT
```

- Hash:
  [DocumentContentHasher.java](../../backend/src/main/java/com/serinder/ecampus/rag/DocumentContentHasher.java)
- 트랜잭션:
  [EcampusDocumentIndexTransaction.java](../../backend/src/main/java/com/serinder/ecampus/rag/EcampusDocumentIndexTransaction.java)

### 10.2 Chunking

기본 설정은 다음과 같다.

```yaml
serinder:
  rag:
    embedding-dimensions: 1536
    chunk-size: 1000
    chunk-overlap: 150
```

본문을 최대 1,000자 단위로 자르되 가능한 경우 문단 경계에서 자르고,
앞뒤 문맥이 끊기지 않도록 150자를 겹친다.

구현:
[DocumentChunker.java](../../backend/src/main/java/com/serinder/ecampus/rag/DocumentChunker.java)

### 10.3 Embedding과 DB 트랜잭션

각 chunk를 OpenAI Embedding Model로 1,536차원 vector로 바꾼다. 차원이
다르거나 `NaN`/무한대 값이 있으면 저장하지 않는다.

한 문서의 다음 작업은 하나의 Spring transaction 안에서 수행한다.

1. 원문 document 저장
2. 기존 chunk 삭제
3. 새 chunk와 vector 저장

그래서 임베딩 중간 실패 시 본문만 바뀌고 vector는 옛날 값으로 남는 상태를
피한다.

색인기:
[EcampusRagIndexer.java](../../backend/src/main/java/com/serinder/ecampus/rag/EcampusRagIndexer.java)

## 11. PostgreSQL/pgvector 테이블

Flyway V15가 `vector` 확장을 활성화하고 두 테이블을 만든다.

```text
ecampus_documents
├── user_id
├── external_course_id / course_name
├── source_type / external_id
├── title / body / source_url
├── content_hash
└── last_synced_at

ecampus_document_chunks
├── document_id / user_id
├── chunk_index
├── content
└── embedding vector(1536)
```

`user_id + source_type + external_id` 조합은 문서별로 유일하다.
vector에는 HNSW cosine index가 생성된다.

- 스키마:
  [V15__create_ecampus_rag_store.sql](../../backend/src/main/resources/db/migration/V15__create_ecampus_rag_store.sql)
- Docker:
  [compose.yml](../../compose.yml)

## 12. 읽기 전용 RAG 질문 흐름

사용자가 질문하면 일정 DB 전체를 임베딩 검색하지 않는다. 저장된 eCampus
문서 chunk만 다음 순서로 검색한다.

1. 현재 사용자에게 저장된 chunk가 있는지 먼저 확인한다.
2. 질문을 같은 Embedding Model로 vector화한다.
3. `c.embedding <=> question_vector` cosine distance를 계산한다.
4. similarity 0.65 이상인 상위 6개 chunk를 고른다.
5. `user_id`를 chunk와 document 양쪽에 적용한다.
6. 검색 결과만 LLM context에 넣는다.

핵심 SQL은 다음 구조다.

```sql
SELECT
    c.content,
    d.course_name,
    d.title,
    d.source_url,
    1 - (c.embedding <=> CAST(? AS vector)) AS similarity
FROM ecampus_document_chunks c
JOIN ecampus_documents d ON d.id = c.document_id
WHERE c.user_id = ?
  AND d.user_id = ?
  AND 1 - (c.embedding <=> CAST(? AS vector)) >= 0.65
ORDER BY c.embedding <=> CAST(? AS vector)
LIMIT 6;
```

검색:
[RagRetrievalService.java](../../backend/src/main/java/com/serinder/ai/RagRetrievalService.java)

답변 프롬프트는 최대 8,000자이며 “제공된 자료만 사용”, “일정이나 Todo를
수정했다고 말하지 않기”, “근거가 없으면 fallback”을 시스템 규칙으로 둔다.
현재 버전은 읽기 전용 RAG이며 Agent처럼 일정 생성·수정 Tool을 호출하지 않는다.

답변:
[RagAnswerService.java](../../backend/src/main/java/com/serinder/ai/RagAnswerService.java)

## 13. 저장된 검색 자료를 로그로 확인하는 방법

색인 성공 뒤 다음 형식의 INFO 로그가 한 문서마다 출력된다.

```text
ecampus-rag stage=document-index-item result=indexed
sourceType=NOTICE
externalId=ubboard:article:501:9001
courseName="컴퓨터구조"
title="중간고사 안내"
```

결과 의미:

| `result` | 의미 |
|---|---|
| `indexed` | 원문과 chunk/vector 저장이 성공함 |
| `unchanged` | 같은 hash의 기존 문서가 있어 재임베딩 없이 관찰 시각만 갱신함 |
| `failed` | 해당 문서 저장 실패. `documentCount`에 포함되지 않음 |

실패 로그에는 예외 클래스만 남기며 외부 API 응답 메시지, 본문, 비밀번호,
쿠키 값은 남기지 않는다. 제목과 강좌명은 줄바꿈·제어문자를 제거하고 길이를
제한해 로그 주입을 막는다.

실행 로그에서 자료만 거르려면 다음처럼 볼 수 있다.

```bash
./mvnw spring-boot:run 2>&1 \
  | rg 'ecampus-rag stage=document-index-item|ecampus-rag stage=document-index-summary'
```

## 14. 로컬 DB를 직접 보는 방법

PostgreSQL은 SQLite처럼 프로젝트 폴더 안의 단일 `.db` 파일이 아니다.
Docker named volume의 PostgreSQL 데이터 파일 묶음으로 저장되므로 그 파일을
직접 열거나 수정하지 않는다.

### 14.1 터미널에서 psql 열기

프로젝트 루트에서 DB 컨테이너를 실행한다.

```bash
docker compose up -d db
docker compose exec db psql -U serinder -d serinder
```

문서 제목과 외부 ID:

```sql
SELECT
    id,
    source_type,
    course_name,
    title,
    external_id,
    last_synced_at
FROM ecampus_documents
ORDER BY source_type, course_name, title;
```

유형별 개수:

```sql
SELECT source_type, COUNT(*)
FROM ecampus_documents
GROUP BY source_type
ORDER BY source_type;
```

공지 원문 확인:

```sql
SELECT course_name, title, body, source_url
FROM ecampus_documents
WHERE source_type = 'NOTICE'
ORDER BY last_synced_at DESC;
```

Chunk와 vector 차원 확인:

```sql
SELECT
    d.title,
    c.chunk_index,
    LEFT(c.content, 200) AS content_preview,
    vector_dims(c.embedding) AS dimensions
FROM ecampus_document_chunks c
JOIN ecampus_documents d ON d.id = c.document_id
ORDER BY d.id, c.chunk_index;
```

psql 종료:

```text
\q
```

### 14.2 DBeaver/TablePlus 같은 GUI로 보기

기본 로컬 설정은 다음과 같다.

| 항목 | 값 |
|---|---|
| Host | `localhost` |
| Port | `5432` |
| Database | `serinder` |
| User | `serinder` |
| Password | `serinder` |

`.env`에서 `DB_URL`, `DB_USER`, `DB_PASSWORD`를 바꿨다면 그 값을 사용한다.

Compose의 논리적 volume 이름은 `postgres_data`다. 실제 Docker 이름은 보통
`solo-project_postgres_data`처럼 `<프로젝트명>_postgres_data`가 된다.
위치는 다음 명령으로 확인할 수 있지만 내부 파일은 직접 편집하지 않는다.

```bash
docker volume ls
docker volume inspect solo-project_postgres_data
```

## 15. `partial=true`를 읽는 법

일정과 문서 동기화는 한쪽 실패가 다른 쪽 성공분을 취소하지 않도록 분리되어
있다.

```text
일정 24개 성공 + 문서 1개 실패
→ scheduleCount=24
→ 성공한 문서는 저장
→ partial=true
```

문서 쪽에서도 수집 실패와 색인 실패를 구분한다.

```text
HTML fetch/parse failure
→ ContentCollectionFailure

Embedding/DB failure
→ IndexingResult.failedCount
```

권한 없는 공지(`NOTICE_UNAVAILABLE`)는 사용할 수 없는 자료를 정상적으로
건너뛴 것이므로 `partial`을 만들지 않는다.

## 16. 보안상 지켜야 하는 것

- 학번과 비밀번호를 DB에 저장하지 않는다.
- `PO1_JSESSIONID`, `ssotoken`, `MoodleSession` 값을 로그에 남기지 않는다.
- Cookie 전체를 dump하지 않는다.
- HTML Form action과 크롤링 URL은 eCampus/포털의 같은 origin인지 검사한다.
- HTML/ICS 응답 크기를 제한한다.
- 사용자별 문서 검색에는 반드시 `user_id` 필터를 적용한다.
- OpenAI API key는 `.env`/환경변수로 주입하고 Git에 커밋하지 않는다.
- 공지·과제 본문은 개인 강의 자료일 수 있으므로 운영 로그에 출력하지 않는다.

## 17. 주요 테스트

공지 범위 회귀 테스트는 다음 잘못을 잡는다.

1. 강좌 공통 메뉴의 `ubboard/view.php?id=1`을 공지 게시판으로 수집하는 회귀
2. 강좌 공통 영역의 `article.php`를 공지로 수집하는 회귀
3. 공지 목록 안의 과제 링크를 공지 수집 단계에서 따라가는 회귀
4. 권한 없는 공지를 부분 실패로 세는 회귀
5. 정상 공지·과제·퀴즈·온라인 강의를 놓치는 회귀
6. 색인 로그가 본문이나 외부 예외 메시지를 노출하는 회귀

테스트:

- [EcampusContentCollectorTest.java](../../backend/src/test/java/com/serinder/ecampus/rag/EcampusContentCollectorTest.java)
- [EcampusDocumentParserTest.java](../../backend/src/test/java/com/serinder/ecampus/rag/parser/EcampusDocumentParserTest.java)
- [EcampusRagIndexerLoggingTest.java](../../backend/src/test/java/com/serinder/ecampus/rag/EcampusRagIndexerLoggingTest.java)

## 18. 한 문장으로 다시 정리

Serinder의 eCampus 연동은 **사용자 자격 증명을 일회성 HTTP 세션에서만 사용해
세종 포털 쿠키와 Moodle 세션을 얻고, 그 세션으로 ICS 일정과 제한된 Moodle
HTML을 각각 수집한 뒤, 일정은 UID 기준 DB 동기화하고 본문은 사용자별
pgvector RAG 자료로 저장하는 구조**다.
