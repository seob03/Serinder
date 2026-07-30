# eCampus 자료 수집 및 pgvector 색인 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** eCampus에서 공지·과제·퀴즈·온라인 강의의 텍스트만 수집하고, 사용자별로 분리된 PostgreSQL/pgvector 저장소에 검색 가능한 형태로 색인한다.

**Architecture:** 인증 및 ICS 동기화 계획에서 만든 단기 `EcampusHttpSession`을 재사용한다. HTML 수집 결과를 정규화한 뒤 문서 원본은 JPA로, 청크와 벡터는 명시적인 SQL로 저장한다. 외부 자료가 다음 동기화에서 보이지 않아도 자동 삭제하지 않으며, 내용 해시가 달라진 문서만 다시 임베딩한다.

**Tech Stack:** Spring Boot 3.5.x, Spring AI 1.1.8, OpenAI embeddings, PostgreSQL 17, pgvector, Flyway, Jsoup, JPA, `JdbcTemplate`, JUnit 5, Testcontainers

## Global Constraints

- Spring AI 2.x는 Spring Boot 4용이므로 사용하지 않는다.
- OpenAI API 키와 모델명은 환경변수로만 주입한다.
- 공지 본문과 과제·퀴즈·온라인 강의의 텍스트 설명만 수집한다.
- PDF, 첨부파일, 강의 교안, 동영상, OCR은 내려받거나 색인하지 않는다.
- 검색 자료는 반드시 Serinder 사용자 ID로 분리한다.
- eCampus에서 사라진 강좌와 자료를 자동 삭제하지 않는다.
- 외부 HTML 전체, 자격증명, 쿠키, `sesskey`를 로그에 남기지 않는다.
- 이 계획 문서와 설계 문서는 커밋하지 않는다.

---

### Task 1: Spring AI 및 pgvector 실행 기반

**Files:**
- Modify: `backend/pom.xml`
- Modify: `backend/src/main/resources/application.yml`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/RagProperties.java`
- Create: `backend/src/main/resources/db/migration/V15__create_ecampus_rag_store.sql`
- Modify: all backend integration tests that instantiate `PostgreSQLContainer`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/PgvectorMigrationTest.java`

**Interfaces:**
- Produces: Spring `EmbeddingModel` backed by OpenAI when configured.
- Produces: `ecampus_documents` and `ecampus_document_chunks`.
- Requires: PostgreSQL with `vector` extension.

- [ ] **Step 1: Write the failing migration test**

Use `pgvector/pgvector:pg17` as a compatible PostgreSQL Testcontainers image:

```java
private static final DockerImageName PGVECTOR =
        DockerImageName.parse("pgvector/pgvector:pg17")
                .asCompatibleSubstituteFor("postgres");

@Container
static PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>(PGVECTOR);

@Test
void createsVectorColumnWithExpectedDimension() {
    String columnType = jdbcTemplate.queryForObject("""
            select format_type(atttypid, atttypmod)
            from pg_attribute
            where attrelid = 'ecampus_document_chunks'::regclass
              and attname = 'embedding'
            """, String.class);
    assertThat(columnType).isEqualTo("vector(1536)");
}
```

Also assert the `vector` extension and the two unique constraints exist.

- [ ] **Step 2: Run the focused test and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=PgvectorMigrationTest test
```

Expected: FAIL because the migration and pgvector-compatible test image changes do not exist.

- [ ] **Step 3: Add Spring AI 1.1.8**

Import the 1.1.8 BOM and OpenAI starter:

```xml
<dependencyManagement>
    <dependencies>
        <dependency>
            <groupId>org.springframework.ai</groupId>
            <artifactId>spring-ai-bom</artifactId>
            <version>1.1.8</version>
            <type>pom</type>
            <scope>import</scope>
        </dependency>
    </dependencies>
</dependencyManagement>

<dependency>
    <groupId>org.springframework.ai</groupId>
    <artifactId>spring-ai-starter-model-openai</artifactId>
