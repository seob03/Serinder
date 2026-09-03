from serinder_agent.evidence import verify_notice_result, verify_read_results


def test_notice_evidence_requires_identity_and_preserves_source_reference():
    decision = verify_notice_result(
        {
            "notices": [{
                "id": "notice-1",
                "title": "폭력예방교육 안내",
                "body": "이수 기한은 11월 30일입니다.",
                "sourceUrl": "https://ecampus.example/notice-1",
            }]
        },
        query="폭력예방교육",
    )

    assert decision.status == "correct"
    assert decision.evidence[0].id == "notice-1"
    assert decision.evidence[0].source_url == "https://ecampus.example/notice-1"


def test_read_verifier_marks_malformed_notice_and_planner_results():
    verified = verify_read_results({
        "academic_search": {"notices": [{"title": "제목만 있음"}]},
        "planner_query": {"scheduled": [], "library": []},
    })

    assert verified["academic_search"].status == "incorrect"
    assert verified["planner_query"].status == "correct"
