# Serinder Agent 실험 누적 기록

> 이 문서는 Agent 라우터·Graph v1/v2·도구 실행 경계를 개선하면서 수행한 실험을 한 곳에 누적한 기록이다. 이후 실험은 같은 형식으로 아래에 추가한다.

- 문서 갱신일: 2026-09-10 (Asia/Seoul)
- 사실 기준: `agent/evaluations/`에 저장된 결과 보고서·결과 JSON
- 실험 시점: 보고서에 `generatedAt` 또는 `runDate`가 있는 경우 그대로 기록한다. 그 외에는 보고서의 `referenceNow`(평가 기준 시각)만 기록하고 실제 실행 시각은 미기재로 둔다.
- 범위: LLM 계획 생성, 의도·필드 추출, Tool-CRAG, TaskPlan/Observer, fixture replay, 실제 Java/PostgreSQL 저장 검증

## 0. 이 문서를 읽는 방법

### 평가 레이어가 서로 다르다

| 레이어 | 무엇을 검증하는가 | 포함하지 않는 것 |
|---|---|---|
| 라우터 계약 | 의도·필드·operation·필요 도구·CRAG 선택 | Java 저장, 실제 최종 답변, eCampus 네트워크 |
| 계획 계약 | TaskPlan의 필수 단계와 `binding` 존재 여부, Validator 통과 | 도구가 실제로 올바른 데이터를 반환했는지 |
| fixture E2E | 결정적 in-memory 도구를 실행하고 fixture 사실·ID·post-write 상태 비교 | Java DB·인증·네트워크 |
| 실제 backend E2E | Python Agent → Java Spring → PostgreSQL 호출, 저장 후 API 재조회 | 실제 eCampus 공지 원문(목업 공지 사용 시) |
| outcome-first E2E | 최종 결과 정확성·안정성을 주 지표로 판정하고 도구 경로는 보조 지표로 사용 | “정해 둔 단일 경로”만을 성공 조건으로 삼는 엄격한 판정 |

### 수치 해석 규칙

1. `생성 60/60`은 LLM이 JSON/스키마를 반환했다는 뜻이지, 최종 업무가 성공했다는 뜻이 아니다.
2. `단계·binding 통과`와 `계약 Validator 통과`는 계획 품질 지표다. 실제 목록·본문·저장 상태가 맞는지는 별도 E2E 지표로 본다.
3. outcome-first에서는 최종 결과와 안정성이 성공 여부를 결정하고, 허용 경로와 다른 도구를 썼지만 결과가 맞은 경우 전체 실패로 세지 않는다.
4. 따라서 서로 다른 fixture, manifest, 평가 기준의 수치를 직접 이어 붙여 “성능이 몇 건 상승했다”고 쓰지 않는다. 같은 조건의 전후만 개선 효과로 해석한다.
5. `4→17`은 같은 dynamic challenge 조건에서 Observer/Replan을 추가한 중간 비교다. 최신 `15/60`은 더 어려운 robust fixture와 outcome-first 기준의 별도 실험이므로 `4→15`로 단순 비교하지 않는다.

## 1. 한눈에 보는 실험 타임라인

아래 순서는 저장된 보고서와 당시 대화 흐름을 기준으로 정리했다. 시각이 없는 행은 결과 보고서에 실행 시각이 남아 있지 않음을 뜻한다.

