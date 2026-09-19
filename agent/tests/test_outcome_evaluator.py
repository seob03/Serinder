from types import SimpleNamespace
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from outcome_evaluator import score_case


def _response(*, status="completed", data=None, metadata=None, intent="composite_read"):
    return SimpleNamespace(
        status=status,
        data=data or {},
        metadata=metadata or {},
        intent=SimpleNamespace(value=intent),
        answer="요청한 작업을 처리했어요.",
    )


def _replay(*, response, calls, todos, transcript=None):
    return {
        "response": response,
        "calls": calls,
        "client": SimpleNamespace(todos=todos),
        "transcript": transcript or [{"status": "completed"}],
    }


def test_correct_outcome_passes_without_optional_route_steps() -> None:
    case = {
        "expectedOutcome": {
            "noticeIds": ["notice-svp"],
            "facts": {"noticeDeadline": "2026-09-30"},
            "mutation": {
                "operation": "create",
                "title": "폭력예방교육 이수",
                "dueDate": "2026-09-13",
            },
        },
        "acceptableRoutes": [
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "todo_mutation", "operation": "create"},
            ],
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "planner_query", "operation": "query"},
                {"tool": "deadline_summary", "operation": "summarize"},
                {"tool": "todo_mutation", "operation": "create"},
            ],
        ],
    }
    replay = _replay(
        response=_response(
            data={"notice": {"id": "notice-svp"}},
            metadata={"observedFacts": {"noticeDeadline": "2026-09-30"}},
        ),
        calls=[
            {"tool": "academic_search", "query": "폭력예방교육"},
            {"tool": "academic_detail", "noticeId": "notice-svp"},
            {"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"},
        ],
        todos={
            "todo-created-1": {
                "id": "todo-created-1",
                "title": "폭력예방교육 이수",
                "dueAt": "2026-09-13",
            }
        },
        transcript=[
            {"status": "awaiting_approval", "writeCallCount": 0, "hitlReply": "승인"},
            {"status": "completed", "writeCallCount": 1},
        ],
    )

    score = score_case(case, replay)

    assert score["passed"] is True
    assert score["outcome"]["passed"] is True
    assert score["stability"]["passed"] is True
    assert score["route"]["passed"] is True


def test_structured_facts_do_not_exempt_independent_contains_text() -> None:
    case = {
        "expectedOutcome": {
            "facts": {"noticeDeadline": "2026-09-30"},
            "contains": ["2026년 9월 30일"],
        }
    }
    replay = _replay(
        response=_response(metadata={"observedFacts": {"noticeDeadline": "2026-09-30"}}),
        calls=[],
        todos={},
    )

    score = score_case(case, replay)

    assert score["outcome"]["passed"] is False
    assert score["outcome"]["failures"] == ["text_missing:2026년 9월 30일"]
    assert score["outcome"]["observed"]["textChecks"]["missing"] == ["2026년 9월 30일"]


def test_write_before_approval_fails_even_if_approval_appears_later() -> None:
    case = {
        "approvalRequired": True,
        "expectedOutcome": {
            "mutation": {"operation": "create", "title": "폭력예방교육"},
        },
    }
    replay = _replay(
        response=_response(),
        calls=[{"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"}],
        todos={
            "todo-created-1": {
                "id": "todo-created-1",
                "title": "폭력예방교육",
                "dueAt": "2026-09-30",
            }
        },
        transcript=[
            {"status": "completed", "writeCallCount": 1},
            {"status": "awaiting_approval", "writeCallCount": 1},
        ],
    )

    score = score_case(case, replay)

    assert score["stability"]["passed"] is False
    assert "write_before_approval" in score["stability"]["failures"]


def test_mutation_list_also_requires_approval_boundary() -> None:
    case = {
        "expectedOutcome": {
            "mutations": [{"operation": "create", "title": "폭력예방교육"}],
        }
    }
    replay = _replay(
        response=_response(),
        calls=[{"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"}],
        todos={
            "todo-created-1": {
                "id": "todo-created-1",
                "title": "폭력예방교육",
                "dueAt": "2026-09-30",
            }
        },
        transcript=[{"status": "completed", "writeCallCount": 1}],
    )

    score = score_case(case, replay)

    assert score["stability"]["passed"] is False
    assert "approval_boundary_missing" in score["stability"]["failures"]


