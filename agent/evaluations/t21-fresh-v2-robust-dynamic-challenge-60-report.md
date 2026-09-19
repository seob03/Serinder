# LLM TaskPlan E2E 평가

- manifest: `evaluations/robust-dynamic-challenge-60-cases.json`
- 기준 시각: `2026-09-07T09:00:00+09:00`
- TaskPlan은 실제 LLM이 생성하고, replay는 동일한 계획을 fixture backend에 주입
- replay HITL은 케이스별 자연어 답변을 실제 Graph v2 재계획 경계에 전달
- Judge OFF는 Judge 검증만 생략하며, HITL 이후 TaskPlanner 재생성은 계속 수행
- API 키가 없으면 plannerMode=fallback으로 명시한 결정적 재계획을 사용하며 LLM 실행으로 집계하지 않음
- fixture backend만 사용하므로 Java DB/eCampus 인증·네트워크 성공률은 포함하지 않음

## 1. LLM 계획 생성

- 생성 성공: **0/60 (0.0%)**
- 필수 단계·binding까지 통과: **0/60 (0.0%)**
- 계약 Validator까지 통과: **0/60 (0.0%)**

| 케이스 | 생성 | 단계 통과 | 계약 | 누락 단계 | 누락 binding |
|---|---|---|---|---|---|
| DC01 | failed | False | False | - | 0 |
| DC02 | failed | False | False | - | 0 |
| DC03 | failed | False | False | - | 0 |
| DC04 | failed | False | False | - | 0 |
| DC05 | failed | False | False | - | 0 |
| DC06 | failed | False | False | - | 0 |
| DC07 | failed | False | False | - | 0 |
| DC08 | failed | False | False | - | 0 |
| DC09 | failed | False | False | - | 0 |
| DC10 | failed | False | False | - | 0 |
| DC11 | failed | False | False | - | 0 |
| DC12 | failed | False | False | - | 0 |
| DC13 | failed | False | False | - | 0 |
| DC14 | failed | False | False | - | 0 |
| DC15 | failed | False | False | - | 0 |
| DC16 | failed | False | False | - | 0 |
| DC17 | failed | False | False | - | 0 |
| DC18 | failed | False | False | - | 0 |
| DC19 | failed | False | False | - | 0 |
| DC20 | failed | False | False | - | 0 |
| DC21 | failed | False | False | - | 0 |
| DC22 | failed | False | False | - | 0 |
| DC23 | failed | False | False | - | 0 |
| DC24 | failed | False | False | - | 0 |
| DC25 | failed | False | False | - | 0 |
| DC26 | failed | False | False | - | 0 |
| DC27 | failed | False | False | - | 0 |
| DC28 | failed | False | False | - | 0 |
| DC29 | failed | False | False | - | 0 |
| DC30 | failed | False | False | - | 0 |
| DC31 | failed | False | False | - | 0 |
| DC32 | failed | False | False | - | 0 |
| DC33 | failed | False | False | - | 0 |
| DC34 | failed | False | False | - | 0 |
| DC35 | failed | False | False | - | 0 |
| DC36 | failed | False | False | - | 0 |
| DC37 | failed | False | False | - | 0 |
| DC38 | failed | False | False | - | 0 |
| DC39 | failed | False | False | - | 0 |
| DC40 | failed | False | False | - | 0 |
| DC41 | failed | False | False | - | 0 |
| DC42 | failed | False | False | - | 0 |
| DC43 | failed | False | False | - | 0 |
| DC44 | failed | False | False | - | 0 |
| DC45 | failed | False | False | - | 0 |
| DC46 | failed | False | False | - | 0 |
| DC47 | failed | False | False | - | 0 |
| DC48 | failed | False | False | - | 0 |
| DC49 | failed | False | False | - | 0 |
| DC50 | failed | False | False | - | 0 |
| DC51 | failed | False | False | - | 0 |
| DC52 | failed | False | False | - | 0 |
| DC53 | failed | False | False | - | 0 |
| DC54 | failed | False | False | - | 0 |
| DC55 | failed | False | False | - | 0 |
| DC56 | failed | False | False | - | 0 |
| DC57 | failed | False | False | - | 0 |
| DC58 | failed | False | False | - | 0 |
| DC59 | failed | False | False | - | 0 |
| DC60 | failed | False | False | - | 0 |

## 2. Graph replay 비교

| 그래프 | Judge | Planner | 통과 | 전체 | 성공률 | HITL 케이스 | Replan | Observer 호출 | Judge 호출 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| v2 | off | {'unknown': 60} | 0 | 60 | 0.0% | 0 | 0 | 0 | 0 |

### 범주별 결과

#### v2 (Judge off)

| 범주 | 통과 | 전체 |
|---|---:|---:|
| multi_write_or_recovery | 0 | 10 |
| notice_hitl_dependency | 0 | 10 |
| notice_planner_write | 0 | 10 |
| read_branch_join | 0 | 10 |
| resolver_mutation | 0 | 10 |
| resolver_schedule | 0 | 10 |

## 3. 실패 케이스