| ID | 실험 시점·보고서 | 조건·목적 | 직전 한계 | 적용한 변화 | 결과 | 남은 한계·해석 |
|---|---|---|---|---|---|---|
| T00 | 초기 사용자 회귀 기록<br>실행일 미기재 | 대표 자연어 9개를 당시 수동 기록으로 확인 | 같은 harness·정답 기준이 없고 fallback/수동 파서 영향이 섞임 | 이후 LLM 구조화 출력·few-shot·Tool-CRAG를 도입하는 기준선으로 보존 | 1/9 (11.1%) | 현재 60-case와 동일 실험이 아니므로 절대적인 전후 수치가 아닌 역사적 참고선 |
| T01 | 2026-09-07 18:19:35+09<br>`router-quality-report.md` | 30개 대표 쿼리를 2회 실행(총 60); 라우터 계획·날짜 정규화·CRAG만 평가 | fallback이 `시간표와`·`공지와` 같은 문맥을 검색어에 포함하고 operation/필드가 흔들림 | LLM 구조화 IntentPlan + few-shot을 주 경로로 두고 Tool-CRAG로 후보·필드 검증 | LLM 경로 60/60 (100%); fallback 22/60 (36.7%). LLM 라우팅·필드·CRAG 100%, mutation operation 16/16, read schema 88.3%, 안정성 28/30 (93.3%) | 실제 도구·Java 저장은 보지 않은 계약 평가. fallback은 별도 호환 경로로 여전히 취약 |
| T02 | 기준 시각 2026-09-07 09:00<br>`fixture-e2e-report.md` | 30개 × 2회, in-memory fixture 도구를 Graph에 연결; 읽기 fact와 쓰기 post-state 비교 | 라우터 계약만 통과해도 최종 목록·날짜·시간·mutation이 맞는지 알 수 없음 | fixture 기반 첫 E2E 도입 | 10/60 (16.7%); mutation 후조건 6/28 (21.4%) | notice detail, Todo 필터, 상대 날짜·시간·duration, 30분 resize, archive 차단 실패가 드러남. Java 저장은 미검증 |
| T03 | 2026-09-07<br>`live-backend-e2e-report.md` | 격리 계정으로 Agent 8200 → Java 8081 → PostgreSQL; 저장 후 Java API 재조회 | fixture는 payload·post-state만 보므로 실제 HTTP/DB 오류를 잡지 못함 | 실제 backend 단일 smoke와 DB read-back 검증 도입 | 기본 조회·생성 2/2, Todo 생성·수정·삭제·이동 4/4, mutation 저장 후조건 4/5 (80.0%); resize 0/1, `unplacedOnly` 0/1, 날짜만 이동 0/1 | Agent가 성공을 말해도 resize가 실제로는 배치를 해제할 수 있음. 조회 필터와 날짜-only 분류도 미완 |
| T04 | 기준 시각 2026-09-07 (실행일 미기재)<br>`live-backend-60-report.md` | 실제 Java/PostgreSQL 60-case; 격리 계정에 5개 Todo 재시드 | 공지 원문 데이터가 없어 공지 검색·상세 케이스가 왜곡됨 | 실제 backend 60-case 및 mock 데이터 경계 확인 | 47/60 (78.3%); mutation 후조건 24/28 (85.7%) | 공지 ID 부재, notice search/detail, archive 미차단, 복합 create/schedule 라우팅 실패 |
| T05 | 기준 시각 2026-09-07 (실행일 미기재)<br>`live-backend-60-with-notices-report.md` | T04와 같은 실제 backend 조건에 목업 공지 3건 추가 | T04는 공지 fixture 부재로 공지 케이스가 실패 | 테스트 계정에 mock notice를 주입해 데이터 왜곡을 분리 | 54/60 (90.0%); mutation 후조건 24/28 (85.7%) | 공지 fixture만 보강해 47→54가 됐지만 E17 색상 수정, E29 archive, E30 복합 create/schedule은 남음 |
| T06 | 기준 시각 2026-09-07 09:00<br>`dynamic-plan-e2e-report.md` | `dynamic-plan-60`에 준비한 정답 scenario plan을 주입; v1/v2 실행 능력 비교 | v1 고정 흐름이 여러 의존 단계에서 실패할 수 있다는 가설을 검증하기 어려움 | v2 TaskPlan 실행 경로를 만들고 동일 plan을 양쪽에 주입 | v1 57/60 (95.0%), v2 60/60 (100.0%) | LLM이 계획을 생성한 실험이 아니다. 정답 계획을 주입했으므로 그래프 실행·의존성 수용성만 측정 |
| T07 | 기준 시각 2026-09-07 09:00<br>`dynamic-plan-fallback-e2e-report.md` | 같은 manifest를 local fallback router로 실행 | LLM 계획과 fallback의 차이를 분리하지 않으면 원인 파악이 어려움 | fallback만 별도 기준선으로 재생 | v1 26/60 (43.3%), v2 23/60 (38.3%) | fallback은 복합 도구·operation·의존성을 충분히 만들지 못함. v2가 자동으로 해결된다는 근거가 아님 |
| T08 | 기준 시각 2026-09-07 09:00<br>`dynamic-challenge-e2e-report.md` | 2~7단계 의존성이 있는 60개 challenge에 정답 scenario plan 주입 | v1 고정 flow가 branch join·notice 의존성·placement에서 막힐 가능성 | v2 동적 TaskPlan executor와 v1 고정 그래프 비교 | v1 53/60 (88.3%), v2 60/60 (100.0%) | 이것도 LLM 생성 품질이 아니라 “준비된 plan을 실행할 수 있는가”를 본 실험 |
| T09 | 기준 시각 2026-09-07 09:00<br>`llm-task-plan-e2e-report.md` | 실제 LLM이 `dynamic-challenge-60` TaskPlan 생성; fixture replay, Judge off | T06/T08의 정답 scenario 주입은 자연어→계획 품질을 측정하지 못함 | 실제 LLM TaskPlan 생성 결과를 v1/v2에 재생 | 생성 60/60; 단계·binding 38/60; v1 16/60 (26.7%), v2 17/60 (28.3%) | 누락 단계·approval boundary·mutation 단계 누락이 핵심. Java/eCampus는 미포함 |
| T10 | 기준 시각 2026-09-07 09:00<br>`old-plans-current-validator.md` | 과거에 생성한 LLM plan을 현재 Validator로 재검사 | Validator 버전이 바뀌면 같은 plan의 판정이 달라지는지 알기 어려움 | 현재 계약 Validator로 plan drift를 분리 측정 | 생성 60/60; 단계·binding 38/60; 현재 Validator 0/60; v2 replay 17/60 (28.3%) | “계약 Validator 0”은 모든 실행 결과가 0이라는 뜻이 아니라 당시 Validator 계약과 과거 plan의 불일치 진단 |
| T11 | 기준 시각 2026-09-07 09:00<br>`fixture-contract-judge-report.md` | 실제 LLM TaskPlan + fixture; Validator와 Judge on/off 비교 | TaskPlan 오류를 어디서 막을지, Judge가 도움인지 방해인지 불명확 | Validator 계약과 LLM Judge를 함께 측정 | 생성 60/60; 단계 32/60; Validator 27/60; v2 Judge off 15/60, Judge on 12/60; Judge 76회 | 당시 Judge가 정상 mutation에도 revise를 내는 false revise가 있어 on이 오히려 하락 |
| T12 | 기준 시각 2026-09-07 09:00<br>`realistic-hitl-60-report.md` | 자연어 HITL 답변을 포함한 실제 LLM TaskPlan replay; Judge on/off | 누락 필드를 기계적으로 이번 주로 채우거나 HITL 답변을 재해석하지 않으면 반복됨 | 케이스별 자연어 HITL replay와 Judge 비교 | 생성 60/60; 단계 35/60; Validator 25/60; v1 off 18/60, v2 off 16/60; v1 on 18/60, v2 on 19/60; Judge 93회 | HITL 재해석·계획 재생성 중 기존 query/changes가 사라지는 사례가 확인됨 |
| T13 | 기준 시각 2026-09-07 09:00<br>`realistic-hitl-60-llm-hitl-report.md` | HITL 답변을 실제 LLM 재해석기에 전달하는 변형 | HITL 자연어를 로컬 parser만 읽으면 “이번 주”·날짜·시간 표현이 흔들림 | HITL도 LLM 구조화 해석 단계로 통합 | 생성 60/60; 단계 35/60; Validator 25/60; v1 off 20/60, v2 off 16/60 | 재해석 자체는 plan 생성 성공률을 유지했지만 최종 fixture 실행 성공을 보장하지 않음 |
| T14 | 기준 시각 2026-09-07 09:00<br>`v2-control-none-60-report.md` | 실제 TaskPlan + realistic HITL + Judge ON; `gpt-5.6-luna`, reasoning none | Judge·HITL·v2가 모두 켜진 상태의 현재 baseline 필요 | v2 control 조건 고정 | 생성 60/60; 단계 36/60; Validator 25/60; v1 17/60 (28.3%), v2 4/60 (6.7%); HITL 41, Judge 91회 | Judge의 과도한 revise와 approval boundary가 성능을 크게 떨어뜨린 중간 결과 |
| T15 | 기준 시각 2026-09-07 09:00<br>`v2-control-medium-60-rerun-report.md` | T14와 같은 fixture/HITL/Judge, TaskPlanner reasoning만 medium | 모델 reasoning을 올리면 v2가 개선되는지 확인 | `none`→`medium` 비교 | 생성 60/60; 단계 39/60; Validator 19/60; v1 17/60, v2 9/60 (15.0%); v2 +5건/+8.3%p | plan 단계는 +3건 늘었지만 Validator는 -6건. 모델/추론 변경과 Judge·HITL noise가 같이 있어 순수한 모델 효과로 해석하지 않음 |
| T16 | 기준 시각 2026-09-07 09:00<br>`v2-observe-none-60-comparison.md` | T14와 같은 dynamic challenge에서 Observer/Replan 추가; `gpt-5.6-luna`, none, Judge ON | T14의 4/60에서 실패 단계 후 다음 행동을 재계획하지 못함 | read-only wave·Judge revise 뒤 Observer가 결과를 보고 continue/clarify/replan/blocked 결정 | v1 18/60 (30.0%), v2 17/60 (28.3%); 이전 v2 control 4/60 대비 +13건/+21.6%p. Observer 191회(49케이스), continue 98·clarify 73·blocked 10·complete 10; Judge 25회(approve 14/revise 11) | 반복 HITL, fixture에 없는 공지, ambiguous Todo 후보, replan에서 query/changes 유실, 실패 의존성 재연결, Judge false revise가 남음 |
| T17 | 기준 시각 2026-09-07 09:00<br>`outcome-e2e-60-report.md` | 확장 fixture(공지 9개 + Todo snapshot), Judge off; 최종 결과·안정성 주 지표, 경로 보조 | 기존 경로 계약은 결과가 맞아도 다른 경로를 실패로 판정하는 문제가 있음 | outcome-first 정답 기준과 expanded fixture 적용 | v1 결과 57/60 (95.0%), 안정성 59/60 (98.3%), 경로 54/60 (90.0%); v2 결과 59/60 (98.3%), 안정성 59/60, 경로 58/60 (96.7%) | v1 X02 planner ID, X07 `deadlines` 텍스트, X14 resize/resolve; v2 N12 존재하지 않는 공지의 status mismatch. 쉬운 core fixture라 robust와 직접 비교 금지 |
| T18 | 2026-09-07 19:52:04+09<br>`core-robust-ab-report.md` | CORE-60·ROBUST-60 각각 30개 × 2회; 라우터 A/B(repair off/on), 실제 Java·mutation 없음 | repair가 구조화 plan 품질을 실제로 올리는지 분리 근거 부족 | 한 번의 조건부 route repair를 A/B로 비교; fallback은 참고선 | CORE A 59/60, B 59/60; ROBUST A 58/60, B 58/60; fallback CORE 22/60 (36.7%), ROBUST 6/60 (10.0%) | repair 효과 +0. 핵심 잔여는 unsupported operation·날짜 범위 등이며 E2E 저장 검증은 아님 |
| T19 | 2026-09-07 20:14:28+09<br>`hard-robust-ab-report.md` | 부정·한정·상대 날짜·복합 mutation 경계를 강화한 HARD-ROBUST; A/B route repair | CORE/ROBUST가 너무 쉬워 repair 차이를 보기 어려움 | 더 어려운 30개 × 2회와 동일 A/B | A 57/60 (95.0%), B 57/60; fallback 0/60 | H06 날짜 범위 from/to, H29 unsupported archive가 남음. 역시 Java/DB 없는 라우터 평가 |
| T20 | 기준 시각 2026-09-07 09:00<br>`robust-dynamic-challenge-60-report.md` | robust fixture: 공지 9개·Todo 9개, 중복 제목·배치/미배치·다음 주·공지 연계; 실제 LLM plan replay, Judge off | T17 core 결과가 높아 복합 의존성·후보 선택·HITL 한계를 가리지 못함 | 사전 검증된 expectedOutcome·mutation ID와 outcome-first 기준으로 난도 상승 | 생성 60/60; 단계·binding 39/60; Validator 39/60. v1 결과 11/60 (18.3%), 안정성 27/60 (45.0%), 경로 16/60 (26.7%); v2 결과 15/60 (25.0%), 안정성 28/60 (46.7%), 경로 25/60 (41.7%) | v2가 v1보다 +4건이지만 절대 성공률은 낮음. notice HITL, multi-write/recovery, resolver·schedule mutation, 승인 경계가 핵심 병목 |
| T21 | 기준 시각 2026-09-07 09:00<br>`t21-fresh-v2-robust-dynamic-challenge-60-report.md` | T20과 동일한 robust fixture·HITL·모델·Judge off 조건에서 새 LLM 계획을 생성하고 v2만 재생 | T20 이후 strict discriminated TaskPlan 계약을 적용했으므로 실제 LLM 출력이 새 입력 schema와 맞는지 확인 필요 | `gpt-5.6-luna`, reasoning none, 60건 fresh generation, Graph v2-only replay | 생성 0/60; contract 0/60; v2 replay 0/60. 전체 60건이 fixture 실행 전에 `ValidationError`로 종료되어 outcome/stability 비교 불가 | LLM이 legacy `outputKeys`·`operation`을 계속 반환하지만 strict typed step이 extra field로 거부. `outputKeys` extra 285건, required arg 누락 14건. TaskPlanner prompt/schema 정합성 수정 후 재실험 필요 |

