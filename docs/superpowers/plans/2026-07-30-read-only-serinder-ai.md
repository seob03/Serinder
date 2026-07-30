# 읽기 전용 Serinder AI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 사용자가 Serinder에 저장된 자기 eCampus 자료만 질문하고, 근거 링크가 포함된 답변을 받을 수 있는 읽기 전용 RAG 기능을 제공한다.

**Architecture:** 질문을 Spring AI `EmbeddingModel`로 벡터화하고, 사용자 ID 조건이 포함된 직접 SQL로 pgvector 유사도 검색을 수행한다. 검색 근거가 충분할 때만 `ChatClient`로 답변을 생성하며, 모델이 출처 URL을 만들지 못하게 서버가 검색 결과에서 출처 목록을 조립한다. 도구 호출과 일정 변경 기능은 넣지 않는다.

**Tech Stack:** Spring AI 1.1.8 `EmbeddingModel`/`ChatClient`, PostgreSQL/pgvector, `JdbcTemplate`, Spring MVC, React 19, Vitest, Testing Library

## Global Constraints

- 인터넷 검색, 브라우징, 외부 도구 호출, Todo/일정 생성·수정·삭제를 하지 않는다.
- 현재 로그인한 Serinder 사용자의 자료만 검색한다.
- 근거가 없거나 임계값보다 약하면 정확히 `저장된 자료에서 답을 찾지 못했어요.`를 반환한다.
- 출처는 서버가 `강좌명 · 자료 제목 · 원문 링크`로 만든다.
- 질문과 답변을 DB에 영구 저장하지 않는다. 화면을 닫거나 새로고침하면 대화는 사라진다.
- 모델 프롬프트와 로그에 사용자 비밀번호, 쿠키, 토큰은 존재할 수 없다.
- 이 계획 문서와 설계 문서는 커밋하지 않는다.

---

### Task 1: 사용자 격리 pgvector 검색

**Files:**
- Create: `backend/src/main/java/com/serinder/ai/RagSearchResult.java`
- Create: `backend/src/main/java/com/serinder/ai/RagRetrievalService.java`
- Create: `backend/src/test/java/com/serinder/ai/RagRetrievalServiceTest.java`

**Interfaces:**
- Consumes: `userId`, question text.
- Produces: at most six `RagSearchResult` values.
- Uses: cosine distance, minimum similarity `0.65`.

- [ ] **Step 1: Write failing retrieval tests**

Seed documents and deterministic vectors for two users. Assert:

- only the current user's chunks are returned
- results are ordered by descending similarity
- no more than six results are returned
- results below `0.65` are excluded
- course name, document title, source URL, and chunk content are returned together
- a 1,536-dimensional question vector is required

- [ ] **Step 2: Run test and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=RagRetrievalServiceTest test
```

Expected: FAIL because retrieval does not exist.

- [ ] **Step 3: Implement direct pgvector SQL**

Use a user predicate in SQL, not after retrieval:

```sql
SELECT
    c.id,
    c.content,
    d.course_name,
    d.title,
    d.source_url,
    1 - (c.embedding <=> CAST(? AS vector)) AS similarity
FROM ecampus_document_chunks c
JOIN ecampus_documents d ON d.id = c.document_id
WHERE c.user_id = ?
  AND d.user_id = ?
  AND 1 - (c.embedding <=> CAST(? AS vector)) >= ?
ORDER BY c.embedding <=> CAST(? AS vector)
LIMIT 6
```

Build the vector literal once, bind the same value to the three vector placeholders, and bind the same user ID to both ownership checks.

- [ ] **Step 4: Generate the question embedding**

Call `EmbeddingModel.embed(question)` once. Validate:

- question is nonblank and at most 1,000 characters
- vector dimension is 1,536
- every value is finite

Do not call a chat model in the retrieval service.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=RagRetrievalServiceTest test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ai \
  backend/src/test/java/com/serinder/ai
git commit -m "기능: 사용자별 eCampus 자료 벡터 검색 추가"
```

### Task 2: 근거 제한 답변 생성

**Files:**
- Create: `backend/src/main/java/com/serinder/ai/RagAnswerService.java`
- Create: `backend/src/main/java/com/serinder/ai/AiAnswer.java`
- Create: `backend/src/main/java/com/serinder/ai/AiSource.java`
- Create: `backend/src/test/java/com/serinder/ai/RagAnswerServiceTest.java`

**Interfaces:**
- Produces: `AiAnswer(answer, sources)`.
- Fixed fallback: `저장된 자료에서 답을 찾지 못했어요.`

