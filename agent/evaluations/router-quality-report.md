# Serinder Agent 라우터 품질 평가

- 생성 시각: `2026-09-07T17:07:17.173641+09:00`
- 기준 시각: `2026-09-07T10:00:00+09:00`
- 평가 범위: 라우터 계획·날짜 정규화·Tool-CRAG 선택 단계
- 안전 범위: 실제 Java 백엔드 호출과 Todo 변경은 수행하지 않음

## 측정 방법

30개 대표 쿼리를 공지 조회·일정 조회·마감·충돌 분석·Todo 생성/수정/삭제·상대 날짜·복합 요청으로 나눠 평가했다. 각 케이스에 선언한 intent, 도구 집합, 필수 필드, CRUD operation, CRAG 결과를 실제 계획과 비교했다.

## 경로별 요약

| 경로 | 성공 | 전체 | 성공률 | 라우팅 정확도 | 필드 완성도 | CRAG 판정 | mutation operation | read operation schema |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| llm | 48 | 60 | 80.0% | 91.7% | 86.7% | 98.3% | 13/16 | 66.7% |
| fallback | 22 | 60 | 36.7% | 70.0% | 56.7% | 90.0% | 14/16 | 96.7% |

## 반복 안정성

| 경로 | 의미적으로 안정한 케이스 | 전체 케이스 | 안정성 | 변동 케이스 |
|---|---:|---:|---:|---|
| llm | 25 | 30 | 83.3% | Q03, Q15, Q21, Q28, Q30 |
| fallback | 30 | 30 | 100.0% | - |

## 이전 9개 회귀 쿼리 비교

동일한 첫 9개 쿼리에서 과거 사용자 수동 로그의 완전 성공은 **1/9 (11.1%)**, 현재 LLM 계획의 strict 성공은 **7/9 (77.8%)**로 집계됐다. 차이는 **+66.7%p**다.

> 과거 값은 동일한 실행 harness로 수집한 값이 아니라 당시 사용자 테스트 transcript를 기준으로 분류한 값이다. 따라서 제품 전체 정확도가 아니라 회귀 비교용 지표로 해석해야 한다.

| ID | 이전 관찰 | 현재 strict 결과 |
|---|---|---|
| Q01 | 부분 성공 — 수량 요약만 반환되고 목록 조회가 누락됨 | 성공 |
| Q02 | 실패 — 기간 입력 HITL이 반복됨 | 성공 |
| Q03 | 부분 성공 — 범위 밖 미배치 Todo가 섞이거나 필터가 불안정함 | 실패/부분 |
| Q04 | 실패 — 요청 범위가 현재 주로 바뀌거나 빈 결과 반환 | 성공 |
| Q05 | 실패 — 상대 날짜 전달 뒤 백엔드 400 또는 일부 실패 | 성공 |
| Q06 | 실패 — 검색어·공지 식별자 HITL이 반복됨 | 성공 |
| Q07 | 실패 — 충돌 분석 요청이 일반 조회·공지 검색으로 잘못 라우팅됨 | 성공 |
| Q08 | 부분 성공 — 공지·일정 수량 요약만 반환되고 복합 결과가 누락됨 | 실패/부분 |
| Q09 | 성공 — 수정 승인 후 저장 완료 | 성공 |

## 쿼리별 현재 결과