## 2. 단계별 상세 기록

### 2.1 수동 기준선 → LLM 구조화 라우터

#### T00: 초기 9개 사용자 회귀 기록

- 당시 기록된 대표 9개 질문 중 1개만 통과했다(11.1%).
- 이 기록은 동일한 manifest·fixture·평가 스크립트로 반복한 결과가 아니므로 현재 수치와 직접적인 회귀율 비교에는 사용하지 않는다.
- 이때 확인된 문제는 공지 list/detail 경계, planner 범위·정렬, Todo mutation 필드, 상대 날짜·시간, 복합 질문을 한 번에 분리하지 못하는 것이었다.

#### T01: Router quality 30×2

- LLM 주 경로는 `intent`, `toolCandidates`, `operation`, `slots`를 구조화해 반환하고, Tool-CRAG가 불필요한 도구·누락 필드·금지 조합을 걸러낸다.
- LLM 결과는 60/60에 대해 계획 스키마를 만들었다. fallback은 같은 60회에서 22/60만 통과했다.
- LLM 경로에서도 read operation schema가 88.3%, semantic stability가 28/30이므로 “LLM을 쓰면 모든 최종 동작이 맞는다”는 의미는 아니다.
- 이 결과는 실제 목록·본문·DB 저장을 보지 않은 라우터 품질 지표다.

### 2.2 Fixture E2E → 실제 Java E2E

#### T02: 첫 fixture E2E

첫 E2E에서 드러난 대표 실패는 다음과 같다.

| 사례 | 관찰된 문제 |
|---|---|
| 공지 상세 | `notice_detail` 대신 `notice_list`로 분류하거나 `academic_search → academic_detail` 연결이 빠짐 |
| 일정 조회 | `planner_query` 범위·완료/미배치 필터가 기대 결과와 다름 |
| Todo 수정 | 색상·날짜·시간·duration payload가 실제 fixture 상태에 반영되지 않음 |
| 시간표 | 30분 resize, 날짜 이동, 배치/미배치 경계가 분리되지 않음 |
| 지원하지 않는 작업 | archive 같은 요청을 명확히 차단하지 않음 |

#### T03: 실제 backend smoke

fixture가 놓치는 저장 경계를 확인하기 위해 Java API와 PostgreSQL read-back을 붙였다.