- [ ] **Step 1: Write failing answer tests**

Use a fake retrieval service/chat model and assert:

- zero retrieved chunks returns the fixed fallback without a chat call
- retrieved chunks are included as numbered context
- the prompt prohibits outside knowledge and actions
- duplicate source documents collapse into one source entry
- source links are copied from retrieval rows, never model output
- an empty or unusable model answer falls back safely

- [ ] **Step 2: Run test and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=RagAnswerServiceTest test
```

Expected: FAIL.

- [ ] **Step 3: Configure a ChatClient**

Use Spring AI 1.1.8's `ChatClient.Builder`. Configure the chat model through environment properties, for example:

```yaml
spring:
  ai:
    openai:
      chat:
        options:
          model: ${OPENAI_CHAT_MODEL:gpt-4.1-mini}
          temperature: 0.1
```

Do not enable function/tool callbacks.

- [ ] **Step 4: Implement the grounded prompt**

System instruction:

```text
당신은 Serinder의 읽기 전용 학업 자료 도우미입니다.
반드시 제공된 자료만 사용해 한국어로 답하세요.
자료에 없는 사실을 추측하지 마세요.
일정이나 Todo를 생성·수정·삭제했다고 말하지 마세요.
근거가 부족하면 "저장된 자료에서 답을 찾지 못했어요."라고 답하세요.
출처 URL을 직접 만들지 마세요.
```

User context:

```text
[자료 1]
강좌: ...
제목: ...
내용: ...

[질문]
...
```

The HTTP response's `sources` array is assembled from retrieved rows after generation.

- [ ] **Step 5: Limit prompt size**

Keep at most six chunks and cap total context characters at 8,000. Truncate only at chunk boundaries. If no chunk remains, use the fixed fallback.

- [ ] **Step 6: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=RagAnswerServiceTest test
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/src/main/java/com/serinder/ai \
  backend/src/test/java/com/serinder/ai
git commit -m "기능: 저장 자료 기반 읽기 전용 AI 답변 추가"
```

### Task 3: AI 질문 API

**Files:**
- Create: `backend/src/main/java/com/serinder/ai/AiQuestionRequest.java`
- Create: `backend/src/main/java/com/serinder/ai/AiQuestionResponse.java`
- Create: `backend/src/main/java/com/serinder/ai/AiController.java`
- Create: `backend/src/test/java/com/serinder/ai/AiControllerTest.java`
- Modify: `backend/src/main/java/com/serinder/auth/SecurityConfig.java` only if route rules are explicit

**Interfaces:**
- Endpoint: `POST /api/ai/questions`
- Request: `{ "question": "운영체제 과제 제출 형식이 뭐야?" }`
- Response: `{ "answer": "...", "sources": [...] }`

- [ ] **Step 1: Write failing controller tests**

Cover:

- authenticated request returns answer and sources
- unauthenticated request returns 401
- blank question returns 400
- question over 1,000 characters returns 400
- controller passes the current authenticated user's ID, never a request-supplied user ID
- no endpoint exists for AI-driven event/Todo mutation

- [ ] **Step 2: Run test and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=AiControllerTest test
```

Expected: FAIL.

- [ ] **Step 3: Implement request validation and response DTOs**

```java
record AiQuestionRequest(
        @NotBlank
        @Size(max = 1000)
        String question) {}
```

Example response:

```json
{
  "answer": "과제는 PDF와 소스 코드를 함께 제출해야 해요.",
  "sources": [
    {
      "courseName": "운영체제",
      "title": "과제 2 안내",
      "url": "https://ecampus.sejong.ac.kr/mod/assign/view.php?id=123"
    }
  ]
}
```

- [ ] **Step 4: Implement the authenticated controller**

Obtain the user through the same current-user mechanism used by existing controllers. Do not accept `userId` in the request.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=AiControllerTest test
cd backend && ./mvnw test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ai \
  backend/src/test/java/com/serinder/ai \
  backend/src/main/java/com/serinder/auth/SecurityConfig.java
git commit -m "기능: Serinder AI 질문 API 추가"
```

### Task 4: 프런트엔드 API와 AI 패널

**Files:**
- Create: `frontend/src/api/ai.ts`
- Create: `frontend/src/ai/SerinderAiPanel.tsx`
- Create: `frontend/src/ai/SerinderAiPanel.test.tsx`
- Modify: `frontend/src/dashboard/Sidebar.tsx`
- Modify: `frontend/src/dashboard/Sidebar.test.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/styles/app.css`

