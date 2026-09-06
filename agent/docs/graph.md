# Graph·CRAG 폴더 해설

## contracts.py

TOOL_CONTRACTS가 도구별 필수 필드와 읽기/쓰기 위험도를 선언한다.
validate_tool_call()은 백엔드 호출 전에 missing/unsupported operation을
검사한다. 수정·삭제는 itemId를 내부적으로 요구하지만 실제 사용자에게는
식별자를 묻지 않고 todo_resolve 후보 선택 단계로 보낸다.

## crag.py

select_tools()가 LLM 후보를 고정 catalog로 제한하고 중복을 제거한다.
deadline_summary와 schedule_analysis에는 planner_query를 자동 선행시키고,
공지 상세 요청에는 academic_search → academic_detail을 연결한다. 일반 조회에
섞인 todo_resolve는 제거해 같은 planner를 두 번 호출하지 않는다.

## graph_impl.py

그래프 노드는 extract_plan → select_tools → (ask_fields | execute_reads |
draft_mutation) → verify_results → format_result로 연결된다.

- execute_reads: dependency 없는 call을 같은 wave에서 병렬 실행하고 다음
  wave에 의존 결과를 주입한다. 매 call마다 ToolMessage trace를 만든다.
- select_notice_target: 검색 후보가 여러 개일 때만 번호 선택 interrupt를 띄우고,
  고른 ID를 detail call에 주입한다.
- select_todo_target: 유사 Todo를 최대 5개 공개하고 사용자가 번호/제목으로
  고른 뒤 내부 ID를 mutation args에만 넣는다.
- draft_mutation/apply_mutations: 승인 전에는 쓰지 않고, 승인 뒤 생성 ID를
  다음 schedule call에 전달하는 순차 체인이다.
- verify_results: 각 쓰기 call의 성공 여부를 모아 부분 실패를 숨기지 않는다.

## graph.py

공개 facade다. MemorySaver의 thread_id를 고정해 같은 방의 interrupt를 이어가고,
명백히 다른 새 질문이 stale HITL 답변으로 들어오면 기존 checkpoint를 재개하지
않는다. 영속 store에서 복원한 history와 message sink도 이 경계에서 그래프에
주입한다.