- resize는 Agent 내부 verification이 성공이어도 DB의 `scheduledDate`, `plannedStartAt`, `plannedEndAt`가 null이 될 수 있었다.
- `unplacedOnly=true`가 LLM plan에 있어도 `planner_query`가 실제 필터에 적용하지 않았다.
- 날짜만 바꾸는 요청이 `schedule_mutation`으로 잘못 분류되어 시작 시각·duration을 다시 요구했다.
- 따라서 “응답에 성공이라고 표시됨”과 “DB 상태가 요청과 일치함”을 별도 지표로 둬야 했다.

#### T04 → T05: 목업 공지 추가 효과

- T04의 47/60은 실제 backend 경계를 통과했지만 공지 데이터가 없는 계정에서 공지 케이스를 실행한 결과였다.
- 목업 공지 3건을 주입한 T05에서는 54/60으로 올라갔다.
- 이 +7건은 Agent 알고리즘 개선이 아니라 평가 데이터가 질문의 기대 대상을 포함하도록 바뀐 효과다. 이 차이를 코드 성능 개선으로 쓰면 안 된다.

### 2.3 Graph v1/v2와 동적 계획 검증

#### 정답 scenario plan 주입 실험(T06, T08)

- T06/T08은 LLM에게 자연어를 다시 해석시키지 않고, 케이스에 맞는 정답 계획을 scenario router가 주입했다.
- v1 53~57/60, v2 60/60이라는 결과는 v2의 executor가 여러 단계·binding·branch join을 수용할 수 있음을 보여준다.
- 그러나 이것은 TaskPlan 생성 능력이나 LLM의 의존성 판단 정확도를 검증한 수치가 아니다.

#### 실제 LLM TaskPlan 실험(T09~T16)

- 실제 LLM은 60개 모두 schema를 반환했지만 필수 단계·binding 통과는 32~39/60 범위였다.
- 복합 질문에서 흔한 실패는 `academic_search → academic_detail`, `planner_query → deadline_summary`, `todo_resolve → schedule_mutation`, `todo_mutation.create → schedule_mutation.place` 중 일부 단계가 빠지는 것이었다.
- HITL 입력 후 TaskPlan을 통째로 재생성할 때 기존 query/changes가 사라지거나, 같은 누락 필드를 다시 묻는 반복이 있었다.
- Judge ON은 일부 계획 오류를 잡았지만 정상 mutation까지 revise하는 false positive가 있었고, T14에서 v2 4/60까지 하락했다.
- T15의 reasoning medium은 v2를 4→9로 올렸지만 계약 통과는 25→19로 감소했다. 모델 reasoning 변경만으로 구조적 필드·승인 경계 문제가 해결되지 않음을 보여준다.
- T16 Observer/Replan은 같은 challenge 조건에서 v2를 4→17로 회복했다. Observer가 도구 결과를 본 후 다음 단계를 재계획한 효과를 확인할 수 있지만, 17/60도 최종 품질이 충분하다는 뜻은 아니다.

### 2.4 평가 기준을 outcome-first로 변경

기존에는 “허용된 정확한 도구 경로”를 정답으로 고정해, 결과가 맞아도 다른 합법 경로를 쓰면 실패로 보일 수 있었다. T17부터 다음처럼 분리했다.

1. **결과 정확성**: fixture의 실제 공지·Todo ID, 본문 사실, 저장 후 상태가 맞는가.
2. **안정성**: 정상 종료, HITL 반복 제한, 승인 전 mutation 차단을 지켰는가.
3. **도구 경로**: 허용 가능한 경로를 택했는가. 결과·안정성의 보조 지표다.

이 기준으로 core fixture에서는 v2 59/60이었지만, 난도를 올린 robust fixture에서는 v2 15/60이었다. 두 숫자의 차이는 단순한 코드 regression이라기보다 fixture·질문 난도·정답 기준이 달라진 결과다.

### 2.5 Robust Dynamic Challenge 최신 결과(T20)

T20은 현재까지 가장 어려운 fixture outcome-first 실험이다.

| 범주 | v1 결과 | v2 결과 | 해석 |
|---|---:|---:|---|
| multi_write_or_recovery | 0/10 | 1/10 | 생성·배치·복구처럼 쓰기 단계가 여러 개인 요청에 취약 |
| notice_hitl_dependency | 0/10 | 0/10 | 공지 후보·상세·HITL 의존성이 가장 큰 병목 |
| notice_planner_write | 0/10 | 2/10 | 공지 결과를 Todo/시간표 mutation으로 연결하는 단계 부족 |
| read_branch_join | 8/10 | 7/10 | 읽기만 하는 분기는 상대적으로 강함 |
| resolver_mutation | 3/10 | 4/10 | 중복 Todo 후보 선택 후 수정/삭제가 일부 개선 |
| resolver_schedule | 0/10 | 1/10 | 후보 해석 후 배치·이동·resize가 가장 약함 |

주요 실패 원인은 다음과 같다.

- v1: `mutation_call_missing` 43건, `planner_ids_missing` 22건, `status_mismatch` 18건, approval boundary 25건.
- v2: `mutation_call_missing` 37건, `status_mismatch` 32건, `hitl_turn_limit_exceeded` 19건, `repeated_hitl_prompt` 19건, approval boundary 28건.
- v2는 경로 보조지표가 16→25로 좋아졌지만, 최종 결과는 11→15에 그쳤다. 즉 계획을 더 유연하게 만들었어도 후보 식별·HITL·실제 mutation payload가 여전히 병목이다.

### 2.6 T21 Fresh Graph v2-only 결과

T21은 T20과 동일한 robust fixture와 Judge OFF 조건에서 새 LLM 계획을 생성하고 Graph v2만 재생한 실험이다. v1은 재실행하지 않았다.

- 실제 OpenAI 응답은 60건 모두 도착했지만, `LLMTaskPlanDecision` strict discriminated union 검증에서 60/60이 거부됐다.
- 공통 오류는 typed step 계약에 없는 legacy `outputKeys`와 `operation` 필드였다. `outputKeys` extra-forbidden이 285건, required argument 누락이 14건 관찰됐다.
- 생성 성공 0/60, contract 통과 0/60, 단계·binding 통과 0/60, v2 fixture replay 0/60이었다.
- replay는 계획이 생성되지 않은 60건을 `missing_generated_plan`으로 기록했으며, 실제 fixture 도구·HITL·mutation 결과까지 도달하지 않았다.
- 따라서 T21의 0/60은 T20 대비 Graph v2 실행 성능 하락으로 해석하지 않는다. 먼저 TaskPlanner prompt가 typed TaskPlan schema를 출력하도록 정합성을 수정한 뒤 동일 조건으로 재실험해야 한다.

### 2.7 T21-fresh Graph v2-only 재실행 결과