</dependency>
```

Keep the existing Spring Boot 3.5.3 version in this task. Do not combine the RAG feature with a Spring Boot upgrade, and do not upgrade to Spring Boot 4.

- [ ] **Step 4: Add model configuration**

Add environment-only secret configuration:

```yaml
spring:
  ai:
    openai:
      api-key: ${OPENAI_API_KEY:}
      embedding:
        options:
          model: ${OPENAI_EMBEDDING_MODEL:text-embedding-3-small}
          dimensions: 1536

serinder:
  rag:
    embedding-dimensions: 1536
    chunk-size: 1000
    chunk-overlap: 150
```

Bind and validate these values with `RagProperties`. Application startup must not print the API key.

- [ ] **Step 5: Create the pgvector migration**

Create:

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE ecampus_documents (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    external_course_id VARCHAR(255),
    course_name VARCHAR(255),
    source_type VARCHAR(32) NOT NULL,
    external_id VARCHAR(512) NOT NULL,
    title VARCHAR(500) NOT NULL,
    body TEXT NOT NULL,
    source_url TEXT NOT NULL,
    content_hash CHAR(64) NOT NULL,
    last_synced_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_ecampus_document_source
        UNIQUE (user_id, source_type, external_id)
);

CREATE TABLE ecampus_document_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES ecampus_documents(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    embedding vector(1536) NOT NULL,
    CONSTRAINT uq_ecampus_document_chunk UNIQUE (document_id, chunk_index)
);

CREATE INDEX idx_ecampus_documents_user ON ecampus_documents(user_id);
CREATE INDEX idx_ecampus_chunks_user ON ecampus_document_chunks(user_id);
CREATE INDEX idx_ecampus_chunks_embedding_hnsw
    ON ecampus_document_chunks
    USING hnsw (embedding vector_cosine_ops);
```

- [ ] **Step 6: Update all PostgreSQL integration containers**

Search:

```bash
rg 'PostgreSQLContainer|postgres:17' backend/src/test/java
```

Change every affected integration test to the pgvector image. This prevents unrelated test suites from failing when Flyway executes `CREATE EXTENSION vector`.

- [ ] **Step 7: Run migration and full backend tests**

Run:

```bash
cd backend && ./mvnw -Dtest=PgvectorMigrationTest test
cd backend && ./mvnw test
```

Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/pom.xml backend/src/main/resources/application.yml \
  backend/src/main/resources/db/migration/V15__create_ecampus_rag_store.sql \
  backend/src/main/java/com/serinder/ecampus/rag/RagProperties.java \
  backend/src/test/java
git commit -m "기능: pgvector 기반 eCampus 자료 저장소 추가"
```

### Task 2: 외부 자료 정규화와 문서 저장

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusSourceType.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/CollectedDocument.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusDocument.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusDocumentRepository.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/DocumentContentHasher.java`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/EcampusDocumentRepositoryTest.java`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/DocumentContentHasherTest.java`

**Interfaces:**
- Produces: `CollectedDocument(sourceType, externalId, externalCourseId, courseName, title, body, sourceUrl)`.
- Produces: `findByUserIdAndSourceTypeAndExternalId(...)`.

- [ ] **Step 1: Write failing repository isolation tests**

Create two Serinder users with the same external activity ID and assert both documents coexist:

```java
assertThat(repository.findByUserIdAndSourceTypeAndExternalId(
        userA.getId(), NOTICE, "article:100")).isPresent();
assertThat(repository.findByUserIdAndSourceTypeAndExternalId(
        userB.getId(), NOTICE, "article:100")).isPresent();
```

Also assert duplicate source IDs for the same user fail and deleting a Serinder user cascades to documents.

- [ ] **Step 2: Write deterministic hash tests**

The hash must change when title, body, course, or source URL changes, while line-ending normalization and trailing whitespace do not create false changes.