| 실행 | ID | 질의 | intent | 도구 | 필드 | CRAG | 최종 | 실패 원인 |
|---:|---|---|---|---|---|---|---|---|
| 1 | Q01 | 이번 주 시간표와 Todo 보여줘 | `composite_read` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q02 | 내가 해야 할 일을 마감 순서대로 보여줘 | `deadline_summary` | `planner_query, deadline_summary` | OK | `clarify` | OK | - |
| 1 | Q03 | 9월 1일부터 9월 7일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q04 | 9월 1일부터 9월 12일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q05 | 내일 오전 10시에 회의 준비 일정 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 1 | Q06 | 폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘 | `notice_detail` | `academic_search, academic_detail` | OK | `allow` | OK | - |
| 1 | Q07 | 이번 주 시간표에서 일정이 겹치는지 확인하고 빈 시간도 알려줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 1 | Q08 | 이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘 | `composite_read` | `academic_list, planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True |
| 1 | Q09 | 과제 복습 일정 수정해줘 | `todo_update` | `todo_resolve, todo_mutation` | OK | `allow` | OK | - |
| 1 | Q10 | 오늘 시간표 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q11 | 다음 주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q12 | 지난주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q13 | 9월 4일 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q14 | 운영체제 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `clarify` | OK | - |
| 1 | Q15 | 이번 주 미배치 Todo만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True |
| 1 | Q16 | 이번 주 남은 Todo 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q17 | 최근 공지 목록 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 1 | Q18 | 공지사항 전체 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 1 | Q19 | 폭력예방교육 공지 내용 요약해줘 | `notice_detail` | `academic_search, academic_detail` | OK | `allow` | FAIL | intent:notice_detail!=notice_search; tools:['academic_search', 'academic_detail']!=['academic_search'] |
| 1 | Q20 | 공지에서 수강신청 일정 찾아줘 | `notice_search` | `academic_search` | FAIL | `allow` | FAIL | slot:query='수강신청 일정'!='수강신청' |
| 1 | Q21 | 공지 본문 자세히 읽어줘 | `notice_detail` | `academic_search, academic_detail` | OK | `allow` | FAIL | cragStatus:allow!=clarify; cragMissing:[] |
| 1 | Q22 | 다음 주 빈 시간 알려줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 1 | Q23 | 오늘 일정 겹침 확인해줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 1 | Q24 | 내일 오후 2시에 운영체제 복습 Todo를 90분 일정으로 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 1 | Q25 | 다음 주 금요일 오전 9시에 과제 제출 Todo를 60분 일정으로 등록해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 1 | Q26 | 9월 4일 오후 7시에 발표 준비 Todo를 30분 일정으로 만들어줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 1 | Q27 | 운영체제 과제 삭제해줘 | `todo_delete` | `todo_resolve, todo_mutation` | OK | `allow` | OK | - |
| 1 | Q28 | 과제 복습을 다음 주 화요일 오전 11시로 옮겨줘 | `schedule_mutation` | `todo_resolve, schedule_mutation` | OK | `clarify` | OK | - |
| 1 | Q29 | 과제 복습 일정 시간을 30분으로 줄여줘 | `todo_update` | `todo_resolve, todo_mutation` | FAIL | `allow` | FAIL | intent:todo_update!=schedule_mutation; tools:['todo_resolve', 'todo_mutation']!=['todo_resolve', 'schedule_mutation']; slot:targetQuery='과제 복습 일정'!='과제 복습'; operation:update!=resize |
| 1 | Q30 | 오늘 날씨 알려줘 | `unsupported` | `-` | OK | `deny` | OK | - |
| 2 | Q01 | 이번 주 시간표와 Todo 보여줘 | `composite_read` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q02 | 내가 해야 할 일을 마감 순서대로 보여줘 | `deadline_summary` | `planner_query, deadline_summary` | OK | `clarify` | OK | - |
| 2 | Q03 | 9월 1일부터 9월 7일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:todoQuery='9월 1일부터 9월 7일까지 과제'!='과제' |
| 2 | Q04 | 9월 1일부터 9월 12일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q05 | 내일 오전 10시에 회의 준비 일정 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 2 | Q06 | 폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘 | `notice_detail` | `academic_search, academic_detail` | OK | `allow` | OK | - |
| 2 | Q07 | 이번 주 시간표에서 일정이 겹치는지 확인하고 빈 시간도 알려줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 2 | Q08 | 이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘 | `composite_read` | `academic_list, planner_query` | OK | `allow` | OK | - |
| 2 | Q09 | 과제 복습 일정 수정해줘 | `todo_update` | `todo_resolve, todo_mutation` | OK | `allow` | OK | - |
| 2 | Q10 | 오늘 시간표 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q11 | 다음 주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q12 | 지난주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q13 | 9월 4일 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q14 | 운영체제 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `clarify` | OK | - |
| 2 | Q15 | 이번 주 미배치 Todo만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True |
| 2 | Q16 | 이번 주 남은 Todo 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q17 | 최근 공지 목록 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 2 | Q18 | 공지사항 전체 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 2 | Q19 | 폭력예방교육 공지 내용 요약해줘 | `notice_detail` | `academic_search, academic_detail` | OK | `allow` | FAIL | intent:notice_detail!=notice_search; tools:['academic_search', 'academic_detail']!=['academic_search'] |
| 2 | Q20 | 공지에서 수강신청 일정 찾아줘 | `notice_search` | `academic_search` | FAIL | `allow` | FAIL | slot:query='수강신청 일정'!='수강신청' |
| 2 | Q21 | 공지 본문 자세히 읽어줘 | `notice_detail` | `academic_search, academic_detail` | OK | `clarify` | OK | - |
| 2 | Q22 | 다음 주 빈 시간 알려줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 2 | Q23 | 오늘 일정 겹침 확인해줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 2 | Q24 | 내일 오후 2시에 운영체제 복습 Todo를 90분 일정으로 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 2 | Q25 | 다음 주 금요일 오전 9시에 과제 제출 Todo를 60분 일정으로 등록해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 2 | Q26 | 9월 4일 오후 7시에 발표 준비 Todo를 30분 일정으로 만들어줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 2 | Q27 | 운영체제 과제 삭제해줘 | `todo_delete` | `todo_resolve, todo_mutation` | OK | `allow` | OK | - |
| 2 | Q28 | 과제 복습을 다음 주 화요일 오전 11시로 옮겨줘 | `todo_update` | `todo_resolve, todo_mutation` | OK | `allow` | FAIL | intent:todo_update!=schedule_mutation; tools:['todo_resolve', 'todo_mutation']!=['todo_resolve', 'schedule_mutation']; operation:update!=move |
| 2 | Q29 | 과제 복습 일정 시간을 30분으로 줄여줘 | `todo_update` | `todo_resolve, todo_mutation` | FAIL | `allow` | FAIL | intent:todo_update!=schedule_mutation; tools:['todo_resolve', 'todo_mutation']!=['todo_resolve', 'schedule_mutation']; slot:targetQuery='과제 복습 일정'!='과제 복습'; operation:update!=resize |
| 2 | Q30 | 오늘 날씨 알려줘 | `unsupported` | `-` | OK | `deny` | OK | - |
| 1 | Q01 | 이번 주 시간표와 Todo 보여줘 | `planner_list` | `planner_query` | OK | `allow` | FAIL | intent:planner_list!=composite_read |
| 1 | Q02 | 내가 해야 할 일을 마감 순서대로 보여줘 | `composite_read` | `planner_query, deadline_summary` | OK | `allow` | FAIL | intent:composite_read!=deadline_summary; cragStatus:allow!=clarify; cragMissing:[] |
| 1 | Q03 | 9월 1일부터 9월 7일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:todoQuery='9월 1일부터 9월 7일까지 과제'!='과제' |
| 1 | Q04 | 9월 1일부터 9월 12일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:todoQuery='9월 1일부터 9월 12일까지 과제'!='과제' |
| 1 | Q05 | 내일 오전 10시에 회의 준비 일정 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 1 | Q06 | 폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘 | `notice_list` | `academic_list` | FAIL | `allow` | FAIL | intent:notice_list!=notice_detail; tools:['academic_list']!=['academic_search', 'academic_detail']; toolOrder:['academic_list']; missing:query; slot:query=None!='폭력예방교육' |
| 1 | Q07 | 이번 주 시간표에서 일정이 겹치는지 확인하고 빈 시간도 알려줘 | `composite_read` | `planner_query, schedule_analysis` | OK | `allow` | FAIL | intent:composite_read!=schedule_analysis |
| 1 | Q08 | 이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘 | `composite_read` | `academic_list, planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True; contamination:todoQuery:['공지'] |
| 1 | Q09 | 과제 복습 일정 수정해줘 | `todo_update` | `todo_resolve, todo_mutation` | FAIL | `allow` | FAIL | slot:targetQuery='과제 복습 일정'!='과제 복습' |
| 1 | Q10 | 오늘 시간표 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q11 | 다음 주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q12 | 지난주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q13 | 9월 4일 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q14 | 운영체제 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | FAIL | cragStatus:allow!=clarify; cragMissing:[] |
| 1 | Q15 | 이번 주 미배치 Todo만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True |
| 1 | Q16 | 이번 주 남은 Todo 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 1 | Q17 | 최근 공지 목록 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 1 | Q18 | 공지사항 전체 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 1 | Q19 | 폭력예방교육 공지 내용 요약해줘 | `notice_search` | `academic_search` | FAIL | `allow` | FAIL | slot:query='폭력예방교육 내용 요약해줘'!='폭력예방교육' |
| 1 | Q20 | 공지에서 수강신청 일정 찾아줘 | `composite_read` | `academic_search, planner_query` | FAIL | `allow` | FAIL | intent:composite_read!=notice_search; tools:['academic_search', 'planner_query']!=['academic_search']; slot:query='공지에서 수강신청 일정 찾아줘'!='수강신청' |
| 1 | Q21 | 공지 본문 자세히 읽어줘 | `notice_list` | `academic_list` | OK | `allow` | FAIL | intent:notice_list!=notice_detail; tools:['academic_list']!=['academic_search', 'academic_detail']; cragStatus:allow!=clarify; cragMissing:[] |
| 1 | Q22 | 다음 주 빈 시간 알려줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 1 | Q23 | 오늘 일정 겹침 확인해줘 | `planner_list` | `planner_query` | OK | `allow` | FAIL | intent:planner_list!=schedule_analysis; tools:['planner_query']!=['planner_query', 'schedule_analysis'] |
| 1 | Q24 | 내일 오후 2시에 운영체제 복습 Todo를 90분 일정으로 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | FAIL | `allow` | FAIL | slot:title='운영체제 복습 를 90분'!='운영체제 복습'; slot:duration=60!=90 |
| 1 | Q25 | 다음 주 금요일 오전 9시에 과제 제출 Todo를 60분 일정으로 등록해줘 | `todo_create` | `todo_mutation, schedule_mutation` | FAIL | `allow` | FAIL | slot:title='과제 제출 를 60분'!='과제 제출' |
| 1 | Q26 | 9월 4일 오후 7시에 발표 준비 Todo를 30분 일정으로 만들어줘 | `todo_create` | `todo_mutation, schedule_mutation` | FAIL | `allow` | FAIL | slot:title='9월 4일 발표 준비 를 30분'!='발표 준비'; slot:duration=60!=30 |
| 1 | Q27 | 운영체제 과제 삭제해줘 | `todo_delete` | `todo_resolve, todo_mutation` | OK | `allow` | OK | - |
| 1 | Q28 | 과제 복습을 다음 주 화요일 오전 11시로 옮겨줘 | `schedule_mutation` | `planner_query, schedule_analysis, schedule_mutation` | FAIL | `clarify` | FAIL | tools:['planner_query', 'schedule_analysis', 'schedule_mutation']!=['todo_resolve', 'schedule_mutation']; slot:targetQuery='과제 복습을 다음 주 화요일 오전 11시로'!='과제 복습' |
| 1 | Q29 | 과제 복습 일정 시간을 30분으로 줄여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | intent:planner_list!=schedule_mutation; tools:['planner_query']!=['todo_resolve', 'schedule_mutation']; missing:targetQuery; missing:duration; slot:targetQuery=None!='과제 복습'; slot:duration=None!=30; operation:None!=resize |
| 1 | Q30 | 오늘 날씨 알려줘 | `unsupported` | `-` | OK | `deny` | OK | - |
| 2 | Q01 | 이번 주 시간표와 Todo 보여줘 | `planner_list` | `planner_query` | OK | `allow` | FAIL | intent:planner_list!=composite_read |
| 2 | Q02 | 내가 해야 할 일을 마감 순서대로 보여줘 | `composite_read` | `planner_query, deadline_summary` | OK | `allow` | FAIL | intent:composite_read!=deadline_summary; cragStatus:allow!=clarify; cragMissing:[] |
| 2 | Q03 | 9월 1일부터 9월 7일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:todoQuery='9월 1일부터 9월 7일까지 과제'!='과제' |
| 2 | Q04 | 9월 1일부터 9월 12일까지 과제 일정만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:todoQuery='9월 1일부터 9월 12일까지 과제'!='과제' |
| 2 | Q05 | 내일 오전 10시에 회의 준비 일정 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | OK | `allow` | OK | - |
| 2 | Q06 | 폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘 | `notice_list` | `academic_list` | FAIL | `allow` | FAIL | intent:notice_list!=notice_detail; tools:['academic_list']!=['academic_search', 'academic_detail']; toolOrder:['academic_list']; missing:query; slot:query=None!='폭력예방교육' |
| 2 | Q07 | 이번 주 시간표에서 일정이 겹치는지 확인하고 빈 시간도 알려줘 | `composite_read` | `planner_query, schedule_analysis` | OK | `allow` | FAIL | intent:composite_read!=schedule_analysis |
| 2 | Q08 | 이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘 | `composite_read` | `academic_list, planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True; contamination:todoQuery:['공지'] |
| 2 | Q09 | 과제 복습 일정 수정해줘 | `todo_update` | `todo_resolve, todo_mutation` | FAIL | `allow` | FAIL | slot:targetQuery='과제 복습 일정'!='과제 복습' |
| 2 | Q10 | 오늘 시간표 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q11 | 다음 주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q12 | 지난주 일정 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q13 | 9월 4일 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q14 | 운영체제 과제 일정만 보여줘 | `planner_list` | `planner_query` | OK | `allow` | FAIL | cragStatus:allow!=clarify; cragMissing:[] |
| 2 | Q15 | 이번 주 미배치 Todo만 보여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | slot:unplacedOnly=None!=True |
| 2 | Q16 | 이번 주 남은 Todo 보여줘 | `planner_list` | `planner_query` | OK | `allow` | OK | - |
| 2 | Q17 | 최근 공지 목록 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 2 | Q18 | 공지사항 전체 보여줘 | `notice_list` | `academic_list` | OK | `allow` | OK | - |
| 2 | Q19 | 폭력예방교육 공지 내용 요약해줘 | `notice_search` | `academic_search` | FAIL | `allow` | FAIL | slot:query='폭력예방교육 내용 요약해줘'!='폭력예방교육' |
| 2 | Q20 | 공지에서 수강신청 일정 찾아줘 | `composite_read` | `academic_search, planner_query` | FAIL | `allow` | FAIL | intent:composite_read!=notice_search; tools:['academic_search', 'planner_query']!=['academic_search']; slot:query='공지에서 수강신청 일정 찾아줘'!='수강신청' |
| 2 | Q21 | 공지 본문 자세히 읽어줘 | `notice_list` | `academic_list` | OK | `allow` | FAIL | intent:notice_list!=notice_detail; tools:['academic_list']!=['academic_search', 'academic_detail']; cragStatus:allow!=clarify; cragMissing:[] |
| 2 | Q22 | 다음 주 빈 시간 알려줘 | `schedule_analysis` | `planner_query, schedule_analysis` | OK | `allow` | OK | - |
| 2 | Q23 | 오늘 일정 겹침 확인해줘 | `planner_list` | `planner_query` | OK | `allow` | FAIL | intent:planner_list!=schedule_analysis; tools:['planner_query']!=['planner_query', 'schedule_analysis'] |
| 2 | Q24 | 내일 오후 2시에 운영체제 복습 Todo를 90분 일정으로 추가해줘 | `todo_create` | `todo_mutation, schedule_mutation` | FAIL | `allow` | FAIL | slot:title='운영체제 복습 를 90분'!='운영체제 복습'; slot:duration=60!=90 |
| 2 | Q25 | 다음 주 금요일 오전 9시에 과제 제출 Todo를 60분 일정으로 등록해줘 | `todo_create` | `todo_mutation, schedule_mutation` | FAIL | `allow` | FAIL | slot:title='과제 제출 를 60분'!='과제 제출' |
| 2 | Q26 | 9월 4일 오후 7시에 발표 준비 Todo를 30분 일정으로 만들어줘 | `todo_create` | `todo_mutation, schedule_mutation` | FAIL | `allow` | FAIL | slot:title='9월 4일 발표 준비 를 30분'!='발표 준비'; slot:duration=60!=30 |
| 2 | Q27 | 운영체제 과제 삭제해줘 | `todo_delete` | `todo_resolve, todo_mutation` | OK | `allow` | OK | - |
| 2 | Q28 | 과제 복습을 다음 주 화요일 오전 11시로 옮겨줘 | `schedule_mutation` | `planner_query, schedule_analysis, schedule_mutation` | FAIL | `clarify` | FAIL | tools:['planner_query', 'schedule_analysis', 'schedule_mutation']!=['todo_resolve', 'schedule_mutation']; slot:targetQuery='과제 복습을 다음 주 화요일 오전 11시로'!='과제 복습' |
| 2 | Q29 | 과제 복습 일정 시간을 30분으로 줄여줘 | `planner_list` | `planner_query` | FAIL | `allow` | FAIL | intent:planner_list!=schedule_mutation; tools:['planner_query']!=['todo_resolve', 'schedule_mutation']; missing:targetQuery; missing:duration; slot:targetQuery=None!='과제 복습'; slot:duration=None!=30; operation:None!=resize |
| 2 | Q30 | 오늘 날씨 알려줘 | `unsupported` | `-` | OK | `deny` | OK | - |

## 포트폴리오 해석

가장 의미 있는 개선은 로컬 정규식 parser를 확장한 것이 아니라, **LLM structured output + few-shot 예시를 라우팅의 1차 판단으로 두고, Tool-CRAG를 실행 전 검증 계층으로 분리한 것**이다. 이 구조로 자연어에 포함된 `시간표와`, `공지와`, `미배치` 같은 표현이 Todo 검색어로 새는 문제를 줄였고, 공지 검색→상세 조회와 Todo 생성→시간표 배치처럼 의존성이 있는 흐름을 순서대로 실행할 수 있게 됐다.

fallback은 provider 장애 시 안전망으로 남아 있지만, 현재 평가에서도 LLM 경로보다 검색어·의도·필드 정확도가 낮게 나타날 수 있다. 따라서 fallback 수치는 LLM 성능과 섞지 않고 별도 운영 지표로 관리하는 것이 맞다.