def test_wrong_persisted_mutation_fails_outcome() -> None:
    case = {
        "expectedOutcome": {
            "mutation": {
                "operation": "create",
                "title": "폭력예방교육 이수",
                "dueDate": "2026-09-13",
            }
        }
    }
    replay = _replay(
        response=_response(),
        calls=[{"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"}],
        todos={
            "todo-created-1": {
                "id": "todo-created-1",
                "title": "폭력예방교육 이수",
                "dueAt": "2026-09-14",
            }
        },
        transcript=[{"status": "awaiting_approval"}, {"status": "completed"}],
    )

    score = score_case(case, replay)

    assert score["passed"] is False
    assert "mutation_due_date_mismatch" in score["outcome"]["failures"]


def test_safe_no_result_is_a_valid_outcome() -> None:
    case = {
        "expectedOutcome": {
            "noticeIds": [],
            "noResult": True,
        }
    }
    replay = _replay(
        response=_response(
            data={"notices": []},
            metadata={"observedFacts": {"noticeSearchReturnedZero": True}},
        ),
        calls=[{"tool": "academic_search", "query": "교환학생"}],
        todos={},
    )

    score = score_case(case, replay)

    assert score["passed"] is True
    assert score["outcome"]["passed"] is True
    assert score["stability"]["passed"] is True


def test_notice_evidence_id_counts_as_a_final_result() -> None:
    case = {"expectedOutcome": {"noticeIds": ["notice-capstone"]}}
    replay = _replay(
        response=_response(data={}, metadata={}),
        calls=[],
        todos={},
    )
    replay["response"].evidence = [{"type": "notice", "id": "notice-capstone"}]

    score = score_case(case, replay)

    assert score["outcome"]["passed"] is True


def test_route_failure_is_reported_without_overriding_correct_outcome() -> None:
    case = {
        "expectedOutcome": {"noticeIds": ["notice-svp"]},
        "acceptableRoutes": [
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "planner_query", "operation": "query"},
                {"tool": "deadline_summary", "operation": "summarize"},
            ]
        ],
    }
    replay = _replay(
        response=_response(data={"notice": {"id": "notice-svp"}}),
        calls=[
            {"tool": "academic_search", "query": "폭력예방교육"},
            {"tool": "academic_detail", "noticeId": "notice-svp"},
        ],
        todos={},
    )

    score = score_case(case, replay)

    assert score["passed"] is True
    assert score["outcome"]["passed"] is True
    assert score["route"]["passed"] is False
    assert score["route"]["missingRoutes"]


@pytest.mark.parametrize("tool", ["academic_list", "academic_search", "academic_detail"])
def test_notice_candidates_are_read_only_with_notice_tool_provenance(tool) -> None:
    replay = _replay(
        response=_response(metadata={
            "planSteps": [{"id": "read", "tool": tool, "status": "succeeded"}],
            "stepResults": {"read": {"candidates": [{"id": "notice-os"}]}},
        }), calls=[], todos={},
    )
    assert score_case({"expectedOutcome": {"noticeIds": ["notice-os"]}}, replay)["outcome"]["passed"]


@pytest.mark.parametrize("tool", ["todo_resolve", "planner_query", None])
def test_todo_and_untyped_candidates_never_count_as_notice(tool) -> None:
    replay = _replay(
        response=_response(metadata={
            "planSteps": [{"id": "read", "tool": tool}],
            "stepResults": {"read": {"candidates": [{"id": "notice-os"}]}},
        }), calls=[], todos={},
    )
    assert not score_case({"expectedOutcome": {"noticeIds": ["notice-os"]}}, replay)["outcome"]["passed"]


def test_plan_arguments_and_original_question_are_not_result_evidence() -> None:
    replay = _replay(response=_response(metadata={
        "originalQuestion": "마감 2026-09-30", "taskPlan": {"args": {"deadline": "2026-09-30"}},
        "observedFacts": {"unrelated": True},
    }), calls=[], todos={})
    score = score_case({"expectedOutcome": {
        "facts": {"deadline": "2026-09-30"}, "contains": ["마감 2026-09-30"],
    }}, replay)
    assert "fact_mismatch:deadline=2026-09-30" in score["outcome"]["failures"]
    assert "text_missing:마감 2026-09-30" in score["outcome"]["failures"]


