# Agent 라우팅 품질·채팅방 개선 설계

## 목표

LLM이 자연어 질문의 의도와 필드를 안정적으로 구조화하고, Tool-CRAG가 필요한 도구만 안전하게 조합하며, 같은 채팅방의 대화 문맥과 도구 결과를 다음 질문에서 활용하도록 개선한다. Agent 화면에서는 채팅방을 드롭다운이 아닌 왼쪽 베이지 사이드바에서 바로 전환·관리한다.

## 문제와 원칙

1. 구조화 라우터는 `with_structured_output`을 유지하고, 시스템 프롬프트에 대표 입력/출력 few-shot 예시를 추가한다. 예시는 정상 경로와 오인식 방지 경로를 함께 포함한다.
2. LLM 출력은 의미 판단의 단일 기준으로 사용한다. 로컬 로직은 날짜 산술·ISO 형식 검증, 허용 도구/필드 계약, 명백한 구조어 누출 차단만 담당한다.
3. `academic_search`로 후보를 만든 뒤 `academic_detail`을 호출한다. 후보가 하나면 자동 ID 주입, 여러 개면 HITL 선택, 없으면 재검색 질문으로 분기한다.
4. `planner_query`는 일정과 미배치 Todo snapshot을 한 번 조회한다. `deadline_summary`와 `schedule_analysis`는 같은 snapshot을 소비하며 중복 planner 호출을 만들지 않는다.
5. 조회 결과 formatter는 사용자가 요청한 범위와 도구 결과를 그대로 보여준다. 마감 목록, 충돌, 빈 시간 슬롯을 count만이 아니라 항목 목록으로 노출한다.
6. Todo 생성/수정/삭제는 top-level `operation`과 `todo_mutation` 작업을 일치시킨다. 누락된 작업을 `create`로 추정하지 않는다. 생성 후 시간표 배치는 `todo_mutation -> schedule_mutation` 순차 의존성을 유지한다.
7. 영구 SQLite chat store에는 human/ai/tool 메시지를 저장하고, LangGraph `MemorySaver`는 실행 중 체크포인트로만 사용한다. 라우터 문맥에는 orphan `ToolMessage`를 직접 넣지 않고, AI 답변과 압축된 도구 결과 요약을 사용한다.
8. 채팅방은 계정별 독립 `threadId`를 유지한다. 프론트 사이드바에서 새 방, 선택, 이름 변경, 삭제를 제공하고 선택한 방의 메시지를 API로 복원한다.

## 라우팅 계약

```json
{
  "intent": "planner_list | deadline_summary | schedule_analysis | notice_list | notice_search | notice_detail | composite_read | todo_create | todo_update | todo_delete | schedule_mutation | unsupported",
  "toolCandidates": ["planner_query", "deadline_summary"],
  "operation": "create | update | delete | place | move | resize | remove | null",
  "slots": {},
  "dateSpec": null,
  "confidence": 0.0
}
```

`todoQuery`는 실제 제목/과목 단서만 담고, `시간표와`, `미배치`, 기간 표현 같은 라우팅 단어는 담지 않는다. 기간은 `dateSpec` 의미를 우선하고, 실행기가 Asia/Seoul 기준 ISO 범위를 계산한다.

## few-shot 예시 범위

- `이번 주 시간표와 Todo 보여줘` → `composite_read`, `planner_query`, `todoQuery=null`
- `이번 주 시간표에서 충돌과 빈 시간 알려줘` → `schedule_analysis`, `planner_query + schedule_analysis`, `todoQuery=null`
- `9월 1일부터 9월 7일까지 과제 일정만 보여줘` → `planner_list`, `planner_query`, `todoQuery=과제`, `dateSpec=range`
- `내가 해야 할 일을 마감 순서대로 보여줘` → `deadline_summary`, `planner_query + deadline_summary`, 기간이 없으면 HITL
- `폭력예방교육 공지의 이수 기한 알려줘` → `notice_search`, 검색 후 후보 1건이면 `academic_detail` 자동 연결
- `내일 오전 10시에 회의 준비 일정 추가해줘` → `todo_create`, `operation=create`, `todo_mutation + schedule_mutation`
- `과제 복습 일정 삭제해줘` → `todo_delete`, `operation=delete`, `todo_resolve + todo_mutation`

## HITL 규칙

필수 필드가 빠지면 자연어 입력과 form 입력을 모두 허용한다. 입력은 기존 질문·pending field·선택된 Todo 문맥과 함께 LLM 재해석기에 전달하고, 로컬 fallback은 provider 오류일 때만 사용한다. 새 입력이 기존 pending field 답변이 아니라 명시적인 새 의도이면 기존 interrupt를 취소하고 새 질문으로 시작한다.

## 채팅방 UI 계약

- 기존 `select`는 제거한다.
- 왼쪽 베이지 패널에 방 목록을 최근 수정 순으로 표시한다.
- 각 방 항목 클릭으로 전환한다.
- 항목의 `•••` 메뉴에서 이름 변경/삭제를 실행한다.
- `+ 새 채팅`으로 독립 방을 만든다.
- 현재 방은 시각적으로 강조하고, 삭제 중인 방이 현재 방이면 목록의 첫 방 또는 빈 상태로 전환한다.

## 비범위

- 강의계획서에서 시험일을 파싱하는 `assessment_dates` 도구
- LLM이 실제 백엔드 mutation을 승인 없이 실행하는 경로
- MemorySaver를 영구 checkpointer로 교체하는 작업