- [ ] **Step 3: Run focused tests and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusDocumentRepositoryTest,DocumentContentHasherTest test
```

Expected: FAIL because the model and repository do not exist.

- [ ] **Step 4: Implement source types and validation**

Use only:

```java
enum EcampusSourceType {
    NOTICE,
    ASSIGNMENT,
    QUIZ,
    ONLINE_LECTURE
}
```

Reject blank titles/bodies/URLs and non-HTTP(S) source URLs before persistence.

- [ ] **Step 5: Implement document persistence**

Map `EcampusDocument` to `ecampus_documents`. Do not add an `active` flag that gets flipped merely because a course disappears. Update `lastSyncedAt` whenever the same source is observed; update content fields only when the hash differs.

- [ ] **Step 6: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusDocumentRepositoryTest,DocumentContentHasherTest test
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus/rag \
  backend/src/test/java/com/serinder/ecampus/rag
git commit -m "기능: eCampus 검색 자료 정규화 모델 추가"
```

### Task 3: 공지·과제·퀴즈·온라인 강의 HTML 파서

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/rag/parser/EcampusActivityLink.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/parser/EcampusCourseParser.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/parser/UbboardDocumentParser.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/parser/AssignmentDocumentParser.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/parser/QuizDocumentParser.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/parser/OnlineLectureDocumentParser.java`
- Create: `backend/src/test/resources/ecampus/course-page.html`
- Create: `backend/src/test/resources/ecampus/ubboard-article.html`
- Create: `backend/src/test/resources/ecampus/assignment-view.html`
- Create: `backend/src/test/resources/ecampus/quiz-view.html`
- Create: `backend/src/test/resources/ecampus/online-lecture-view.html`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/parser/EcampusDocumentParserTest.java`

**Interfaces:**
- Consumes: sanitized HTML fixture, page URI, course metadata.
- Produces: activity links or one `CollectedDocument`.
- Rejects: attachments, resources, files, video bodies.

- [ ] **Step 1: Capture sanitized structural fixtures**

During the approved live contract check, capture only the minimum DOM structure:

- course/activity link elements
- course name element
- activity title
- text description container
- visible date/status labels if useful for classification

Replace all real student names, course names, IDs, URLs, tokens, and contents with synthetic values before saving fixtures. No response header or cookie is stored.

- [ ] **Step 2: Write failing parser tests**

Assert course parsing recognizes only these URL families:

```text
/mod/ubboard/article.php
/mod/assign/view.php
/mod/quiz/view.php
/mod/vod/view.php (or the actual online-lecture module verified live)
```

Assert it ignores:

```text
/mod/resource/
/pluginfile.php
.pdf
download links
video/media elements
```

Each detail parser must return normalized visible text, an absolute source URL, and a stable external ID derived from the module and its query/path identifier.

- [ ] **Step 3: Run tests and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusDocumentParserTest test
```

Expected: FAIL because parsers do not exist.

- [ ] **Step 4: Implement narrow Jsoup selectors**

Do not store the complete page text. Select the content container, remove navigation, scripts, styles, file lists, download buttons, media elements, and hidden controls, then normalize whitespace.

Example stable IDs:

```text
ubboard:article:329690:161699
assign:344676
quiz:302299
vod:<verified activity id>
```

If a required selector is absent, return a typed parsing failure for that document rather than indexing the entire page.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusDocumentParserTest test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus/rag/parser \
  backend/src/test/java/com/serinder/ecampus/rag/parser \
  backend/src/test/resources/ecampus
git commit -m "기능: eCampus 학습 자료 HTML 파서 추가"
```

### Task 4: 사용자 강좌 순회와 부분 실패 수집

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusContentCollector.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/ContentCollectionResult.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/ContentCollectionFailure.java`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/EcampusContentCollectorTest.java`

**Interfaces:**
- Consumes: authenticated `EcampusHttpSession`.
- Produces: `ContentCollectionResult(documents, failures)`.
- Guarantees: one broken activity does not discard other documents.

- [ ] **Step 1: Write failing HTTP traversal tests**

Use a local `HttpServer` to represent:

```text
/dashboard.php
  -> two course links
/course/view.php?id=10
  -> notice + assignment + resource PDF
/course/view.php?id=20
  -> quiz + online lecture
```

Assert:

