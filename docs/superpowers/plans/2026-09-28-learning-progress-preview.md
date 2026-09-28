# 학습 진도 잠금 미리보기 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 미니 달력 아래에 eCampus 학습 진도 잠금 미리보기를 배치하고, 주간 목록을 약 20px 오른쪽으로 이동한다.

**Architecture:** 프레젠테이션 전용 `LearningProgressPanel`을 추가하고 `DashboardPage`의 왼쪽 스티키 열에서 `MiniCalendar`와 함께 렌더링한다. 연동 버튼은 `AppShell`의 기존 작업공간 전환 상태를 통해 `IntegrationsPage`를 열며, 백엔드와 eCampus API는 건드리지 않는다.

**Tech Stack:** React 19, TypeScript 5.8, CSS, Vitest, Testing Library

**Spec:** `docs/superpowers/specs/2026-09-28-learning-progress-preview-design.md`

## Global Constraints

- 이번 범위는 잠금 상태 UI만 포함하며 백엔드, 데이터베이스, eCampus API 모듈을 변경하지 않는다.
- 데스크톱 왼쪽 열은 `300px`, 열 간격은 `32px`로 유지한다.
- 잠금 미리보기는 실제 과목 수, 과목명, 가짜 학습률 수치를 노출하지 않는다.
- 미리보기 장식은 스크린 리더와 키보드 탐색에서 제외한다.
- `eCampus 연동하기` 버튼은 기존 `integrations` 작업공간을 연다.
- 미니 달력과 학습 진도 카드는 하나의 스티키 왼쪽 열로 움직인다.

## Review Focus

- 720px 이하에서 접힌 미니 달력 패널과 학습 진도 카드가 함께 숨겨지고 함께 열린다. Task 2의 모바일 테스트로 고정한다.
- 장식용 막대가 실제 데이터처럼 읽히지 않는다. Task 1의 접근성 테스트로 고정한다.
- 연동 버튼을 누르면 캘린더 상태를 깨뜨리지 않고 연동 관리 화면으로 이동한다. Task 2의 `AppShell` 테스트로 고정한다.
- 1100px 이하 중간 화면에서 좁아진 왼쪽 열과 주간 목록이 겹치지 않는다. Task 3의 CSS 테스트와 브라우저 확인으로 검증한다.
- 잠금 카드를 렌더링해도 새로운 네트워크 요청이 발생하지 않는다. Task 1은 데이터 의존성이 없는 프레젠테이션 컴포넌트로 구현하고 Task 2의 기존 fetch mock 범위를 유지한다.

---

### Task 1: 학습 진도 잠금 카드

**Files:**
- Create: `frontend/src/dashboard/LearningProgressPanel.tsx`
- Create: `frontend/src/dashboard/LearningProgressPanel.test.tsx`

**Interfaces:**
- Consumes: `onConnect(): void`
- Produces: `LearningProgressPanel({ onConnect }: LearningProgressPanelProps)`

- [ ] **Step 1: 잠금 카드의 실패 테스트 작성**

  `LearningProgressPanel.test.tsx`에서 다음을 검증한다.
  - `학습 진도` 섹션과 `eCampus` 출처가 보인다.
  - 안내 문구 `eCampus 연동 후 확인할 수 있어요`가 보인다.
  - 실제 과목명이나 `%` 수치가 없다.
  - 미리보기 컨테이너에 `aria-hidden="true"`가 있다.
  - `eCampus 연동하기` 클릭 시 `onConnect`가 한 번 호출된다.

- [ ] **Step 2: 테스트가 컴포넌트 부재로 실패하는지 확인**

  Run: `npm run test:run -- src/dashboard/LearningProgressPanel.test.tsx`
  Expected: FAIL because `LearningProgressPanel` cannot be imported.

- [ ] **Step 3: 프레젠테이션 전용 컴포넌트 구현**

  `LearningProgressPanel.tsx`에 `LearningProgressPanelProps { onConnect(): void }`를 정의한다. 제목, 출처, 장식용 막대, 아래쪽 페이드, 안내 문구와 버튼만 렌더링하며 상태와 데이터 요청은 추가하지 않는다.

- [ ] **Step 4: 컴포넌트 테스트 통과 확인**

  Run: `npm run test:run -- src/dashboard/LearningProgressPanel.test.tsx`
  Expected: PASS.

- [ ] **Step 5: 컴포넌트 단위 커밋**

  ```bash
  git add frontend/src/dashboard/LearningProgressPanel.tsx frontend/src/dashboard/LearningProgressPanel.test.tsx
  git commit -m "feat: 학습 진도 잠금 카드 추가"
  ```

### Task 2: 캘린더 배치와 연동 관리 이동

**Files:**
- Modify: `frontend/src/dashboard/DashboardPage.tsx`
- Modify: `frontend/src/dashboard/DashboardPage.test.tsx`
- Modify: `frontend/src/shell/AppShell.tsx`
- Modify: `frontend/src/shell/AppShell.test.tsx`

**Interfaces:**
- Consumes: Task 1의 `LearningProgressPanel({ onConnect })`
- Produces: `DashboardPageProps.onOpenIntegrations?(): void`

- [ ] **Step 1: 대시보드 배치와 콜백 실패 테스트 작성**

  `DashboardPage.test.tsx`에서 `DashboardPage`에 `onOpenIntegrations={vi.fn()}`을 전달한다. `mini-calendar-panel` 안에서 날짜 탐색 다음에 학습 진도 섹션이 존재하고, 연동 버튼 클릭 시 콜백이 한 번 호출되는지 검증한다. 기존 모바일 테스트에는 패널을 접었을 때 달력과 학습 진도 카드가 동일한 `data-open="false"` 컨테이너 안에 남는다는 검증을 추가한다.

