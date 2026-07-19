---
title: React StrictMode에서 모달 포커스 복원 레이스 방지하기
date: 2026-07-19
category: ui-bugs
module: weekly dashboard
problem_type: ui_bug
component: frontend_stimulus
symptoms:
  - StrictMode에서 모달이 열린 상태인데 포커스가 원래 실행 버튼으로 빠져나감
  - 모달을 닫을 때 원래 실행 버튼 대신 연결 해제된 모달 내부 요소가 복원 대상으로 남음
root_cause: async_timing
resolution_type: code_fix
severity: medium
related_components: [testing_framework]
tags: [react-strict-mode, modal-focus, focus-restoration, effect-replay, accessibility, weekly-board]
---

# React StrictMode에서 모달 포커스 복원 레이스 방지하기

## Problem

주간 일정 모달은 열릴 때 첫 조작 요소에 포커스를 주고, 닫힐 때 모달을 연 요소로 포커스를 돌려야 한다. 일반 렌더에서는 동작했지만 React `StrictMode`의 effect 재실행 중에는 아직 열린 모달 밖으로 포커스가 빠지거나, 실제 종료 시 원래 실행 요소를 잃는 문제가 있었다.

## Symptoms

- 모달을 연 직후 첫 조작 요소에 포커스가 갔다가 원래 카드로 되돌아갔다.
- 모달 종료 시 복원 대상이 이미 DOM에서 제거된 모달 내부 요소가 되었다.
- 모달에서 카드를 삭제해 실행 요소 자체가 사라지면 명시적인 대체 대상 없이는 포커스를 복원할 수 없었다.

## What Didn't Work

- effect 지역 변수에 `document.activeElement`를 저장하면 재실행된 setup이 모달 내부 요소를 새 실행 요소로 잘못 기억한다.
- cleanup에서 `setTimeout(0)`으로 복원만 지연하면, 재실행된 setup 뒤에 오래된 timer가 실행되어 열린 모달의 포커스를 빼앗는다.
- DOM 연결 여부를 확인하지 않고 저장된 요소에 포커스하면 일정 삭제처럼 실행 요소가 사라지는 흐름을 처리하지 못한다.

## Solution

복원 대상과 예약된 복원 작업을 effect 한 번이 아니라 모달 인스턴스 전체 수명에 속한 값으로 다룬다.

1. 원래 실행 요소는 `returnFocusRef`에 한 번만 저장한다. 현재 포커스가 모달 밖에 있을 때만 캡처해 재실행 시 모달 내부 요소로 덮어쓰지 않는다.
2. cleanup이 예약한 timer ID를 `restoreTimerRef`에 보관한다. 다음 setup이 시작되면 이전 cleanup의 timer를 취소한다.
3. 실제 unmount 뒤에는 저장한 요소의 `isConnected`를 확인한다. 실행 요소가 삭제됐다면 날짜별 `새 할 일` 버튼처럼 연결된 의미상 대체 대상으로 포커스를 보낸다.

구현은 [WeeklyItemDialog.tsx](../../../frontend/src/dashboard/WeeklyItemDialog.tsx)에 있다. 핵심 구조는 다음과 같다.

```tsx
const returnFocusRef = useRef<HTMLElement | null>(null);
const restoreTimerRef = useRef<number | null>(null);

useEffect(() => {
  const dialog = dialogRef.current;
  if (restoreTimerRef.current !== null) {
    window.clearTimeout(restoreTimerRef.current);
    restoreTimerRef.current = null;
  }

  if (!returnFocusRef.current
    && document.activeElement instanceof HTMLElement
    && !dialog?.contains(document.activeElement)) {
    returnFocusRef.current = document.activeElement;
  }

  return () => {
    restoreTimerRef.current = window.setTimeout(() => {
      if (returnFocusRef.current?.isConnected) returnFocusRef.current.focus();
      else if (returnFocusLabel) Array.from(
        document.querySelectorAll<HTMLElement>('[aria-label]'),
      ).find((element) =>
        element.getAttribute('aria-label') === returnFocusLabel
      )?.focus();
      restoreTimerRef.current = null;
    }, 0);
  };
}, [returnFocusLabel]);
```

## Why This Works

이 회귀 테스트가 다루는 StrictMode effect 재실행에서는 cleanup 뒤 setup이 다시 실행될 수 있다. 첫 cleanup이 만든 비동기 작업은 두 번째 setup보다 늦게 실행되므로, 취소하지 않으면 이미 다시 열린 모달의 상태를 덮어쓴다.

`returnFocusRef`는 두 setup 사이에서도 동일한 실행 요소를 유지한다. `restoreTimerRef`는 재실행 setup이 오래된 복원 작업을 취소하게 한다. 실제 unmount 뒤에는 setup이 다시 오지 않으므로 마지막 복원 timer만 실행된다. `isConnected`와 대체 대상은 일정 삭제로 원래 카드가 사라지는 정상적인 사용자 흐름까지 안전하게 처리한다.

회귀 검증은 [WeeklyItemDialog.test.tsx](../../../frontend/src/dashboard/WeeklyItemDialog.test.tsx)에서 모달을 실제 `StrictMode`로 감싼 뒤 다음 두 계약을 확인한다.

- cleanup timer가 실행될 시간 뒤에도 포커스가 모달 내부에 남는다.
- 실제 unmount 뒤에는 최초 실행 요소로 포커스가 돌아간다.

삭제 통합 흐름은 [DashboardPage.test.tsx](../../../frontend/src/dashboard/DashboardPage.test.tsx)에서 사라진 카드 대신 해당 날짜의 추가 버튼으로 포커스가 복원되는지 검증한다.

## Prevention

- effect cleanup에서 timer나 animation frame을 예약하면 ID를 저장하고 다음 setup에서 취소한다.
- 모달 실행 요소는 effect 호출별 지역 변수가 아니라 모달 수명에 맞는 ref로 보관한다.
- 실행 요소 캡처 시 현재 포커스가 모달 밖인지 확인한다.
- 복원 직전에 대상의 DOM 연결 여부를 검사하고 안정적인 대체 대상을 정한다.
- focus, timer, listener, portal처럼 effect cleanup에 의존하는 UI에는 `StrictMode` 회귀 테스트를 둔다.
- 테스트가 `document.body`에 직접 추가한 실행 요소는 테스트마다 제거해 격리한다.

## Related Issues

- [주간 7일 Todo 보드 설계](../../superpowers/specs/2026-07-19-weekly-seven-day-todo-board-design.md)
- [기존 캘린더 연동 모달](../../../frontend/src/import/CalendarIntegrationDialog.tsx)
