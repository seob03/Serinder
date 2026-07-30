# Local `.env` Loading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Load OpenAI credentials and model switches from a Git-ignored repository-root `.env` file without exposing secret values in commands, tracked configuration, logs, or tests.

**Architecture:** Spring Boot's native config-data import reads the root `.env` as a properties file from either the repository-root or `backend` working directory. A tracked `.env.example` documents safe variable names, while the actual `.env` remains ignored. No dotenv dependency or shell evaluation is introduced.

**Tech Stack:** Java 17, Spring Boot 3.5 Config Data API, JUnit 5, AssertJ, Maven

## Global Constraints

- The actual OpenAI API key exists only in the local `/.env` file.
- `.env` remains optional so the application can run without AI features.
- No secret value may appear in Git-tracked files, logs, test output, or command examples.
- Do not add a dotenv library or execute `.env` as shell code.
- Backend verification runs on Java 17.

---

### Task 1: Verify Spring Config Data Can Read an Env-Style Properties File

**Files:**
- Create: `backend/src/test/java/com/serinder/config/LocalEnvConfigImportTest.java`
- Create: `backend/src/test/resources/local-env-test.properties`

**Interfaces:**
- Consumes: Spring Boot `ConfigDataApplicationContextInitializer`
- Produces: A regression test proving env-style `KEY=value` files become Spring Environment properties

- [ ] **Step 1: Add a safe test fixture**

```properties
OPENAI_API_KEY=test-only-key
SPRING_AI_MODEL_EMBEDDING=openai
SPRING_AI_MODEL_CHAT=openai
```

- [ ] **Step 2: Write the failing config import test**

```java
package com.serinder.config;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.ConfigDataApplicationContextInitializer;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

class LocalEnvConfigImportTest {
    private final ApplicationContextRunner contextRunner =
            new ApplicationContextRunner()
                    .withInitializer(new ConfigDataApplicationContextInitializer())
                    .withPropertyValues(
                            "spring.config.import=classpath:local-env-test.properties");

    @Test
    void importsEnvStylePropertiesIntoSpringEnvironment() {
        contextRunner.run(context -> {
            assertThat(context.getEnvironment().getProperty("OPENAI_API_KEY"))
                    .isEqualTo("test-only-key");
            assertThat(context.getEnvironment()
                            .getProperty("SPRING_AI_MODEL_EMBEDDING"))
                    .isEqualTo("openai");
            assertThat(context.getEnvironment()
                            .getProperty("SPRING_AI_MODEL_CHAT"))
                    .isEqualTo("openai");
        });
    }
}
```

- [ ] **Step 3: Run the test before adding production import configuration**

Run:

```bash
cd backend
JAVA_HOME=$(/usr/libexec/java_home -v 17) PATH="$JAVA_HOME/bin:$PATH" \
  ./mvnw -q -Dtest=LocalEnvConfigImportTest test
```

Expected: PASS for Spring's import capability. This is a configuration-only change, so the regression test proves the framework behavior before production YAML is changed.

### Task 2: Add Optional Repository-Root `.env` Loading

**Files:**
- Modify: `backend/src/main/resources/application.yml`
- Create: `.env.example`
- Create locally but do not track: `.env`

**Interfaces:**
- Consumes: `OPENAI_API_KEY`, `SPRING_AI_MODEL_EMBEDDING`, and `SPRING_AI_MODEL_CHAT`
- Produces: Spring properties used by the existing OpenAI model auto-configuration

- [ ] **Step 1: Add optional imports at the top of Spring configuration**

```yaml
spring:
  config:
    import:
      - optional:file:.env[.properties]
      - optional:file:../.env[.properties]
```

The first location supports starting from the repository root. The second supports starting from `backend`.

- [ ] **Step 2: Add the tracked safe template**

```dotenv
# Copy this file to .env.
# After entering a key, change both model values from none to openai.
OPENAI_API_KEY=
SPRING_AI_MODEL_EMBEDDING=none
SPRING_AI_MODEL_CHAT=none
```

- [ ] **Step 3: Add the ignored local file with an empty key**

```dotenv
OPENAI_API_KEY=
SPRING_AI_MODEL_EMBEDDING=none
SPRING_AI_MODEL_CHAT=none
```

- [ ] **Step 4: Verify Git ignore behavior**

Run:

```bash
git check-ignore -v .env
git check-ignore .env.example
```

Expected: `.env` reports the existing `.gitignore` rule; `.env.example` exits non-zero because it is not ignored.

- [ ] **Step 5: Run the focused configuration test**

Run:

```bash
cd backend
JAVA_HOME=$(/usr/libexec/java_home -v 17) PATH="$JAVA_HOME/bin:$PATH" \
  ./mvnw -q -Dtest=LocalEnvConfigImportTest test
```

Expected: PASS.

### Task 3: Replace Exposed Command-Line Configuration in Documentation

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: `.env.example` and `backend/run-java17.sh`
- Produces: A secret-safe Java 17 local startup guide

- [ ] **Step 1: Update prerequisites to Java 17**

Replace the Java 21 requirement with Java 17.

- [ ] **Step 2: Document local env setup without showing a key value**

```bash
cp .env.example .env
```

Explain that the developer must open `.env` locally and fill only `OPENAI_API_KEY`.

- [ ] **Step 3: Replace inline environment variables with the Java 17 runner**

```bash
cd backend
./run-java17.sh
```

- [ ] **Step 4: Explain the no-key behavior**

State that an empty API key leaves AI models unavailable: ICS schedules still sync, while new RAG search documents cannot be embedded.

### Task 4: Verify Security and Regression Safety

**Files:**
- Verify only; no new files expected

**Interfaces:**
- Consumes: All changes from Tasks 1–3
- Produces: Evidence that secrets remain untracked and backend behavior remains valid

- [ ] **Step 1: Verify no real-looking OpenAI key is tracked**

Run:

```bash
rg -n 'sk-[A-Za-z0-9_-]{20,}' \
  .env.example README.md backend/src docs/superpowers/specs/2026-07-30-local-env-loading-design.md
```

Expected: no matches.

- [ ] **Step 2: Verify the ignored `.env` is absent from Git status**

Run:

```bash
git status --short --ignored .env .env.example
```

Expected: `.env` is ignored and `.env.example` is untracked or staged normally.

- [ ] **Step 3: Run the complete Java 17 backend test suite**

Run:

```bash
cd backend
JAVA_HOME=$(/usr/libexec/java_home -v 17) PATH="$JAVA_HOME/bin:$PATH" \
  ./mvnw -q test
```

Expected: all tests pass with zero failures and zero errors.

- [ ] **Step 4: Check patch integrity**

Run:

```bash
git diff --check
```

Expected: exit code 0.

- [ ] **Step 5: Hand off local secret entry**

Tell the user to open `/.env`, paste the API key after `OPENAI_API_KEY=`,
change both model values from `none` to `openai`, restart the Java 17 backend,
and retry eCampus synchronization. Never request that the user paste the key
into chat.