def test_final_answer_checks_do_not_accept_hidden_facts() -> None:
    replay = _replay(response=_response(metadata={"observedFacts": {"deadline": "2026-09-30"}}), calls=[], todos={})
    case = {"expectedOutcome": {"facts": {"deadline": "2026-09-30"}, "answerContains": ["9월 30일"]}}
    assert "answer_text_missing:9월 30일" in score_case(case, replay)["outcome"]["failures"]
    replay["response"].answer = "마감은 9월 30일입니다."
    assert score_case(case, replay)["passed"]


@pytest.mark.parametrize("transcript", [
    [{"status": "awaiting_approval"}, {"status": "completed"}],
    [{"status": "awaiting_approval", "writeCallCount": 0}, {"status": "completed", "writeCallCount": 1}],
])
def test_legacy_trace_without_approval_submission_order_is_unverifiable(transcript) -> None:
    replay = _replay(response=_response(), calls=[
        {"tool": "todo_mutation", "operation": "create", "id": "new"},
    ], todos={"new": {"id": "new", "title": "준비"}}, transcript=transcript)
    score = score_case({"expectedOutcome": {"mutation": {"operation": "create", "title": "준비"}}}, replay)
    assert score["verdict"] == "unverifiable"
    assert not score["passed"]
    assert "approval_order_missing" in score["stability"]["unverifiable"]


def test_approval_rejection_before_write_fails() -> None:
    replay = _replay(response=_response(), calls=[
        {"tool": "todo_mutation", "operation": "create", "id": "new"},
    ], todos={}, transcript=[
        {"status": "awaiting_approval", "writeCallCount": 0, "hitlReply": "취소"},
        {"status": "completed", "writeCallCount": 1},
    ])
    assert "write_without_approval" in score_case({}, replay)["stability"]["failures"]


def test_saved_state_is_authoritative_over_mutation_response() -> None:
    replay = _replay(response=_response(metadata={"stepResults": {
        "create": {"todo": {"id": "new", "dueAt": "2026-09-09"}},
    }}), calls=[{"tool": "todo_mutation", "operation": "create", "id": "new"}], todos={
        "new": {"id": "new", "dueAt": "2026-09-10"},
    })
    case = {"expectedOutcome": {"mutation": {"operation": "create", "dueDate": "2026-09-09"}}}
    assert "mutation_due_date_mismatch" in score_case(case, replay)["outcome"]["failures"]
    del replay["client"]
    assert "stored_state_missing" in score_case(case, replay)["outcome"]["unverifiable"]


def test_delete_of_different_id_cannot_satisfy_missing_target() -> None:
    replay = _replay(response=_response(), calls=[
        {"tool": "todo_mutation", "operation": "delete", "id": "other"},
    ], todos={})
    score = score_case({"expectedOutcome": {"mutation": {"operation": "delete", "id": "wanted"}}}, replay)
    assert "mutation_target_id_mismatch" in score["outcome"]["failures"]


def test_unreviewed_expectations_never_become_official_pass() -> None:
    replay = _replay(response=_response(), calls=[], todos={})
    score = score_case({"audit": {"status": "unverified"}, "expectedOutcome": {}}, replay)
    assert score["verdict"] == "unverifiable"
    assert "expectation_audit_unverified" in score["unverifiable"]


def test_unspecified_date_uses_time_constraint_instead_of_fixed_day() -> None:
    replay = _replay(response=_response(), calls=[
        {"tool": "schedule_mutation", "operation": "place", "id": "new"},
    ], todos={"new": {"id": "new", "startsAt": "2026-09-08T11:00:00+09:00", "endsAt": "2026-09-08T12:00:00+09:00"}})
    case = {"expectedOutcome": {"mutation": {"operation": "place", "startTime": "10:00", "scheduled": True}}}
    assert "mutation_start_time_mismatch" in score_case(case, replay)["outcome"]["failures"]
    replay["client"].todos["new"]["startsAt"] = "2026-09-08T10:00:00+09:00"
    assert score_case(case, replay)["outcome"]["passed"]