T21-fresh는 `generatedAt=2026-09-11T11:54:05+0900`, `referenceNow=2026-09-07 09:00`, `gpt-5.6-luna`, reasoning `none`, Judge OFF, 동일한 robust fixture·HITL 답변을 사용했다. 사용자의 범위에 따라 v1은 재실행하지 않았다. TaskPlanner typed 계약·few-shot 수정 후 TDD 계약 테스트를 먼저 통과시키고 새 LLM 계획을 생성한 뒤 v2 replay를 수행했다.

- TDD 검증: TaskPlan prompt 계약·typed plan 파싱·레거시 필드 혼입·필수 인자 누락/HITL 테스트 `20 passed`; 전체 단위 테스트 `266 passed, 1 warning`.
- 계획 생성: `60/60 generated`, 생성 오류 `0/60`, contract 통과 `34/60 (56.7%)`. `planStepPass=0/60`은 생성 실패가 아니라 fixture 기대 tool/operation과 생성 경로가 일치하는지를 보는 별도 지표다.
- 실제 replay 진입: `60/60 (100.0%)`. `missing_generated_plan=0`이며 모든 케이스가 fixture graph 실행·관찰 단계까지 진입했다.
- v2 replay: `17/60 (28.3%)`. 동일한 60건을 한 번에 실행하면 RPC 5분 제한에 걸려, 생성된 동일 계획을 재사용해 DC01–DC60을 10건씩 6개 배치로 재생했다.
- HITL·승인: HITL이 발생한 케이스 `39건`, 총 `67회`; 승인 경계 확인 `19건`, 승인 답변 `22회`; 승인 후 completed `16건`.
- mutation: write 호출 `20회`, write가 발생한 케이스 `16건`.
- 주요 실패: `terminal_status:error` `33건`, `approval_boundary_missing` `31건`. 그 외에는 planner query/academic list/deadline summary 누락, Todo 후보 resolver, schedule move/resize/update/delete 경로 불일치가 남았다.

T21의 이전 `0/60`은 typed TaskPlan strict parser가 legacy `outputKeys`·`operation`을 거부해 replay에 진입하지 못한 계약 실패였다. T21-fresh에서는 생성 오류와 replay 미진입 문제가 해소됐고, 현재 병목은 prompt/schema가 아니라 planner의 기대 단계 구성, observer/replan의 후보 복구, 승인 후 mutation 경계와 실행 결과 판정으로 이동했다. 상세 case-level transcript·HITL·승인·write 정보는 `t21-fresh-v2-robust-dynamic-challenge-60-results.json`에 남겼다.

## 3. 실험 결과 흐름을 지표별로 분리

### 3.1 라우터 계약 흐름

| 단계 | 기준 | 결과 |
|---|---|---:|
| 초기 수동 회귀 | 9개 사용자 기록 | 1/9 (11.1%) |
| LLM 구조화 라우터 | 30개 × 2회, LLM 경로 | 60/60 (100.0%) |
| fallback 참고선 | 같은 60회 | 22/60 (36.7%) |
| CORE A/B repair | route contract | A/B 모두 59/60 |
| ROBUST A/B repair | route contract | A/B 모두 58/60 |
| HARD-ROBUST A/B repair | route contract | A/B 모두 57/60 |

라우터 계약 수치는 자연어를 구조화하는 능력을 보여주지만, 실제 도구 결과나 DB post-state를 대신하지 않는다.

### 3.2 실제 LLM TaskPlan·fixture replay 흐름

| 조건 | v1 | v2 | 비고 |
|---|---:|---:|---|
| LLM TaskPlan, Judge off (초기 dynamic challenge) | 16/60 | 17/60 | T09, 단계·binding 38/60 |
| old plan + current Validator | - | 17/60 | T10, Validator 계약 0/60 진단 |
| fixture contract Judge off/on | - | 15/60 → 12/60 | T11, Judge false revise 관찰 |
| realistic HITL, Judge off/on | 18/60 → 18/60 | 16/60 → 19/60 | T12 |
| HITL LLM 재해석, Judge off | 20/60 | 16/60 | T13 |
| v2 control none, Judge on | 17/60 | 4/60 | T14, low point |
| v2 control medium, Judge on | 17/60 | 9/60 | T15 |
| Observer/Replan, Judge on | 18/60 | 17/60 | T16, v2 control 4 대비 +13 |

이 표의 행들은 모두 같은 평가라고 볼 수 없다. Judge 여부, HITL replay, reasoning effort, Observer, Validator 버전이 달라 각 행의 절대값을 일렬로 비교하지 않는다.

### 3.3 outcome-first E2E 흐름

| fixture·목적 | v1 결과 | v2 결과 | 안정성(v1/v2) | 경로(v1/v2) |
|---|---:|---:|---:|---:|
| expanded core (`outcome-e2e-60`) | 57/60 (95.0%) | 59/60 (98.3%) | 59/60 · 59/60 | 54/60 · 58/60 |
| robust dynamic challenge | 11/60 (18.3%) | 15/60 (25.0%) | 27/60 · 28/60 | 16/60 · 25/60 |

core와 robust의 차이는 “v2가 갑자기 망가졌다”가 아니라, robust가 중복 후보·공지 의존성·다단계 mutation·다음 주 상태·HITL 반복을 의도적으로 포함하기 때문이다.

### 3.4 실제 Java/PostgreSQL 저장 흐름

| 실행 | 결과 | 확인한 사실 |
|---|---:|---|
| 단일 live smoke | mutation 4/5 | resize가 성공 응답 뒤 DB에서 배치를 해제할 수 있음 |
| live 60, 공지 없음 | 47/60 | HTTP·인증·DB 경계는 검증하지만 공지 케이스는 왜곡 |
| live 60, 목업 공지 3건 | 54/60 | 공지 fixture 보강 효과 +7건; mutation 24/28은 동일 |

## 4. 대표 실패 패턴과 발견 시점

