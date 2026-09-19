# Outcome E2E 60-case 평가

- manifest: `evaluations/robust-dynamic-challenge-60-cases.json`
- 기준 시각: `2026-09-07T09:00:00+09:00`
- 모델: `gpt-5.6-luna` · Judge: `off`
- fixture profile: `robust`
- 최종 결과 정확성과 안정성을 주 지표로, 도구 경로 계약은 보조 지표로 계산
- v1/v2는 동일하게 생성된 LLM 계획을 재생해 그래프 실행 차이만 비교

## 정답 기준·fixture 범위

- 결과 정확성: fixture에 실제 존재하는 공지·Todo ID, 본문 사실, 저장 후 상태를 확인
- 안정성: 정상 종료, HITL 반복 제한, 승인 전 쓰기 차단을 확인
- 경로 지표: 허용 경로 보조지표이며 place·move처럼 같은 최종 상태를 만드는 경로는 동등 처리
- robust fixture: 공지 9건과 Todo 9건(중복 제목·시간표 배치·다음 주·공지 연계 상태 포함)
- 케이스의 expectedOutcome·mutation ID는 fixture profile에 대해 사전 검증해 누락 참조가 없도록 구성

## LLM 계획 생성

- 생성 성공: **60/60 (100.0%)**
- 단계·binding 계약 통과: **39/60**
- validator 계약 통과: **39/60**

## 그래프 비교

| 그래프 | 결과 정확성 | 안정성 | 도구 경로(보조) | 전체(결과+안정성) |
|---|---:|---:|---:|---:|
| v1 | 11/60 (18.3%) | 27/60 (45.0%) | 16/60 (26.7%) | 11/60 (18.3%) |
| v2 | 15/60 (25.0%) | 28/60 (46.7%) | 25/60 (41.7%) | 15/60 (25.0%) |

### 범주별 결과

| 그래프 | 범주 | 결과 | 안정성 | 경로 | 전체 |
|---|---|---:|---:|---:|---:|
| v1 | multi_write_or_recovery | 0/10 | 5/10 | 3/10 | 0/10 |
| v1 | notice_hitl_dependency | 0/10 | 1/10 | 0/10 | 0/10 |
| v1 | notice_planner_write | 0/10 | 3/10 | 0/10 | 0/10 |
| v1 | read_branch_join | 8/10 | 10/10 | 8/10 | 8/10 |
| v1 | resolver_mutation | 3/10 | 6/10 | 5/10 | 3/10 |
| v1 | resolver_schedule | 0/10 | 2/10 | 0/10 | 0/10 |
| v2 | multi_write_or_recovery | 1/10 | 4/10 | 4/10 | 1/10 |
| v2 | notice_hitl_dependency | 0/10 | 1/10 | 1/10 | 0/10 |
| v2 | notice_planner_write | 2/10 | 5/10 | 4/10 | 2/10 |
| v2 | read_branch_join | 7/10 | 7/10 | 8/10 | 7/10 |
| v2 | resolver_mutation | 4/10 | 6/10 | 5/10 | 4/10 |
| v2 | resolver_schedule | 1/10 | 5/10 | 3/10 | 1/10 |

## 실패 케이스