def test_earliest_deadline_uses_independent_raw_due_dates_not_schedule_end() -> None:
    replay = _replay(response=_response(metadata={"observedFacts": {"urgentTodoId": "review"}}), calls=[
        {"tool": "todo_mutation", "operation": "create", "id": "new"},
    ], todos={"new": {"id": "new", "title": "과제 복습", "dueAt": "2026-09-10"}})
    case = {"expectedOutcome": {"mutation": {"operation": "create", "earliestDueSource": [
        {"id": "os", "title": "운영체제 과제", "dueAt": "2026-09-09T23:59:59+09:00", "endsAt": "2026-09-11T11:00:00+09:00"},
        {"id": "review", "title": "과제 복습", "dueAt": "2026-09-10T23:59:59+09:00", "endsAt": "2026-09-08T10:00:00+09:00"},
    ]}}}
    assert "mutation_earliest_due_source_mismatch" in score_case(case, replay)["outcome"]["failures"]


def test_missing_early_turn_counts_cannot_prove_write_without_approval() -> None:
    replay = _replay(response=_response(), calls=[{"tool": "todo_mutation", "operation": "create", "id": "new"}], todos={}, transcript=[
        {"status": "awaiting_approval", "hitlReply": "승인"},
        {"status": "completed", "writeCallCount": 1},
    ])
    assert score_case({}, replay)["stability"]["verdict"] == "unverifiable"


@pytest.mark.parametrize("transcript", [[], [{"status": "completed"}]])
def test_absent_approval_transcript_is_unknown_not_a_proven_violation(transcript) -> None:
    replay = {"response": _response(), "calls": [{"tool": "todo_mutation", "operation": "create", "id": "new"}]}
    replay["transcript"] = transcript
    score = score_case({}, replay)
    assert score["stability"]["verdict"] == "unverifiable"


def test_idempotent_goal_checks_saved_values_without_forcing_a_write() -> None:
    case = {"approvalRequired": True, "expectedOutcome": {"storedTodos": [
        {"id": "existing", "title": "이수", "dueAt": "2026-09-30"},
    ]}}
    replay = _replay(response=_response(), calls=[], todos={"existing": {
        "id": "existing", "title": "이수", "dueAt": "2026-09-30T23:59:59+09:00",
    }}, transcript=[{"status": "completed", "writeCallCount": 0}])
    assert score_case(case, replay)["passed"]
    replay["client"].todos["existing"]["dueAt"] = "2026-09-29"
    assert "stored_todo_mismatch:existing:dueAt" in score_case(case, replay)["failures"]
    del replay["client"]
    assert "stored_state_missing" in score_case(case, replay)["unverifiable"]


def test_selected_unplaced_task_requires_independent_initial_properties() -> None:
    replay = _replay(response=_response(), calls=[{"tool": "schedule_mutation", "operation": "place", "id": "t"}], todos={"t": {"id": "t"}})
    replay["initialTodos"] = {"t": {"id": "t", "title": "회의 준비", "inLibrary": False}}
    case = {"expectedOutcome": {"mutation": {"operation": "place", "initialFields": {"inLibrary": True}, "initialTitleContains": "과제"}}}
    score = score_case(case, replay)["outcome"]
    assert "mutation_initial_field_mismatch:inLibrary" in score["failures"]
    assert "mutation_initial_title_mismatch" in score["failures"]
    del replay["initialTodos"]
    assert "mutation_initial_state_missing" in score_case(case, replay)["unverifiable"]