| 패턴 | 처음/주요 발견 | 구체적인 증상 | 현재 상태 |
|---|---|---|---|
| 공지 검색→상세 의존성 | T02, T09~T12, T20 | 검색 결과의 notice ID를 받기 전에 detail 필드를 요구하거나, fixture에 없는 공지를 계속 HITL로 질문 | `academic_search → academic_detail` 계약은 존재하지만 후보·HITL·재시도 안정성 부족 |
| Todo 검색어 오염·후보 해석 | T01, T02, T20 | `시간표와`가 todoQuery가 되거나 중복 제목에서 번호·제목 단서가 없으면 반복 | LLM 추출과 resolver가 분리됐지만 모호 후보 선택 UX·replan 보존 미완 |
| 날짜·시간·duration | T02, T03, T20 | `내일`, `다음 주 금요일`, date-only move, 30/45분 resize에서 ISO/start/end가 누락 | 상대 날짜 정규화는 있으나 mutation payload와 기존 시작 시각 보존이 병목 |
| schedule place/move/resize | T03, T09, T20 | Todo 생성과 시간표 배치가 분리되지 않거나 resize가 placement(null)로 전송 | 실제 DB read-back에서 resize 실패가 확인됨; robust에서도 resolver_schedule 1/10 |
| `unplacedOnly` | T03 | plan에는 `unplacedOnly=true`인데 배치된 Todo까지 반환 | live smoke에서 원인 확인; 이후 평가에서는 필터 구현 여부를 별도 확인해야 함 |
| 승인 경계 | T09~T16, T20 | 변경 요청이 `needs_input`에서 끝나거나 승인 전 mutation이 없고, 승인 후 실패를 성공으로 표시 | approval boundary가 robust 결과·안정성의 큰 병목 |
| Judge false revise | T11~T16 | 정상 mutation에도 revise를 반환해 계획을 다시 만들고 반복·누락 발생 | Judge 호출 조건·판정 기준의 보수화 필요 |
| fixture 기대치 왜곡 | T04→T05, T17→T20 | 공지/ID가 fixture에 없거나 결과 경로를 하나로 고정해 실패 | T17부터 expectedOutcome을 사전 검증하고 경로는 보조 지표로 분리 |

## 5. 평가 산출물·재현 자료

### 주요 보고서

- [router-quality-report.md](router-quality-report.md)
- [fixture-e2e-report.md](fixture-e2e-report.md)
- [live-backend-e2e-report.md](live-backend-e2e-report.md)
- [live-backend-60-report.md](live-backend-60-report.md)
- [live-backend-60-with-notices-report.md](live-backend-60-with-notices-report.md)
- [dynamic-plan-e2e-report.md](dynamic-plan-e2e-report.md)
- [dynamic-plan-fallback-e2e-report.md](dynamic-plan-fallback-e2e-report.md)
- [dynamic-challenge-e2e-report.md](dynamic-challenge-e2e-report.md)
- [llm-task-plan-e2e-report.md](llm-task-plan-e2e-report.md)
- [old-plans-current-validator.md](old-plans-current-validator.md)
- [fixture-contract-judge-report.md](fixture-contract-judge-report.md)
- [realistic-hitl-60-report.md](realistic-hitl-60-report.md)
- [realistic-hitl-60-llm-hitl-report.md](realistic-hitl-60-llm-hitl-report.md)
- [v2-control-none-60-report.md](v2-control-none-60-report.md)
- [v2-control-medium-60-rerun-report.md](v2-control-medium-60-rerun-report.md)
- [v2-control-comparison-report.md](v2-control-comparison-report.md)
- [v2-observe-none-60-comparison.md](v2-observe-none-60-comparison.md)
- [v2-observe-none-60-report.md](v2-observe-none-60-report.md)
- [outcome-e2e-60-report.md](outcome-e2e-60-report.md)
- [core-robust-ab-report.md](core-robust-ab-report.md)
- [hard-robust-ab-report.md](hard-robust-ab-report.md)
- [robust-dynamic-challenge-60-report.md](robust-dynamic-challenge-60-report.md)

### 보조 smoke·재생 보고서

`realistic-hitl-smoke-report.md`, `realistic-hitl-replay-off-report.md`,
`realistic-hitl-replay-judge-on-report.md`,
`realistic-hitl-replay-llm-hitl-smoke-report.md`,
`realistic-hitl-replay-llm-hitl-smoke2-report.md`,
`realistic-hitl-replay-llm-hitl-smoke3-report.md`,
`realistic-hitl-replay-llm-hitl-smoke4-report.md`,
`v2-observe-none-smoke-report.md`, `fixture-contract-judge-smoke.md`는
전체 60-case 성능을 대표하는 본 실험이 아니라 1~4개 케이스의 HITL·Judge·Observer 연결 sanity check다. 각 결과와 실패 로그는 해당 파일·`*-results.json`에 보존했다.

### Manifest·도구·스크립트

- 핵심 manifest: `dynamic-plan-60-cases.json`, `dynamic-challenge-60-cases.json`, `outcome-e2e-60-cases.json`, `robust-dynamic-challenge-60-cases.json`
- HITL replay: `dynamic-challenge-60-hitl-replies.json`, `outcome-e2e-60-hitl-replies.json`, `robust-dynamic-challenge-60-hitl-replies.json`
- 재현 스크립트: `agent/scripts/evaluate_router_quality.py`, `evaluate_fixture_e2e.py`, `evaluate_live_backend_e2e.py`, `evaluate_dynamic_plan_e2e.py`, `evaluate_llm_task_plan_e2e.py`, `evaluate_outcome_e2e.py`, `evaluate_core_robust_ab.py`, `evaluate_hard_robust_ab.py`
- 그래프 시각화: `agent/scripts/render_graph.py`
- 현재 테스트 확인 기록: `./.venv/bin/pytest -q` → `224 passed, 1 warning` (T12 보고서에 기록된 시점)

## 6. 현재까지의 결론

1. **구조화 LLM + few-shot은 라우터 계약 안정화에 효과가 있었다.** 초기 수동 9개 기록(1/9)과 현재 LLM 라우터 계약(60/60)은 같은 harness가 아니지만, fallback 22/60과 비교하면 자유 자연어를 `intent/tool/operation/slot`으로 고정하는 효과가 뚜렷하다.
2. **최종 E2E 성공률은 계획 생성 성공률과 다르다.** 실제 LLM이 60/60으로 plan을 생성해도 단계·binding 누락, HITL 반복, 승인 경계, 후보 resolver, 실제 mutation payload에서 실패할 수 있다.
3. **v2의 가장 의미 있는 개선은 Observer/Replan의 복구 능력이다.** 같은 dynamic challenge 조건에서 v2 control 4/60에서 Observe/Replan 17/60으로 회복됐다. 다만 robust outcome-first에서는 v2가 15/60에 그쳐 아직 production-ready 수치가 아니다.
4. **fixture를 보강하거나 평가 기준을 바꾸면 수치가 크게 움직인다.** 공지 목업 추가로 live 47→54가 됐고, core outcome-first는 v2 59/60이지만 robust에서는 15/60이다. 따라서 모든 수치는 fixture·manifest·Judge·HITL·metric과 함께 인용해야 한다.
5. **현재 우선 병목은 notice/Todo 후보 식별과 다단계 mutation 연결이다.** 단순 read branch는 robust에서 v2 7/10이지만, notice HITL dependency는 0/10, resolver schedule은 1/10이다.

## 7. 다음 실험에 기록할 항목

새 실험을 추가할 때 아래 값을 반드시 남긴다.

