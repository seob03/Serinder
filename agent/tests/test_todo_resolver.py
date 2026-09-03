from serinder_agent.todo_resolver import clean_target_query, rank_todo_candidates


def test_clean_target_query_removes_markers_commands_counts_and_punctuation():
    assert clean_target_query("Todo 운영체제 과제 한 개 삭제해줘.") == "운영체제 과제"
    assert clean_target_query("운영체제 과제 제목을 복습으로 바꿔줘") == "운영체제 과제"


def test_rank_todo_candidates_keeps_similar_titles_and_excludes_unrelated_items():
    items = [
        {
            "id": "todo-1",
            "title": "운영체제 과제1",
            "courseName": "운영체제",
            "scheduledDate": "2026-09-10",
            "inLibrary": True,
        },
        {
            "id": "todo-2",
            "title": "운영체제 과제2",
            "courseName": "운영체제",
            "scheduledDate": "2026-09-11",
            "inLibrary": False,
        },
        {
            "id": "todo-3",
            "title": "운체 과제",
            "courseName": "운영체제",
            "scheduledDate": "2026-09-12",
            "inLibrary": True,
        },
        {
            "id": "todo-4",
            "title": "수학 과제",
            "courseName": "수학",
            "scheduledDate": "2026-09-10",
            "inLibrary": True,
        },
    ]

    result = rank_todo_candidates(items, "운영체제 과제", top_k=5)

    assert [item["id"] for item in result["candidates"]] == ["todo-1", "todo-2", "todo-3"]
    assert result["candidates"][0]["matchType"] in {"exact", "title"}
    assert result["candidates"][0]["choice"] == 1


def test_rank_todo_candidates_strips_vague_count_word_and_returns_display_fields():
    result = rank_todo_candidates(
        [
            {
                "id": "todo-1",
                "title": "운영체제 과제1",
                "courseName": "운영체제",
                "scheduledDate": "2026-09-10",
                "inLibrary": True,
            }
        ],
        "운영체제 과제 하나",
    )

    candidate = result["candidates"][0]
    assert candidate["id"] == "todo-1"
    assert candidate["title"] == "운영체제 과제1"
    assert candidate["location"] == "보관함"