- exactly four supported documents are returned
- the PDF/resource endpoint is never requested
- a 500 response for one activity appears in `failures`
- remaining documents are still returned
- no request leaves the configured test host

- [ ] **Step 2: Run test and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusContentCollectorTest test
```

Expected: FAIL.

- [ ] **Step 3: Implement bounded traversal**

Fetch dashboard/course pages through the authenticated session. Resolve links only against the configured eCampus origin and reject cross-origin URLs. Deduplicate course and activity links before fetching them.

Set conservative bounds:

- maximum 100 courses per sync
- maximum 1,000 supported activities per sync
- response-size limit per HTML page
- existing request timeout on every fetch

- [ ] **Step 4: Implement partial failure reporting**

`ContentCollectionFailure` contains only safe metadata:

```java
record ContentCollectionFailure(
        EcampusSourceType sourceType,
        String externalId,
        String reasonCode) {}
```

Do not include response HTML or exception URLs containing tokens.

- [ ] **Step 5: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusContentCollectorTest test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus/rag \
  backend/src/test/java/com/serinder/ecampus/rag
git commit -m "기능: eCampus 검색 자료 수집 흐름 추가"
```

### Task 5: 청크 분할과 pgvector 색인

**Files:**
- Create: `backend/src/main/java/com/serinder/ecampus/rag/DocumentChunker.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusChunkRepository.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusDocumentIndexTransaction.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/EcampusRagIndexer.java`
- Create: `backend/src/main/java/com/serinder/ecampus/rag/IndexingResult.java`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/DocumentChunkerTest.java`
- Create: `backend/src/test/java/com/serinder/ecampus/rag/EcampusRagIndexerTest.java`

**Interfaces:**
- Produces: paragraph-aware chunks up to 1,000 characters with 150-character overlap.
- Uses: Spring AI `EmbeddingModel`.
- Writes: custom SQL `vector(1536)` values through `JdbcTemplate`.

- [ ] **Step 1: Write failing chunk tests**

Cover:

- a short document remains one chunk
- paragraph boundaries are preferred
- a long paragraph is split deterministically
- adjacent chunks overlap by 150 characters
- no blank chunks
- reconstructing unique spans does not lose text

- [ ] **Step 2: Write failing indexer tests with a fake embedding model**

Provide a deterministic in-memory `EmbeddingModel` that returns a 1,536-dimensional vector without calling OpenAI.

Assert:

- new document creates document + chunks
- unchanged hash does not call the embedding model again
- changed content replaces all old chunks atomically
- failure in one document rolls back only that document
- missing documents remain untouched
- chunk rows carry the same user ID as their parent

- [ ] **Step 3: Run focused tests and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=DocumentChunkerTest,EcampusRagIndexerTest test
```

Expected: FAIL.

- [ ] **Step 4: Implement deterministic chunking**

Normalize line endings and repeated blank lines before chunking. Use the configured character counts; do not introduce token-estimation dependencies yet.

- [ ] **Step 5: Implement custom vector SQL**

Keep vector persistence explicit:

```sql
INSERT INTO ecampus_document_chunks
    (document_id, user_id, chunk_index, content, embedding)
VALUES (?, ?, ?, ?, CAST(? AS vector))
```

Convert the validated 1,536-float result to a pgvector literal. Reject non-finite values and incorrect dimensions before executing SQL.

- [ ] **Step 6: Implement per-document transactions**

`EcampusDocumentIndexTransaction.indexOne(...)` is a separate Spring bean with `@Transactional`. `EcampusRagIndexer` loops documents and invokes it, collecting failures without rolling back successful documents.

For changed content:

1. generate embeddings before destructive writes when practical
2. update the document
3. delete old chunks
4. insert all new chunks
5. commit

- [ ] **Step 7: Run tests**

Run:

```bash
cd backend && ./mvnw -Dtest=DocumentChunkerTest,EcampusRagIndexerTest test
cd backend && ./mvnw test
```

Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus/rag \
  backend/src/test/java/com/serinder/ecampus/rag