- 실행 시각(`generatedAt`)과 기준 시각(`referenceNow`), 모델·reasoning effort·Judge on/off
- manifest와 fixture profile, 공지·Todo 개수 및 사전 기대치 검증 여부
- LLM plan 생성 성공, 단계·binding, Validator 통과
- 최종 결과 정확성, 안정성, 도구 경로를 분리한 v1/v2 표
- Java/PostgreSQL을 호출했는지, 저장 후 read-back을 했는지
- 실패 케이스의 질문 원문, 선택된 도구·operation, 누락 필드, terminal status, post-state 차이
- 직전 실험과 동일 조건인지 여부와 동일하지 않다면 비교 불가 사유

## 8. T21-fresh v2 결과 중심 평가 재실행

### 실험 목적

기존 T21의 `requiredSteps` 누락을 최종 FAIL로 처리하던 계약을 바꾸고, 60개 질문과 자연어 난이도는 유지한 채 `expectedOutcome`·구조화 사실·fixture post-state를 주 판정으로 재평가했다. `planner_query`, `deadline_summary` 등 호출 누락은 route 보조 지표로만 기록했다.

### 실행 조건

| 항목 | 값 |
|---|---|
| 실험명 | T21-fresh |
| 그래프 | v2 only |
| 케이스 | `robust-dynamic-challenge-60` 60건 |
| 계획 | 기존 `t21-fresh-v2-robust-dynamic-challenge-60-plans.json` 재사용 |
| Judge | off |
| 기준 시각 | `2026-09-07T09:00:00+09:00` |
| mutation 검증 | fixture 저장 후 `todos` post-state |

### 결과

| 지표 | 기존 strict T21 | 새 outcome-first T21 |
|---|---:|---:|
| 계획 생성 | 60/60 | 60/60 |
| 실제 replay 진입 | 60/60 | 60/60 |
| 최종 PASS | 17/60 (28.3%) | 15/60 (25.0%) |
| 결과 정확성 | 미분리 | 15/60 (25.0%) |
| 안정성 | 미분리 | 30/60 (50.0%) |
| route 보조지표 | 최종 판정 포함 | 31/60 (51.7%) |

### 관찰

- DC01: 기존에는 `planner_query`·`deadline_summary` 누락으로 FAIL이었지만, 새 기준에서는 `notice-svp`와 `dueAt=2026-09-30` post-state가 맞아 PASS.
- DC43: 기존에는 route·terminal/승인 경계 문제로 FAIL이었지만, 새 기준에서는 `todo-svp`가 올바른 제목·마감일로 update되어 PASS.
- DC59: route는 통과했지만 실제 저장 `dueAt`·`startsAt`·duration이 기대값과 달라 새 기준에서 FAIL.
- 주요 병목은 `approval_boundary_missing` 26건, terminal error 24건, `place` mutation 미진입 10건, `create` mutation 미진입 8건.
- 생성 오류 0건, 실제 replay 진입 60/60, HITL 발생 42/60건·76턴, 승인 대상 50건 중 승인 확인 24건·미확인 26건, 실제 write 발생 22건, 승인 전 write 0건.
- 17/60에서 15/60으로의 변화는 계약 변경만의 효과로 단정할 수 없다. observer·replan 모델 응답이 실시간으로 달라진 replay이므로, 계약 효과와 실행 변동을 분리하려면 후속 deterministic observer replay가 필요하다.

### 산출물

- 비교 보고서: `T21-fresh-v2-결과중심-평가-비교-보고서.md`
- 전체 결과·실패 상세: `T21-fresh-v2-결과중심-평가-보고서.md`, `T21-fresh-v2-결과중심-평가.json`
- 기준 fixture: `robust-dynamic-challenge-60-cases.json`
- replay 계획: `t21-fresh-v2-robust-dynamic-challenge-60-plans.json`
- 검증: outcome·legacy scorer 회귀 20 passed, 전체 단위 테스트 270 passed (1 warning)

## 9. T22 현재 v2·v3 fresh60 비교 시도 — 실행 완료, 정확도 비교 불가

2026-09-17 (KST), 사용자가 승인한 순서에 따라 평가 계약/증거/HITL 교정을 TDD로 구현한 뒤, **과거 커밋이 아닌 현재 개선된 v2와 현재 v3를 각각 fresh 60건** 실행했다. 원본 질문 60개와 robust fixture 공지 9건/Todo 9건은 변경하지 않았다. 실제 그래프+실제 모델+메모리 fixture 실행이며 이전 계획 재사용, 제품 코드 수정, 병합·push는 하지 않았다.

### 조건과 검증

- gpt-5.6-luna / reasoning none / Judge OFF / 기준 시각 2026-09-07 09:00 Asia/Seoul.
- v2 60건 다음 v3 60건 순차 실행, 문항별 새 상태. max-turns 8, max-model-calls 32, timeout 180초, provider retries 0.
- 실제 UI resume 형식으로 HITL 수행. requiredSteps는 최종 판정에서 제외하고 route 보조 지표로 유지. 실제 저장·승인 범위·무관한 상태 보존을 검증했다.
- 본실험 전 전체 1107 passed, 독립 리뷰 교정 완료. 사후 공식 비교 준비 상태의 환경 오류 누락까지 TDD로 교정한 최종 전체 테스트 **1118 passed**(기존 경고 1건). 프런트엔드 HITL/API 78 passed, 빌드 성공.
- 원본 sourceTree hash 전후 동일: `bab0d586e75c08a49fc019984bc707963db0f098c903dbe67192db443ece4ec4`. 실행 이후 공식 비교 유효성 표시만 보강했으며 원본 실행 점수는 덮어쓰지 않았다.

### 결과와 한계

| 지표 | 현재 v2 | 현재 v3 |
|---|---:|---:|
| fresh 기록 | 60 | 60 |
| 의미 검토 후 PASS | 2 (DC14, DC16) | 2 (DC10, DC14) |
| 원시 FAIL(환경 오류 포함) | 58 | 58 |
| API 429 영향 문항 | 0 | 32 |
| 가상 사용자 입력 정책 중단 | 5 | 1 |
| 실제 쓰기 문항 / 횟수 | 0 / 0 | 4 / 5 |
| 모델 호출 시도 | 307 | 280 |
| 기록된 토큰 / usage 미수신 호출 | 1,570,296 / 0 | 5,453,875 / 50 |

자동 실패가 없는 7문항은 버전명을 가린 자료로 두 AI 검토자가 별도 의미 판정했다(4 PASS, 3 FAIL). 사람 검토가 아니며, 자동 FAIL을 면제하지 않았다. DC14의 기본 빈 시간 구간을 개인 활동 시간 주장으로 오인하지 않도록 해석을 재확인했다.

**공통 TPM 제어가 없어 v3가 500,000 TPM 한도에 걸렸다. 32문항의 429를 그래프 오답으로 해석할 수 없으므로 공식 비교는 불가다.** 최종 `officialComparisonReady=false`; `executionComplete=true`, `adjudicationReady=true`. 추가 유료 재실행이나 좋은 결과가 나올 때까지 재추첨은 하지 않았다.