- [ ] **Step 2: AppShell 작업공간 이동 실패 테스트 작성**

  `AppShell.test.tsx`에서 캘린더의 `eCampus 연동하기` 버튼을 누른 뒤 `연동 관리` 제목과 기존 연동 카드가 보이고, 앱 레일의 `연동 관리` 버튼에 `aria-current="page"`가 설정되는지 검증한다.

- [ ] **Step 3: 관련 테스트가 새 동작 부재로 실패하는지 확인**

  Run: `npm run test:run -- src/dashboard/DashboardPage.test.tsx src/shell/AppShell.test.tsx`
  Expected: FAIL because the card and navigation callback are absent.

- [ ] **Step 4: 왼쪽 스택과 작업공간 이동 구현**

  `DashboardPage`에 선택적 `onOpenIntegrations` prop을 추가한다. `mini-calendar-panel` 안에 `MiniCalendar`와 `LearningProgressPanel`을 차례로 렌더링하고 버튼에 콜백을 연결한다. `AppShell`은 `onOpenIntegrations={() => navigate('integrations')}`를 전달한다.

- [ ] **Step 5: 대시보드와 셸 테스트 통과 확인**

  Run: `npm run test:run -- src/dashboard/DashboardPage.test.tsx src/shell/AppShell.test.tsx`
  Expected: PASS.

- [ ] **Step 6: 배치와 이동 단위 커밋**

  ```bash
  git add frontend/src/dashboard/DashboardPage.tsx frontend/src/dashboard/DashboardPage.test.tsx frontend/src/shell/AppShell.tsx frontend/src/shell/AppShell.test.tsx
  git commit -m "feat: 학습 진도 연동 동선 추가"
  ```

### Task 3: 잠금 카드 시각화와 반응형 정리

**Files:**
- Modify: `frontend/src/dashboard/calendar-refresh.css`
- Modify: `frontend/src/styles/app.test.ts`

**Interfaces:**
- Consumes: Task 1의 `learning-progress-*` 클래스와 Task 2의 `mini-calendar-panel` 배치
- Produces: 300px 데스크톱 왼쪽 열, 스티키 카드 스택, 블러·오버레이·페이드 스타일

- [ ] **Step 1: 스타일 계약 실패 테스트 작성**

  `app.test.ts`에서 다음 원시 CSS 계약을 검증한다.
  - `.unified-calendar-workspace`가 `300px minmax(0,1fr)`와 `gap:32px`를 사용한다.
  - `.mini-calendar-panel`이 세로 스택과 `gap`을 가지면서 기존 `position:sticky; top:80px`를 유지한다.
  - 미리보기 본문에 `filter:blur(...)`, 잠금 레이어에 반투명 배경이 있다.
  - 720px 이하에서 `.mini-calendar-panel`이 `position:static`으로 돌아간다.

- [ ] **Step 2: 스타일 테스트 실패 확인**

  Run: `npm run test:run -- src/styles/app.test.ts`
  Expected: FAIL because the layout still uses 280px and the card styles do not exist.

- [ ] **Step 3: 데스크톱·중간·모바일 스타일 구현**

  `calendar-refresh.css`에서 데스크톱 왼쪽 열을 300px로 변경한다. `mini-calendar-panel`을 세로 스택으로 만들고 카드, 장식 막대, 페이드, 블러 본문, 선명한 잠금 안내, 버튼의 상태 스타일을 추가한다. 1100px 이하에서는 왼쪽 열을 기존 비율에 맞춰 축소하고, 720px 이하에서는 기존 접이식 흐름을 유지한다.

- [ ] **Step 4: 스타일과 관련 테스트 통과 확인**

  Run: `npm run test:run -- src/styles/app.test.ts src/dashboard/LearningProgressPanel.test.tsx src/dashboard/DashboardPage.test.tsx src/shell/AppShell.test.tsx`
  Expected: PASS.

- [ ] **Step 5: 브라우저에서 시각 검증**

  별도 포트에서 Vite를 `--strictPort`로 실행하고 데스크톱, 1100px, 720px 이하를 확인한다. 미니 달력과 카드 폭 일치, 약 20px 이동한 주간 목록, 안내 문구 선명도, 과도하지 않은 블러, 스티키 동작, 모바일 접기 동작을 검증한다.

- [ ] **Step 6: 스타일 단위 커밋**

  ```bash
  git add frontend/src/dashboard/calendar-refresh.css frontend/src/styles/app.test.ts
  git commit -m "style: 학습 진도 미리보기 시각화 개선"
  ```

### Task 4: 전체 회귀 검증

**Files:**
- Verify only

**Interfaces:**
- Consumes: Tasks 1–3의 완성된 UI와 작업공간 이동
- Produces: 테스트와 프로덕션 빌드로 검증된 브랜치

- [ ] **Step 1: 전체 프론트엔드 테스트 실행**

  Run: `npm run test:run`
  Expected: 모든 테스트 PASS.

- [ ] **Step 2: 프로덕션 빌드 실행**

  Run: `npm run build`
  Expected: TypeScript와 Vite 빌드 PASS.

- [ ] **Step 3: 변경 범위 점검**

  `git diff origin/main...HEAD --stat`와 `git status --short`로 백엔드 변경이 없고 작업 트리가 깨끗한지 확인한다. 불필요한 샘플 데이터, 사용하지 않는 스타일, 디버그 코드가 없는지 점검한다.

- [ ] **Step 4: 최종 정리 커밋**

  검증 과정에서 정리할 내용이 생긴 경우 관련 파일만 스테이징해 `refactor: 학습 진도 미리보기 정리`로 커밋한다. 변경이 없으면 커밋하지 않는다.