git commit -m "기능: eCampus 자료 청크 및 벡터 색인 추가"
```

### Task 6: eCampus 단일 동기화에 자료 수집 연결

**Files:**
- Modify: `backend/src/main/java/com/serinder/ecampus/EcampusSyncService.java`
- Modify: `backend/src/main/java/com/serinder/ecampus/EcampusSyncResponse.java`
- Modify: `backend/src/test/java/com/serinder/ecampus/EcampusSyncServiceTest.java`
- Modify: `backend/src/test/java/com/serinder/ecampus/EcampusSyncControllerTest.java`

**Interfaces:**
- Response: `scheduleCount`, `documentCount`, `partial`.
- Behavior: authentication is shared; ICS import and RAG indexing report independent partial failures.

- [ ] **Step 1: Extend failing orchestration tests**

Add cases:

- ICS and documents succeed -> both counts, `partial=false`
- ICS succeeds and one document fails -> successful document count, `partial=true`
- ICS fails after authentication but documents succeed -> document count retained, `partial=true`
- authentication fails -> neither path runs and no state changes
- no documents are found -> schedule still succeeds with `documentCount=0`
- credentials and session are discarded in every case

- [ ] **Step 2: Run tests and verify failure**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusSyncServiceTest,EcampusSyncControllerTest test
```

Expected: FAIL because RAG collection is not orchestrated.

- [ ] **Step 3: Integrate the collector and indexer**

Within the one authenticated session:

```java
try (EcampusHttpSession session = authenticator.authenticate(studentId, password)) {
    ComponentResult schedules = syncSchedules(session, userId);
    ComponentResult documents = syncDocuments(session, userId);
    return EcampusSyncResponse.of(schedules, documents);
}
```

Only authentication failure aborts the entire operation. Once authentication succeeds, schedule and document branches execute independently so one can succeed when the other partially fails.

- [ ] **Step 4: Keep the public response simple**

Return:

```json
{
  "scheduleCount": 12,
  "documentCount": 34,
  "partial": false
}
```

Do not expose internal skipped/updated/embedding failure details to the normal UI.

- [ ] **Step 5: Run focused and full tests**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusSyncServiceTest,EcampusSyncControllerTest test
cd backend && ./mvnw test
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/src/main/java/com/serinder/ecampus \
  backend/src/test/java/com/serinder/ecampus
git commit -m "기능: eCampus 일정과 검색 자료 통합 동기화"
```

### Task 7: 실제 구조 계약 확인

**Files:**
- Modify only if selectors differ: `backend/src/main/java/com/serinder/ecampus/rag/parser/*`
- Modify only sanitized fixtures: `backend/src/test/resources/ecampus/*.html`

- [ ] **Step 1: Start the application with local secrets**

Set `OPENAI_API_KEY` only in the process environment. Never add it to `.env` tracked by Git.

- [ ] **Step 2: Let the user authenticate through the Serinder dialog**

The user types credentials directly into the local UI. Do not request, read, copy, screenshot, or log them.

- [ ] **Step 3: Inspect only non-secret page structure**

Verify:

- course link selectors
- module URLs
- content container selectors
- online lecture module path
- document counts and partial status

Do not inspect cookie/token values or retain real course content.

- [ ] **Step 4: Update sanitized fixtures and rerun parsers**

Run:

```bash
cd backend && ./mvnw -Dtest=EcampusDocumentParserTest,EcampusContentCollectorTest test
cd backend && ./mvnw test
```

Expected: PASS.

- [ ] **Step 5: Verify no secrets or real content are tracked**

Run:

```bash
git diff --check
git status --short
rg -n 'PO1_JSESSIONID=|ssotoken=|MoodleSession=|OPENAI_API_KEY=|220[0-9]{5}' backend frontend
```

Expected: no secret values, student IDs, or real course contents are present.

- [ ] **Step 6: Commit only code and sanitized fixtures**

```bash
git add backend
git commit -m "테스트: eCampus 자료 수집 실제 구조 반영"
```

Do not add files under `docs/superpowers`.