| 그래프 | Judge | 케이스 | 질문 | 원인 |
|---|---|---|---|---|
| v2 | off | DC01 | 폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘 | missing_generated_plan |
| v2 | off | DC02 | 운영체제 과제 공지 제출일을 읽고 마감 전 복습 Todo를 시간표에 배치해줘 | missing_generated_plan |
| v2 | off | DC03 | 장학금 공지와 내 일정 마감을 비교해서 신청 Todo를 만들어줘 | missing_generated_plan |
| v2 | off | DC04 | 캡스톤 공지 내용을 확인하고 발표 준비를 빈 시간에 넣어줘 | missing_generated_plan |
| v2 | off | DC05 | 수강신청 공지 기간과 이번 주 충돌을 확인한 뒤 확인 Todo를 추가해줘 | missing_generated_plan |
| v2 | off | DC06 | 보강 공지 시간을 확인하고 참석 Todo를 만들어 오후 일정으로 배치해줘 | missing_generated_plan |
| v2 | off | DC07 | 과제 제출 공지들을 확인해 가장 급한 과제를 Todo로 만들고 시간표에 넣어줘 | missing_generated_plan |
| v2 | off | DC08 | 온라인 강의 이수 공지와 내 마감 일정을 비교해 미수강 Todo를 등록해줘 | missing_generated_plan |
| v2 | off | DC09 | 중간고사 공지 본문을 확인하고 전날 복습 Todo를 추가해줘 | missing_generated_plan |
| v2 | off | DC10 | 다음 주 공지와 시간표를 함께 보고 필요한 준비 Todo를 만들어줘 | missing_generated_plan |
| v2 | off | DC11 | 오늘 공지 목록과 오늘 시간표를 함께 대조해줘 | missing_generated_plan |
| v2 | off | DC12 | 이번 주 공지와 마감 Todo를 비교해서 빠진 일을 찾아줘 | missing_generated_plan |
| v2 | off | DC13 | 운영체제 공지와 이번 주 충돌 일정을 한 번에 분석해줘 | missing_generated_plan |
| v2 | off | DC14 | 수강신청 공지 본문과 다음 주 일정의 빈 시간을 같이 보여줘 | missing_generated_plan |
| v2 | off | DC15 | 이번 달 공지와 과제 마감을 함께 읽고 우선순위를 정리해줘 | missing_generated_plan |
| v2 | off | DC16 | 공지 검색 결과와 내 일정 충돌을 같이 확인해줘 | missing_generated_plan |
| v2 | off | DC17 | 폭력예방교육 공지 상세와 미배치 Todo 마감을 비교해줘 | missing_generated_plan |
| v2 | off | DC18 | 이번 주 공지·마감·충돌을 한 번에 요약해줘 | missing_generated_plan |
| v2 | off | DC19 | 운영체제 공지를 찾고 시간표와 마감 순서를 함께 정리해줘 | missing_generated_plan |
| v2 | off | DC20 | 공지에서 제출일을 찾고 이번 주 일정과 비교해줘 | missing_generated_plan |
| v2 | off | DC21 | 미배치 과제 Todo를 찾아 수요일 빈 시간에 한 시간 넣어줘 | missing_generated_plan |
| v2 | off | DC22 | 마감 임박 Todo를 찾아 충돌 없는 오후 시간으로 옮겨줘 | missing_generated_plan |
| v2 | off | DC23 | 운영체제 Todo를 찾아 다음 주 첫 빈 시간에 배치해줘 | missing_generated_plan |
| v2 | off | DC24 | 운영체제 공지와 일정까지 확인하고 해당 Todo를 빈 시간에 배치해줘 | missing_generated_plan |
| v2 | off | DC25 | 회의 준비 Todo를 찾아 기존 일정 뒤로 이동해줘 | missing_generated_plan |
| v2 | off | DC26 | 과제 복습 Todo의 시간을 30분으로 줄이고 충돌도 확인해줘 | missing_generated_plan |
| v2 | off | DC27 | 다음 주 마감순으로 보고 가장 급한 Todo를 금요일로 옮겨줘 | missing_generated_plan |
| v2 | off | DC28 | 이번 주 공지와 시간표를 확인한 뒤 미배치 Todo를 목요일에 넣어줘 | missing_generated_plan |
| v2 | off | DC29 | 공지 마감과 빈 시간을 비교하고 과제 Todo를 가장 늦은 빈 칸으로 옮겨줘 | missing_generated_plan |
| v2 | off | DC30 | 일정 충돌을 확인하면서 운영체제 Todo 시간을 30분으로 조정해줘 | missing_generated_plan |
| v2 | off | DC31 | 과제 복습 Todo를 찾아 삭제해줘 | missing_generated_plan |
| v2 | off | DC32 | 운영체제 Todo를 찾아 제목을 운체 제출 준비로 바꿔줘 | missing_generated_plan |
| v2 | off | DC33 | 이번 주 일정에서 회의 준비 Todo를 찾아 설명을 수정해줘 | missing_generated_plan |
| v2 | off | DC34 | 공지와 관련된 Todo를 찾아 더 이상 필요 없으면 삭제해줘 | missing_generated_plan |
| v2 | off | DC35 | 운영체제 과제 Todo를 삭제하고 이번 주 시간표를 다시 확인해줘 | missing_generated_plan |
| v2 | off | DC36 | 이번 주 마감 Todo를 확인하고 선택한 과제를 삭제한 뒤 공지 목록도 보여줘 | missing_generated_plan |
| v2 | off | DC37 | 과제 복습 Todo 제목을 바꾸고 금요일 오후로 이동해줘 | missing_generated_plan |
| v2 | off | DC38 | 충돌하는 일정 중 운영체제 Todo 정보를 수정해줘 | missing_generated_plan |
| v2 | off | DC39 | 공지 본문을 확인하고 관련 Todo 제목을 수정해줘 | missing_generated_plan |
| v2 | off | DC40 | 회의 Todo를 삭제하고 이번 주 일정도 함께 확인해줘 | missing_generated_plan |
| v2 | off | DC41 | 여러 공지 중 과제 공지를 골라 상세를 읽고 Todo로 만들어줘 | missing_generated_plan |
| v2 | off | DC42 | 공지 후보를 선택한 뒤 내 시간표와 비교해서 해당 Todo를 이동해줘 | missing_generated_plan |
| v2 | off | DC43 | 폭력예방교육 공지에서 기한을 읽고 기존 Todo가 있으면 수정해줘 | missing_generated_plan |
| v2 | off | DC44 | 공지 후보를 골라 마감일과 빈 시간을 확인하고 Todo를 배치해줘 | missing_generated_plan |
| v2 | off | DC45 | 수강신청 공지를 상세히 확인한 뒤 관련 Todo를 삭제해줘 | missing_generated_plan |
| v2 | off | DC46 | 공지와 일정에서 같은 과목 Todo를 찾아 시간을 줄여줘 | missing_generated_plan |
| v2 | off | DC47 | 공지 검색 결과와 내 Todo 후보를 확인해 선택한 Todo를 다음 주로 옮겨줘 | missing_generated_plan |
| v2 | off | DC48 | 공지 본문과 마감 요약을 읽고 운영체제 Todo 제목을 수정해줘 | missing_generated_plan |
| v2 | off | DC49 | 공지 후보와 시간표 충돌을 확인한 후 미배치 Todo를 오후에 넣어줘 | missing_generated_plan |
| v2 | off | DC50 | 공지의 제출일과 기존 Todo를 비교하고 필요하면 Todo를 삭제해줘 | missing_generated_plan |
| v2 | off | DC51 | 회의 준비 Todo를 만든 다음 오전 10시에 시간표에 넣어줘 | missing_generated_plan |
| v2 | off | DC52 | 이번 주 시간표를 확인하고 새 복습 Todo를 빈 시간에 추가해줘 | missing_generated_plan |
| v2 | off | DC53 | 운영체제 공지를 읽고 복습 Todo를 만들어 바로 배치해줘 | missing_generated_plan |
| v2 | off | DC54 | 공지와 일정 마감을 비교한 뒤 준비 Todo를 만들고 배치해줘 | missing_generated_plan |
| v2 | off | DC55 | 현재 빈 시간과 충돌을 계산하고 팀플 Todo를 90분 배치해줘 | missing_generated_plan |
| v2 | off | DC56 | 삭제할 Todo를 골라 제거하고 공지와 마감도 함께 확인해줘 | missing_generated_plan |
| v2 | off | DC57 | 운영체제 Todo를 제목 수정과 시간 이동까지 한 번에 처리해줘 | missing_generated_plan |
| v2 | off | DC58 | 공지 상세와 이번 주 빈 시간을 읽고 Todo를 만들어 시간표에 넣어줘 | missing_generated_plan |
| v2 | off | DC59 | 마감순·충돌 분석을 끝낸 뒤 가장 급한 Todo를 생성하고 배치해줘 | missing_generated_plan |
| v2 | off | DC60 | 공지 본문·마감·충돌을 모두 확인해 준비 Todo를 만들고 시간표에 배치해줘 | missing_generated_plan |

## 해석

생성 단계 통과율은 LLM이 기대 도구·operation·binding을 직접 구성했는지 측정한다.
replay 통과율은 같은 생성 결과를 Graph v1의 고정 Tool-CRAG와 Graph v2의 동적 DAG 실행기에 각각 넣었을 때의 실제 fixture 실행 결과다.
Graph v2 Observer 호출 수는 실제 조회 결과 또는 선택/HITL 답변을 읽고 pending 계획을 patch한 횟수다.
HITL 답변은 dynamic-challenge-60-hitl-replies.json에 케이스별로 정의한 자연어 Fixture를 사용하고, 답변 뒤에는 초기 저장 계획을 그대로 재사용하지 않는다. configured TaskPlanner가 있으면 실제 재계획을 호출하고, API 키가 없으면 plannerMode=fallback으로 별도 집계한다. 답변이 소진되면 임의의 기간으로 대체하지 않고 해당 케이스를 실패시킨다.
계획을 생성하지 못한 케이스는 replay에서 자동으로 성공 처리하지 않고 실패로 남긴다.