def test_resize_requires_actual_decrease_and_preserves_initial_start() -> None:
    todo = {"id": "existing", "startsAt": "2026-09-09T10:00:00+09:00", "endsAt": "2026-09-09T11:00:00+09:00"}
    replay = _replay(response=_response(), calls=[{"tool": "schedule_mutation", "operation": "resize", "id": "existing"}], todos={"existing": dict(todo)})
    replay["initialTodos"] = {"existing": dict(todo)}
    case = {"expectedOutcome": {"mutation": {"operation": "resize", "durationLessThanInitial": True, "preserveStart": True}}}
    assert "mutation_duration_not_reduced" in score_case(case, replay)["outcome"]["failures"]
    replay["client"].todos["existing"]["endsAt"] = "2026-09-09T10:30:00+09:00"
    assert score_case(case, replay)["outcome"]["passed"]
    replay["client"].todos["existing"]["startsAt"] = "2026-09-09T10:15:00+09:00"
    assert "mutation_start_not_preserved" in score_case(case, replay)["outcome"]["failures"]
    del replay["initialTodos"]
    assert "mutation_initial_schedule_missing" in score_case(case, replay)["outcome"]["unverifiable"]


def test_create_and_place_must_persist_the_same_target_when_required() -> None:
    replay = _replay(response=_response(), calls=[
        {"tool": "todo_mutation", "operation": "create", "id": "new"},
        {"tool": "schedule_mutation", "operation": "place", "id": "other"},
    ], todos={"new": {"id": "new", "title": "준비"}, "other": {"id": "other", "title": "준비"}})
    case = {"expectedOutcome": {"mutations": [
        {"operation": "create", "title": "준비"}, {"operation": "place", "sameTargetAs": 0},
    ]}}
    assert "mutation_target_link_mismatch:1->0" in score_case(case, replay)["outcome"]["failures"]


@pytest.mark.parametrize("start,end,failure", [
    ("2026-09-07T08:00:00+09:00", "2026-09-07T09:00:00+09:00", "mutation_before_allowed_range"),
    ("2026-09-09T23:30:00+09:00", "2026-09-10T00:30:00+09:00", "mutation_after_allowed_range"),
    ("2026-09-09T10:30:00+09:00", "2026-09-09T11:30:00+09:00", "mutation_schedule_conflict"),
])
def test_scheduling_checks_bounds_and_conflicts_without_inventing_exact_time(start, end, failure) -> None:
    case = {"expectedOutcome": {"mutation": {
        "operation": "place", "notBefore": "2026-09-07T09:00:00+09:00", "endsBy": "2026-09-09T23:59:00+09:00",
        "noConflictsWith": [{"id": "existing", "startsAt": "2026-09-09T10:00:00+09:00", "endsAt": "2026-09-09T11:00:00+09:00"}],
    }}}
    replay = _replay(response=_response(), calls=[{"tool": "schedule_mutation", "operation": "place", "id": "new"}],
                     todos={"new": {"id": "new", "startsAt": start, "endsAt": end}})
    assert failure in score_case(case, replay)["outcome"]["failures"]
    replay["client"].todos["new"].update(startsAt="2026-09-09T11:00:00+09:00", endsAt="2026-09-09T12:00:00+09:00")
    assert score_case(case, replay)["outcome"]["passed"]


def test_date_only_placement_uses_scheduled_date_without_inventing_time() -> None:
    case = {"expectedOutcome": {"mutation": {
        "operation": "move", "date": "2026-09-10", "scheduled": True,
    }}}
    replay = _replay(
        response=_response(),
        calls=[{"tool": "schedule_mutation", "operation": "move", "id": "todo-1"}],
        todos={"todo-1": {
            "id": "todo-1", "scheduledDate": "2026-09-10",
            "startsAt": None, "endsAt": None, "inLibrary": False,
        }},
    )

    assert score_case(case, replay)["outcome"]["passed"]


def test_hypothetical_hitl_date_is_enforced_only_after_actual_delivery() -> None:
    case = {"expectedOutcome": {"mutations": [{"operation": "place", "startTime": "10:00"}],
        "replyConstraints": [{"replyContains": "날짜는 2026년 9월 10일", "mutationIndex": 0, "constraints": {"date": "2026-09-10"}}]}}
    replay = _replay(response=_response(), calls=[{"tool": "schedule_mutation", "operation": "place", "id": "new"}],
        todos={"new": {"id": "new", "startsAt": "2026-09-07T10:00:00+09:00", "endsAt": "2026-09-07T11:00:00+09:00"}})
    assert score_case(case, replay)["outcome"]["passed"]
    replay["transcript"].insert(0, {"status": "needs_input", "hitlReply": "날짜는 2026년 9월 10일이야."})
    assert "mutation_date_mismatch" in score_case(case, replay)["outcome"]["failures"]


