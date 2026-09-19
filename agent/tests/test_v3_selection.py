from serinder_agent.v3.selection import candidate_match, project_candidate


def test_todo_candidate_exposes_public_fields_that_distinguish_duplicate_titles():
    candidate = project_candidate({
        'id': 'private-id', 'type': 'PERSONAL_TODO', 'title': '과제 복습',
        'courseName': '운영체제', 'scheduledDate': '2026-09-09',
        'startsAt': '2026-09-09T10:00:00+09:00',
        'endsAt': '2026-09-09T11:00:00+09:00', 'completed': False,
        'inLibrary': False,
    }, 2)

    assert candidate == {
        'choice': 2, 'title': '과제 복습', 'courseName': '운영체제',
        'scheduledDate': '2026-09-09',
        'startsAt': '2026-09-09T10:00+09:00',
        'endsAt': '2026-09-09T11:00+09:00',
        'completed': False, 'inLibrary': False, 'location': '시간표',
    }
    assert 'id' not in candidate


def test_candidate_match_uses_course_aliases_and_public_schedule_context():
    candidate = {
        'choice': 1, 'title': '과제 복습', 'courseName': '운영체제',
        'scheduledDate': '2026-09-09', 'location': '시간표',
    }
    assert candidate_match(candidate, {
        'id': 'todo-1', 'title': '과제 복습', 'subject': '운영체제',
        'scheduledDate': '2026-09-09', 'inLibrary': False,
    })
    assert not candidate_match(candidate, {
        'id': 'todo-2', 'title': '과제 복습', 'subject': '운영체제',
        'scheduledDate': None, 'inLibrary': True,
    })


def test_candidate_temporal_fields_match_the_precision_and_timezone_visible_in_ui():
    candidate = project_candidate({
        'title': '과제 복습', 'startsAt': '2026-09-09T01:00:10Z',
        'endsAt': '2026-09-09T01:30:20Z',
    }, 1)

    assert candidate['scheduledDate'] == '2026-09-09'
    assert candidate['startsAt'] == '2026-09-09T10:00+09:00'
    assert candidate['endsAt'] == '2026-09-09T10:30+09:00'
    assert candidate_match(candidate, {
        'title': '과제 복습', 'startsAt': '2026-09-09T10:00:59+09:00',
        'endsAt': '2026-09-09T10:30:01+09:00',
    })