**Interfaces:**
- Sidebar action: `Serinder AI`.
- Panel: right-side overlay, in-memory question/answer state.
- Source: opens the original eCampus URL in a new tab.

- [ ] **Step 1: Write failing API and panel tests**

Assert:

- opening `Serinder AI` shows the right-side panel
- the panel closes without altering calendar state
- submitting a question calls `POST /api/ai/questions`
- submit is disabled for blank input and while loading
- the fixed no-result answer renders normally
- each source shows course and title and has a safe external link
- request failure shows a retryable error
- reopening after close starts with an empty local conversation
- no create/update/delete action is rendered

- [ ] **Step 2: Run tests and verify failure**

Run:

```bash
cd frontend && npm test -- --run src/ai/SerinderAiPanel.test.tsx src/dashboard/Sidebar.test.tsx src/dashboard/DashboardPage.test.tsx
```

Expected: FAIL because the panel and API do not exist.

- [ ] **Step 3: Add the typed API**

```ts
export type AiSource = {
  courseName: string | null;
  title: string;
  url: string;
};

export type AiQuestionResponse = {
  answer: string;
  sources: AiSource[];
};

export function askSerinderAi(question: string): Promise<AiQuestionResponse> {
  return apiRequest<AiQuestionResponse>("/api/ai/questions", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}
```

Use the existing API client's response/error conventions.

- [ ] **Step 4: Build the read-only panel**

Keep state only in React:

```ts
type Exchange = {
  question: string;
  response: AiQuestionResponse;
};
```

The panel contains:

- title `Serinder AI`
- short description that it searches synchronized eCampus materials
- question input and send button
- answer text
- compact source cards
- close button

Do not add persistent chat storage or Agent controls.

- [ ] **Step 5: Wire the Sidebar and Dashboard**

`Sidebar` emits an `onOpenAi` callback. `DashboardPage` owns `aiOpen`; opening calendar integration or changing monthly/weekly view closes the AI panel only if that matches existing modal exclusivity patterns. The AI panel must not remain visible on the authentication page.

- [ ] **Step 6: Add focused styling**

Use existing tokens. The desktop panel overlays from the right without shrinking the weekly board. On narrow screens it becomes a full-width sheet. Keep source titles ellipsized with native title/hover accessibility.

- [ ] **Step 7: Run tests**

Run:

```bash
cd frontend && npm test -- --run src/ai/SerinderAiPanel.test.tsx src/dashboard/Sidebar.test.tsx src/dashboard/DashboardPage.test.tsx
cd frontend && npm test -- --run
cd frontend && npm run build
```

Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/api/ai.ts frontend/src/ai \
  frontend/src/dashboard/Sidebar.tsx \
  frontend/src/dashboard/Sidebar.test.tsx \
  frontend/src/dashboard/DashboardPage.tsx \
  frontend/src/dashboard/DashboardPage.test.tsx \
  frontend/src/styles/app.css
git commit -m "기능: 읽기 전용 Serinder AI 패널 추가"
```

### Task 5: 브라우저 검증과 전체 회귀 테스트

**Files:**
- Modify only if defects are found in files touched above.

- [ ] **Step 1: Start backend and frontend**

Run the project's normal local development commands with `OPENAI_API_KEY` supplied only to the backend process environment.

- [ ] **Step 2: Verify the no-data flow**

With a user that has not synchronized documents:

1. open `Serinder AI`
2. ask a question
3. confirm `저장된 자료에서 답을 찾지 못했어요.`
4. confirm there are no source cards

- [ ] **Step 3: Verify the grounded answer flow**

Using sanitized seed data or the user's own synchronized account:

1. ask a question whose answer appears in one document
2. confirm the answer is grounded in that document
3. confirm course/title/source URL are correct
4. ask an unrelated question and confirm the fixed fallback

Do not copy actual course text into fixtures or logs.

- [ ] **Step 4: Verify user isolation**

Use two local Serinder users with distinct synthetic documents. Confirm neither user's search results or source links appear for the other.

- [ ] **Step 5: Verify no write behavior**

Before and after AI questions, compare Todo, imported event, placement, and order counts. They must be unchanged.

- [ ] **Step 6: Run the full verification suite**

Run:

```bash
cd backend && ./mvnw test
cd frontend && npm test -- --run
cd frontend && npm run build
git diff --check
```

Expected: all pass.

- [ ] **Step 7: Commit fixes if needed**

```bash
git add backend frontend
git commit -m "수정: Serinder AI 검색 및 화면 안정화"
```

Do not add files under `docs/superpowers`.