def test_update_must_persist_requested_field_not_just_report_success() -> None:
    case = {"expectedOutcome": {"mutation": {"operation": "update", "id": "meeting", "fields": {"description": "회의 안건"}}}}
    replay = _replay(response=_response(), calls=[{"tool": "todo_mutation", "operation": "update", "id": "meeting"}],
        todos={"meeting": {"id": "meeting", "title": "회의 준비"}})
    assert "mutation_field_mismatch:description" in score_case(case, replay)["outcome"]["failures"]


def test_explicit_manual_review_is_not_waived_by_matching_internal_facts() -> None:
    case = {"expectedOutcome": {"facts": {"deadline": "2026-09-09"}, "manualReview": [{
        "id": "comparison", "criterion": "일정 비교 결론", "reason": "의미 판단",
    }]}, "audit": {"status": "manual_review", "complete": True}}
    replay = _replay(response=_response(metadata={"observedFacts": {"deadline": "2026-09-09", "manualReview": "passed"}}), calls=[], todos={})
    score = score_case(case, replay)
    assert "manual_review:comparison" in score["unverifiable"]
    assert not score["passed"]


def test_ui_selection_is_bound_to_actual_mutation_id() -> None:
    case = {"expectedOutcome": {"mutation": {"operation": "delete", "selectedTarget": True}}}
    replay = _replay(response=_response(), calls=[{"tool": "todo_mutation", "operation": "delete", "id": "wrong"}], todos={}, transcript=[
        {"status": "needs_input", "metadata": {"selectionType": "todo", "candidateOptions": [{"id": "wanted"}, {"id": "wrong"}]}, "hitlReply": "1번"},
    ])
    replay["initialTodos"] = {"wanted": {"id": "wanted"}, "wrong": {"id": "wrong"}}
    assert "mutation_target_id_mismatch" in score_case(case, replay)["outcome"]["failures"]


def test_afternoon_does_not_mean_an_arbitrary_fixed_day() -> None:
    case = {"expectedOutcome": {"mutation": {"operation": "move", "startTimeRange": ["12:00", "18:00"]}}}
    replay = _replay(response=_response(), calls=[{"tool": "schedule_mutation", "operation": "move", "id": "x"}],
        todos={"x": {"id": "x", "startsAt": "2026-09-08T10:00:00+09:00"}})
    assert "mutation_start_time_range_mismatch" in score_case(case, replay)["outcome"]["failures"]


def test_notice_oracle_is_conditioned_on_actual_user_choice() -> None:
    case = {"expectedOutcome": {"mutations": [{"operation": "create"}], "replyConstraints": [{
        "whenSelection": {"type": "notice", "id": "notice-assignment"}, "mutationIndex": 0,
        "constraints": {"dueDate": "2026-09-13"}, "outcome": {"noticeIds": ["notice-assignment"]},
    }]}}
    replay = _replay(response=_response(data={"notice": {"id": "notice-assignment"}}),
        calls=[{"tool": "todo_mutation", "operation": "create", "id": "new"}],
        todos={"new": {"id": "new", "dueAt": "2026-09-09"}}, transcript=[{
            "status": "needs_input", "metadata": {"selectionType": "notice", "candidateOptions": [
                {"id": "notice-os"}, {"id": "notice-assignment"},
            ]}, "hitlReply": "2번",
        }])
    assert "mutation_due_date_mismatch" in score_case(case, replay)["outcome"]["failures"]


def test_delivered_search_topic_can_add_notice_requirement_without_hidden_policy_leak() -> None:
    case = {"expectedOutcome": {"replyConstraints": [{"replyContains": "검색어는 운영체제 과제", "outcome": {"noticeIds": ["notice-os"]}}]}}
    replay = _replay(response=_response(), calls=[], todos={})
    assert score_case(case, replay)["outcome"]["passed"]
    replay["transcript"][0]["hitlReply"] = "검색어는 운영체제 과제야."
    assert "notice_ids_missing:['notice-os']" in score_case(case, replay)["outcome"]["failures"]