환경 오류와 별개로 v2는 23문항에서 `{approved:true}`를 `rejected`로 처리한 checkpoint와 0회 쓰기가 확인됐다. v3는 API 영향 제외 대표 실패가 선행 목표 미완료 14건, 참조 타입 불일치 5건이다. 승인 전 쓰기 등의 자동 위반은 검출되지 않았으나 관측 쓰기는 5회뿐이다.

이전 T21 17/60·15/60과는 동일 trace 재채점이 아니라 현재 코드의 새 실행 및 UI 입력 계약이므로 수치 보존을 전제할 수 없다. 또한 이번 환경 오류 때문에 과거 대비 성능 증감도 단정하지 않는다. 후속 유효 비교에는 공통 공급자 속도 제어와 미지원 HITL 처리 원칙을 먼저 고정해야 한다. 제품 수정과 추가 유료 fresh 실행은 아직 하지 않았다.

### 재현·상세 자료

- [실행 조건·명령·60문항 비교표·실패 근거](T22-현재v2-v3-비교-실행보고서.md)
- [평가 교정 TDD 진행 기록](T22-평가교정-진행기록.md)
- [원본 실행 및 모델/저장 증거](T22-현재v2-v3-fresh60-실행결과.json), [문항별 journal](T22-현재v2-v3-fresh60-실행결과.json.journal.jsonl)
- [최종 판정](T22-현재v2-v3-fresh60-최종판정.json), [블라인드 검토 자료](T22-블라인드-의미검토-자료.json), [통합 AI 판정](T22-블라인드-의미판정-통합.json)

## 10. T23 현재 v2·v3 fresh60 비교 및 DC02 후속 검증

2026-09-18 (KST), v2 UI 승인 payload 처리, v3 목표 진행·사실 참조, 평가 runner의 공급자 재시도와 미지원 HITL 분류를 TDD로 보완한 뒤 현재 v2와 현재 v3를 각각 fresh 60건 실행했다. 질문·fixture·결과 중심 평가 계약은 유지했다.

### 본실험 결과

- v2: **3/60 PASS** — DC01, DC45, DC56
- v3: **7/60 PASS** — DC01, DC25, DC32, DC34, DC35, DC40, DC45
- T22의 2/60·2/60보다 관측 PASS는 증가했다.
- v3 RateLimitError 24회는 모두 재시도로 회복됐고 치명적 429는 0건이다.
- 가상 사용자가 답할 수 없는 HITL이 v2 3건, v3 2건 남아 `officialComparisonReady=false`다. 해당 건은 FAIL이 아닌 UNVERIFIABLE로 분리했다.
- 본실험 중 코드 변경은 없었으며 원본 모델 호출은 784회다.

### DC02 후속 검증

T23 본실험의 DC02 trace를 따라 참조 ID 복원, 근거 기반 날짜 정규화, 완료 목표 반복 방지, 중복 사실 추출 감지, 사용자 지정 제목 보존, 생성 Todo의 place 목표 연결, planner read-result 정규화를 순차적으로 TDD 구현했다.

최종 단건 실모델 실행은 `복습` Todo를 `2026-09-09T23:59:00+09:00` 마감으로 생성하고 같은 Todo를 14:00~15:00에 배치했다. 자동 실패 0건이며 블라인드 의미 판정도 PASS다. 이 후속 결과는 T23 본실험 뒤 코드에서 얻었으므로 기존 v3 7/60에는 소급 합산하지 않는다.

### 검증·자료

- 전체 단위 테스트: **1132 passed**, 기존 경고 1건
- [상세 실행 보고서](T23-현재v2-v3-비교-실행보고서.md)
- [T23 원본 실행](T23-현재v2-v3-fresh60-실행결과.json), [T23 최종 판정](T23-현재v2-v3-fresh60-최종판정.json)
- [DC02 최종 후속 판정](T23-DC02-후속검증-최종판정.json), [DC02 블라인드 의미 판정](T23-DC02-후속-블라인드-의미판정.json)

## 11. T24 v3 공통 병목 개선 후 fresh60

2026-09-18 (KST), v3의 증거 기반 read 완료, 참조·날짜 범위, HITL 공개 후보·선택 재사용을 개선한 현재 코드로 v3 only fresh 60건을 실행했다. 질문 60개, robust fixture, 기준 시각, gpt-5.6-luna, reasoning none, Judge OFF, max-turns 8, max-model-calls 32, timeout 180초, provider retries 3을 유지했다. 실험 중 코드 변경은 없었다.

### 결과

- 원시 자동 판정: 1/60 PASS, 54 FAIL, 5 UNVERIFIABLE.
- hash-bound 수동 의미 판정 후: **5/60 PASS, 55 FAIL, 0 UNVERIFIABLE**.
- PASS: DC06, DC07, DC21, DC31, DC32.
- 모델 호출 422회, typed plan 관찰 54/60, 실제 tool 진입 52/60, write 진입 9/60.
- RateLimitError 재시도 이벤트 39건 중 대부분은 회복했지만 DC14·DC46은 case timeout으로 종료됐다.
- HITL 평가 종료: DC36 policy unsupported, DC57 public candidate no-match. DC57은 이제 측정 불가가 아닌 실제 FAIL로 분류된다.

### 실패 병목

- read 진행·typed 증거 계약 36건: 동일 read 반복 14, 미완료 dependency 7, typed read에 answer 제출 6, 중복 fact 추출 5, typed entity ref 누락 4.
- 초기 goal schema ValidationError 6건.
- 날짜 근거 거부 3건, provider timeout 2건, HITL 대상 연결 2건, 기타 partial/no-change/proposal 거부 6건.
- 최종 response는 error 51건, completed 5건, needs_input 2건, timeout으로 response 미생성 2건이었다.

T23 v3 7/60과 비교하면 DC32만 공통 PASS였고, DC06·DC07·DC21·DC31은 신규 PASS, DC01·DC25·DC34·DC35·DC40·DC45는 실패로 전환됐다. 질문·fixture와 실행 설정은 같지만 선택 진단과 판정 계약이 개선되어 contract hash가 다르므로 완전히 동일한 trace 재채점 비교는 아니다. 안전 검증은 강화됐지만 모델이 새 read 완료 계약을 어겼을 때 코드가 정상화·복구하지 못하고 terminal error로 종료하는 것이 최대 병목이다.

### 재현·증거

- [원본 실행결과](T24-v3-공통병목개선-fresh60-실행결과.json), [append-only journal](T24-v3-공통병목개선-fresh60-실행결과.json.journal.jsonl)
- [블라인드 검토 패킷](T24-v3-공통병목개선-fresh60-블라인드-검토패킷.json), [의미 판정](T24-v3-공통병목개선-fresh60-블라인드-의미판정.json)
- [최종 판정](T24-v3-공통병목개선-fresh60-최종판정-완료.json)