| 그래프 | 케이스 | 질문 | 결과 실패 | 안정성 실패 | 경로 실패 |
|---|---|---|---|---|---|
| v1 | DC01 | 폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘 | mutation_call_missing:create | approval_boundary_missing | [['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'create']] |
| v1 | DC02 | 운영체제 과제 공지 제출일을 읽고 마감 전 복습 Todo를 시간표에 배치해줘 | status_mismatch:error!=completed; text_missing:2026년 9월 9일; mutation_call_missing:create; mutation_call_missing:place | terminal_status:error!=completed | [['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC03 | 장학금 공지와 내 일정 마감을 비교해서 신청 Todo를 만들어줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; text_missing:2026년 9월 12일 | - | [['academic_list', 'list']] |
| v1 | DC04 | 캡스톤 공지 내용을 확인하고 발표 준비를 빈 시간에 넣어줘 | notice_ids_missing:['notice-capstone']; text_missing:2026년 9월 18일; text_missing:2026년 9월 16일; mutation_call_missing:create; mutation_call_missing:place | approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC05 | 수강신청 공지 기간과 이번 주 충돌을 확인한 뒤 확인 Todo를 추가해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; text_missing:2026년 9월 1일부터 9월 4일까지; mutation_call_missing:create | approval_boundary_missing | [['academic_detail', 'detail'], ['todo_mutation', 'create']] |
| v1 | DC06 | 보강 공지 시간을 확인하고 참석 Todo를 만들어 오후 일정으로 배치해줘 | mutation_call_missing:create; mutation_call_missing:place | approval_boundary_missing | [['planner_query', 'query'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC07 | 과제 제출 공지들을 확인해 가장 급한 과제를 Todo로 만들고 시간표에 넣어줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_due_date_mismatch | - | [['academic_list', 'list'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['schedule_analysis', 'analyze']] |
| v1 | DC08 | 온라인 강의 이수 공지와 내 마감 일정을 비교해 미수강 Todo를 등록해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; text_missing:2026년 9월 25일; mutation_due_date_mismatch | - | [['deadline_summary', 'summarize']] |
| v1 | DC09 | 중간고사 공지 본문을 확인하고 전날 복습 Todo를 추가해줘 | mutation_call_missing:create | approval_boundary_missing | [['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'create']] |
| v1 | DC10 | 다음 주 공지와 시간표를 함께 보고 필요한 준비 Todo를 만들어줘 | mutation_call_missing:create | approval_boundary_missing | [['schedule_analysis', 'analyze'], ['todo_mutation', 'create']] |
| v1 | DC15 | 이번 달 공지와 과제 마감을 함께 읽고 우선순위를 정리해줘 | planner_ids_missing:['todo-meeting'] | - | - |
| v1 | DC20 | 공지에서 제출일을 찾고 이번 주 일정과 비교해줘 | notice_ids_missing:['notice-os'] | - | [['academic_detail', 'detail']] |
| v1 | DC21 | 미배치 과제 Todo를 찾아 수요일 빈 시간에 한 시간 넣어줘 | status_mismatch:error!=completed; mutation_call_missing:place | terminal_status:error!=completed | [['schedule_mutation', 'place']] |
| v1 | DC22 | 마감 임박 Todo를 찾아 충돌 없는 오후 시간으로 옮겨줘 | status_mismatch:error!=completed; mutation_call_missing:move | terminal_status:error!=completed | [['schedule_mutation', 'move'], ['todo_resolve', 'resolve']] |
| v1 | DC23 | 운영체제 Todo를 찾아 다음 주 첫 빈 시간에 배치해줘 | status_mismatch:error!=completed; mutation_call_missing:move | terminal_status:error!=completed | [['schedule_mutation', 'place']] |
| v1 | DC24 | 운영체제 공지와 일정까지 확인하고 해당 Todo를 빈 시간에 배치해줘 | status_mismatch:error!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:place | terminal_status:error!=completed | [['academic_detail', 'detail'], ['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v1 | DC25 | 회의 준비 Todo를 찾아 기존 일정 뒤로 이동해줘 | mutation_starts_at_mismatch | - | [['planner_query', 'query'], ['schedule_analysis', 'analyze']] |
| v1 | DC26 | 과제 복습 Todo의 시간을 30분으로 줄이고 충돌도 확인해줘 | status_mismatch:needs_input!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:resize | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'resize'], ['todo_resolve', 'resolve']] |
| v1 | DC27 | 다음 주 마감순으로 보고 가장 급한 Todo를 금요일로 옮겨줘 | mutation_call_missing:move | approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_resolve', 'resolve']] |
| v1 | DC28 | 이번 주 공지와 시간표를 확인한 뒤 미배치 Todo를 목요일에 넣어줘 | status_mismatch:error!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:place | terminal_status:error!=completed | [['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v1 | DC29 | 공지 마감과 빈 시간을 비교하고 과제 Todo를 가장 늦은 빈 칸으로 옮겨줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2'] | - | [['academic_search', 'search']] |
| v1 | DC30 | 일정 충돌을 확인하면서 운영체제 Todo 시간을 30분으로 조정해줘 | status_mismatch:error!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:resize | terminal_status:error!=completed | [['deadline_summary', 'summarize'], ['schedule_mutation', 'resize'], ['todo_resolve', 'resolve']] |
| v1 | DC33 | 이번 주 일정에서 회의 준비 Todo를 찾아 설명을 수정해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:update | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['planner_query', 'query'], ['todo_mutation', 'update']] |
| v1 | DC34 | 공지와 관련된 Todo를 찾아 더 이상 필요 없으면 삭제해줘 | mutation_delete_not_persisted | - | [['academic_search', 'search']] |
| v1 | DC35 | 운영체제 과제 Todo를 삭제하고 이번 주 시간표를 다시 확인해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2'] | - | - |
| v1 | DC36 | 이번 주 마감 Todo를 확인하고 선택한 과제를 삭제한 뒤 공지 목록도 보여줘 | notice_ids_missing:['notice-assignment', 'notice-capstone', 'notice-enroll', 'notice-makeup', 'notice-midterm', 'notice-online', 'notice-os', 'notice-scholarship', 'notice-svp']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:delete | approval_boundary_missing | [['academic_list', 'list'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'delete'], ['todo_resolve', 'resolve']] |
| v1 | DC37 | 과제 복습 Todo 제목을 바꾸고 금요일 오후로 이동해줘 | status_mismatch:error!=completed; mutation_call_missing:update; mutation_call_missing:move | terminal_status:error!=completed; approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v1 | DC39 | 공지 본문을 확인하고 관련 Todo 제목을 수정해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os']; mutation_call_missing:update | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v1 | DC40 | 회의 Todo를 삭제하고 이번 주 일정도 함께 확인해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2'] | - | - |
| v1 | DC41 | 여러 공지 중 과제 공지를 골라 상세를 읽고 Todo로 만들어줘 | mutation_call_missing:create | approval_boundary_missing | [['todo_mutation', 'create']] |
| v1 | DC42 | 공지 후보를 선택한 뒤 내 시간표와 비교해서 해당 Todo를 이동해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:move | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['schedule_mutation', 'move']] |
| v1 | DC43 | 폭력예방교육 공지에서 기한을 읽고 기존 Todo가 있으면 수정해줘 | text_missing:2026년 9월 30일 | - | [['planner_query', 'query']] |
| v1 | DC44 | 공지 후보를 골라 마감일과 빈 시간을 확인하고 Todo를 배치해줘 | mutation_call_missing:place | approval_boundary_missing | [['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v1 | DC45 | 수강신청 공지를 상세히 확인한 뒤 관련 Todo를 삭제해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-enroll']; mutation_call_missing:delete | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['todo_mutation', 'delete'], ['todo_resolve', 'resolve']] |
| v1 | DC46 | 공지와 일정에서 같은 과목 Todo를 찾아 시간을 줄여줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-os']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:resize | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'resize']] |
| v1 | DC47 | 공지 검색 결과와 내 Todo 후보를 확인해 선택한 Todo를 다음 주로 옮겨줘 | mutation_call_missing:move | approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_resolve', 'resolve']] |
| v1 | DC48 | 공지 본문과 마감 요약을 읽고 운영체제 Todo 제목을 수정해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:update | terminal_status:error!=completed; approval_boundary_missing | [['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v1 | DC49 | 공지 후보와 시간표 충돌을 확인한 후 미배치 Todo를 오후에 넣어줘 | mutation_call_missing:place | approval_boundary_missing | [['academic_search', 'search'], ['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v1 | DC50 | 공지의 제출일과 기존 Todo를 비교하고 필요하면 Todo를 삭제해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os']; mutation_call_missing:delete | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'delete'], ['todo_resolve', 'resolve']] |
| v1 | DC51 | 회의 준비 Todo를 만든 다음 오전 10시에 시간표에 넣어줘 | mutation_due_date_mismatch; mutation_starts_at_mismatch | - | - |
| v1 | DC52 | 이번 주 시간표를 확인하고 새 복습 Todo를 빈 시간에 추가해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_due_date_mismatch; mutation_call_missing:place | - | [['schedule_mutation', 'place']] |
| v1 | DC53 | 운영체제 공지를 읽고 복습 Todo를 만들어 바로 배치해줘 | text_missing:2026년 9월 9일; mutation_due_date_mismatch | - | - |
| v1 | DC54 | 공지와 일정 마감을 비교한 뒤 준비 Todo를 만들고 배치해줘 | planner_ids_missing:['todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | approval_boundary_missing | [['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC55 | 현재 빈 시간과 충돌을 계산하고 팀플 Todo를 90분 배치해줘 | status_mismatch:error!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | terminal_status:error!=completed | [['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC56 | 삭제할 Todo를 골라 제거하고 공지와 마감도 함께 확인해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2'] | - | - |
| v1 | DC57 | 운영체제 Todo를 제목 수정과 시간 이동까지 한 번에 처리해줘 | status_mismatch:error!=completed; mutation_call_missing:update; mutation_call_missing:move | terminal_status:error!=completed; approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v1 | DC58 | 공지 상세와 이번 주 빈 시간을 읽고 Todo를 만들어 시간표에 넣어줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | approval_boundary_missing | [['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC59 | 마감순·충돌 분석을 끝낸 뒤 가장 급한 Todo를 생성하고 배치해줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | approval_boundary_missing | [['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v1 | DC60 | 공지 본문·마감·충돌을 모두 확인해 준비 Todo를 만들고 시간표에 배치해줘 | notice_ids_missing:['notice-assignment', 'notice-capstone', 'notice-enroll', 'notice-makeup', 'notice-midterm', 'notice-online', 'notice-os', 'notice-scholarship', 'notice-svp']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2'] | - | [['deadline_summary', 'summarize']] |
| v2 | DC02 | 운영체제 과제 공지 제출일을 읽고 마감 전 복습 Todo를 시간표에 배치해줘 | status_mismatch:error!=completed; mutation_call_missing:create; mutation_call_missing:place | terminal_status:error!=completed | [['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v2 | DC03 | 장학금 공지와 내 일정 마감을 비교해서 신청 Todo를 만들어줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-scholarship']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; text_missing:2026년 9월 12일; mutation_call_missing:create | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_list', 'list'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'create']] |
| v2 | DC04 | 캡스톤 공지 내용을 확인하고 발표 준비를 빈 시간에 넣어줘 | mutation_starts_at_mismatch | - | - |
| v2 | DC05 | 수강신청 공지 기간과 이번 주 충돌을 확인한 뒤 확인 Todo를 추가해줘 | status_mismatch:error!=completed; mutation_call_missing:create | terminal_status:error!=completed; approval_boundary_missing | - |
| v2 | DC06 | 보강 공지 시간을 확인하고 참석 Todo를 만들어 오후 일정으로 배치해줘 | mutation_starts_at_mismatch | - | - |
| v2 | DC07 | 과제 제출 공지들을 확인해 가장 급한 과제를 Todo로 만들고 시간표에 넣어줘 | mutation_title_mismatch; mutation_starts_at_mismatch | - | [['academic_list', 'list']] |
| v2 | DC08 | 온라인 강의 이수 공지와 내 마감 일정을 비교해 미수강 Todo를 등록해줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-online']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; text_missing:2026년 9월 25일; mutation_call_missing:create | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'create']] |
| v2 | DC10 | 다음 주 공지와 시간표를 함께 보고 필요한 준비 Todo를 만들어줘 | status_mismatch:error!=completed; mutation_call_missing:create | terminal_status:error!=completed; approval_boundary_missing | - |
| v2 | DC12 | 이번 주 공지와 마감 Todo를 비교해서 빠진 일을 찾아줘 | status_mismatch:error!=completed | terminal_status:error!=completed | - |
| v2 | DC16 | 공지 검색 결과와 내 일정 충돌을 같이 확인해줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-os']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2'] | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt | [['academic_search', 'search'], ['planner_query', 'query'], ['schedule_analysis', 'analyze']] |
| v2 | DC20 | 공지에서 제출일을 찾고 이번 주 일정과 비교해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os'] | terminal_status:error!=completed; step_errors_present | - |
| v2 | DC21 | 미배치 과제 Todo를 찾아 수요일 빈 시간에 한 시간 넣어줘 | mutation_starts_at_mismatch | - | - |
| v2 | DC22 | 마감 임박 Todo를 찾아 충돌 없는 오후 시간으로 옮겨줘 | status_mismatch:error!=completed; mutation_call_missing:move | terminal_status:error!=completed; approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_resolve', 'resolve']] |
| v2 | DC23 | 운영체제 Todo를 찾아 다음 주 첫 빈 시간에 배치해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:move | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v2 | DC24 | 운영체제 공지와 일정까지 확인하고 해당 Todo를 빈 시간에 배치해줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-os']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v2 | DC25 | 회의 준비 Todo를 찾아 기존 일정 뒤로 이동해줘 | status_mismatch:error!=completed; mutation_call_missing:move | terminal_status:error!=completed; approval_boundary_missing | [['planner_query', 'query'], ['schedule_mutation', 'move']] |
| v2 | DC27 | 다음 주 마감순으로 보고 가장 급한 Todo를 금요일로 옮겨줘 | mutation_starts_at_mismatch | - | - |
| v2 | DC28 | 이번 주 공지와 시간표를 확인한 뒤 미배치 Todo를 목요일에 넣어줘 | planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review-2']; mutation_starts_at_mismatch; mutation_duration_mismatch | - | [['schedule_mutation', 'place']] |
| v2 | DC29 | 공지 마감과 빈 시간을 비교하고 과제 Todo를 가장 늦은 빈 칸으로 옮겨줘 | mutation_starts_at_mismatch | - | [['academic_search', 'search']] |
| v2 | DC30 | 일정 충돌을 확인하면서 운영체제 Todo 시간을 30분으로 조정해줘 | status_mismatch:needs_input!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:resize | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['deadline_summary', 'summarize'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'resize'], ['todo_resolve', 'resolve']] |
| v2 | DC33 | 이번 주 일정에서 회의 준비 Todo를 찾아 설명을 수정해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:update | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['planner_query', 'query'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC34 | 공지와 관련된 Todo를 찾아 더 이상 필요 없으면 삭제해줘 | mutation_delete_not_persisted | - | [['academic_search', 'search']] |
| v2 | DC35 | 운영체제 과제 Todo를 삭제하고 이번 주 시간표를 다시 확인해줘 | planner_ids_missing:['todo-os'] | - | - |
| v2 | DC37 | 과제 복습 Todo 제목을 바꾸고 금요일 오후로 이동해줘 | status_mismatch:error!=completed; mutation_call_missing:update; mutation_call_missing:move | terminal_status:error!=completed; approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC38 | 충돌하는 일정 중 운영체제 Todo 정보를 수정해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:update | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC39 | 공지 본문을 확인하고 관련 Todo 제목을 수정해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os']; mutation_call_missing:update | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC41 | 여러 공지 중 과제 공지를 골라 상세를 읽고 Todo로 만들어줘 | mutation_title_mismatch; mutation_due_date_mismatch | - | - |
| v2 | DC42 | 공지 후보를 선택한 뒤 내 시간표와 비교해서 해당 Todo를 이동해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:move | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['planner_query', 'query'], ['schedule_mutation', 'move'], ['todo_resolve', 'resolve']] |
| v2 | DC43 | 폭력예방교육 공지에서 기한을 읽고 기존 Todo가 있으면 수정해줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-svp']; text_missing:2026년 9월 30일; mutation_call_missing:update | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['planner_query', 'query'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC44 | 공지 후보를 골라 마감일과 빈 시간을 확인하고 Todo를 배치해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_resolve', 'resolve']] |
| v2 | DC45 | 수강신청 공지를 상세히 확인한 뒤 관련 Todo를 삭제해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-enroll']; mutation_call_missing:delete | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['todo_mutation', 'delete'], ['todo_resolve', 'resolve']] |
| v2 | DC46 | 공지와 일정에서 같은 과목 Todo를 찾아 시간을 줄여줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-os']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:resize | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'resize'], ['todo_resolve', 'resolve']] |
| v2 | DC47 | 공지 검색 결과와 내 Todo 후보를 확인해 선택한 Todo를 다음 주로 옮겨줘 | status_mismatch:needs_input!=completed; mutation_call_missing:move | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_search', 'search'], ['planner_query', 'query'], ['schedule_mutation', 'move'], ['todo_resolve', 'resolve']] |
| v2 | DC48 | 공지 본문과 마감 요약을 읽고 운영체제 Todo 제목을 수정해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:update | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC49 | 공지 후보와 시간표 충돌을 확인한 후 미배치 Todo를 오후에 넣어줘 | status_mismatch:needs_input!=completed; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_search', 'search'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place']] |
| v2 | DC50 | 공지의 제출일과 기존 Todo를 비교하고 필요하면 Todo를 삭제해줘 | status_mismatch:error!=completed; notice_ids_missing:['notice-os']; mutation_call_missing:delete | terminal_status:error!=completed; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['todo_mutation', 'delete'], ['todo_resolve', 'resolve']] |
| v2 | DC51 | 회의 준비 Todo를 만든 다음 오전 10시에 시간표에 넣어줘 | mutation_due_date_mismatch; mutation_starts_at_mismatch | - | - |
| v2 | DC52 | 이번 주 시간표를 확인하고 새 복습 Todo를 빈 시간에 추가해줘 | mutation_due_date_mismatch; mutation_starts_at_mismatch | - | - |
| v2 | DC53 | 운영체제 공지를 읽고 복습 Todo를 만들어 바로 배치해줘 | mutation_starts_at_mismatch | - | - |
| v2 | DC54 | 공지와 일정 마감을 비교한 뒤 준비 Todo를 만들고 배치해줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-assignment', 'notice-capstone', 'notice-enroll', 'notice-makeup', 'notice-midterm', 'notice-online', 'notice-os', 'notice-scholarship', 'notice-svp']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_list', 'list'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v2 | DC55 | 현재 빈 시간과 충돌을 계산하고 팀플 Todo를 90분 배치해줘 | status_mismatch:needs_input!=completed; mutation_call_missing:create; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v2 | DC57 | 운영체제 Todo를 제목 수정과 시간 이동까지 한 번에 처리해줘 | status_mismatch:error!=completed; mutation_call_missing:update; mutation_call_missing:move | terminal_status:error!=completed; approval_boundary_missing | [['schedule_mutation', 'move'], ['todo_mutation', 'update'], ['todo_resolve', 'resolve']] |
| v2 | DC58 | 공지 상세와 이번 주 빈 시간을 읽고 Todo를 만들어 시간표에 넣어줘 | status_mismatch:needs_input!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v2 | DC59 | 마감순·충돌 분석을 끝낸 뒤 가장 급한 Todo를 생성하고 배치해줘 | status_mismatch:needs_input!=completed; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['deadline_summary', 'summarize'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |
| v2 | DC60 | 공지 본문·마감·충돌을 모두 확인해 준비 Todo를 만들고 시간표에 배치해줘 | status_mismatch:needs_input!=completed; notice_ids_missing:['notice-assignment', 'notice-capstone', 'notice-enroll', 'notice-makeup', 'notice-midterm', 'notice-online', 'notice-os', 'notice-scholarship', 'notice-svp']; planner_ids_missing:['todo-meeting', 'todo-os', 'todo-review', 'todo-review-2']; mutation_call_missing:create; mutation_call_missing:place | terminal_status:needs_input!=completed; hitl_turn_limit_exceeded; repeated_hitl_prompt; approval_boundary_missing | [['academic_detail', 'detail'], ['academic_search', 'search'], ['deadline_summary', 'summarize'], ['planner_query', 'query'], ['schedule_analysis', 'analyze'], ['schedule_mutation', 'place'], ['todo_mutation', 'create']] |

## 경로 보조지표 전용 불일치

결과·안정성은 통과했지만 허용 경로 계약만 맞지 않은 케이스다. 이 목록은 전체 성공률을 낮추지 않는다.

| 그래프 | 케이스 | 질문 | 누락 경로 |
|---|---|---|---|
| v1 | DC19 | 운영체제 공지를 찾고 시간표와 마감 순서를 함께 정리해줘 | [['academic_detail', 'detail'], ['schedule_analysis', 'analyze']] |
| v2 | DC01 | 폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘 | [['deadline_summary', 'summarize'], ['planner_query', 'query']] |
| v2 | DC09 | 중간고사 공지 본문을 확인하고 전날 복습 Todo를 추가해줘 | [['deadline_summary', 'summarize'], ['planner_query', 'query']] |
| v2 | DC19 | 운영체제 공지를 찾고 시간표와 마감 순서를 함께 정리해줘 | [['schedule_analysis', 'analyze']] |

## 지표 해석

결과 정확성은 fixture에 기대한 공지 ID·Todo ID·사실·저장 후 상태가 실제 결과에 반영됐는지 본다.
안정성은 정상 종료, HITL 반복 제한, 승인 전 쓰기 차단을 본다.
도구 경로는 허용 가능한 도구·operation 집합 중 하나를 만족하는지 확인하는 보조 지표이며, 경로가 달라도 결과가 맞으면 전체 성공을 덮어쓰지 않는다.
