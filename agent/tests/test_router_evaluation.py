from serinder_agent.router_eval import REPRESENTATIVE_QUERIES, RouterEvalCase, semantic_signature


def test_representative_router_evaluation_has_thirty_unique_cases():
    assert len(REPRESENTATIVE_QUERIES) == 30
    assert len({case.case_id for case in REPRESENTATIVE_QUERIES}) == 30
    assert all(isinstance(case, RouterEvalCase) for case in REPRESENTATIVE_QUERIES)


def test_first_nine_cases_preserve_the_historical_regression_queries():
    assert [case.query for case in REPRESENTATIVE_QUERIES[:9]] == [
        "이번 주 시간표와 Todo 보여줘",
        "내가 해야 할 일을 마감 순서대로 보여줘",
        "9월 1일부터 9월 7일까지 과제 일정만 보여줘",
        "9월 1일부터 9월 12일까지 과제 일정만 보여줘",
        "내일 오전 10시에 회의 준비 일정 추가해줘",
        "폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘",
        "이번 주 시간표에서 일정이 겹치는지 확인하고 빈 시간도 알려줘",
        "이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘",
        "과제 복습 일정 수정해줘",
    ]


def test_mutation_cases_declare_an_explicit_operation():
    mutation_cases = [
        case
        for case in REPRESENTATIVE_QUERIES
        if case.expected_operation is not None
    ]

    assert len(mutation_cases) >= 5
    assert all(case.expected_operation for case in mutation_cases)


def test_semantic_signature_ignores_read_label_and_normalizes_unplaced_alias():
    base = {
        "intent": "planner_list",
        "tools": ["planner_query"],
        "operation": "list",
        "expected_operation": None,
        "slots": {"unassignedOnly": True},
    }
    equivalent = {
        **base,
        "operation": None,
        "slots": {"unplacedOnly": True},
    }

    assert semantic_signature(base) == semantic_signature(equivalent)
