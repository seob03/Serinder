# Agent v3 구현 가이드

현재 제품 경로는 `graph_v3.py` 하나이며, 외부 API는 `/agent/*` 경로를 사용한다.

핵심 모듈은 다음과 같다.

- `graph_v3.py`: LangGraph 상태 전이, HITL resume, 최종 응답 조립
- `v3/planner.py`: `GoalPlan`과 현재 단계의 `ActionDecision` 생성
- `v3/compiler.py`: Action을 허용된 도구 호출 계약으로 변환
- `v3/execution.py`, `v3/executor.py`: 단일 실행 단계와 읽기 도구 실행
- `v3/mutations.py`: 승인, 멱등성 journal, 쓰기, read-back 검증
- `v3/facts.py`: Typed Fact와 Provenance 저장
- `v3/progression.py`, `v3/completion.py`: 목표 완료 판정과 사용자 응답 생성
- `chat_store.py`: 사용자별 채팅방과 메시지 영속화
- `observability.py`: Phoenix/OpenTelemetry 추적

LLM은 도구를 직접 실행하거나 성공을 선언하지 않는다. Compiler가 도구 계약을 검사하고, 쓰기는 사용자 승인 후 실행하며, 최종 성공은 실제 저장 상태를 다시 읽어 확인한다.
