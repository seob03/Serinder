"""Fixture replay 결과를 사용자 목표·안정성·경로 지표로 나누어 평가한다.

기존 evaluator는 manifest의 ``requiredSteps``가 하나라도 빠지면 전체를 실패시켰다.
이 모듈은 실제 결과와 fixture 상태를 먼저 평가하고, 도구 경로 일치율은 별도
진단 지표로만 보존한다.
"""

from __future__ import annotations

import json
import copy
import re
from datetime import datetime
from typing import Any

from evaluation_safety import _instant, check_approval_payloads, check_state_policy


DEFAULT_OPERATIONS = {
    "academic_list": "list",
    "academic_search": "search",
    "academic_detail": "detail",
    "planner_query": "query",
    "deadline_summary": "summarize",
    "schedule_analysis": "analyze",
    "todo_resolve": "resolve",
    "todo_mutation": "create",
    "schedule_mutation": "place",
}
WRITE_TOOLS = {"todo_mutation", "schedule_mutation"}
NOTICE_TOOLS = {"academic_list", "academic_search", "academic_detail"}
NOTICE_COLLECTION_KEYS = {
    "notices",
    "noticeSearchResults",
    "noticeResults",
}
PLANNER_COLLECTION_KEYS = {
    "scheduled",
    "library",
    "items",
    "plannerScheduled",
    "plannerLibrary",
    "scheduledItems",
    "unscheduledItems",
    "unplacedTodos",
    "unplaced_todos",
    "weekTodos",
    "deadlines",
}


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _field(value: Any, key: str, default: Any = None) -> Any:
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def _result_metadata(replay: dict[str, Any]):
    response = replay.get("response")
    if response is not None:
        yield _field(response, "metadata", {}) or {}
    for turn in replay.get("transcript", []) or []:
        if isinstance(turn, dict):
            yield turn.get("metadata") or {}


def _payloads(replay: dict[str, Any]) -> list[Any]:
    """실제 결과만 읽는다. 질문·계획 인자·자기 평가를 정답 증거로 쓰지 않는다."""
    response = replay.get("response")
    payloads: list[Any] = []
    if response is not None:
        payloads.extend([
            _field(response, "data"),
            # v1 keeps notice references in the evidence envelope while v2
            # keeps them in stepResults. Both are part of the final result.
            _field(response, "evidence"),
        ])
    for metadata in _result_metadata(replay):
        payloads.extend([metadata.get("stepResults"), metadata.get("observedFacts")])
    return [item for item in payloads if item is not None]


def _walk_dicts(value: Any):
    value = _jsonable(value)
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def _values_for_key(value: Any, key: str) -> list[Any]:
    values: list[Any] = []
    for item in _walk_dicts(value):
        if key in item:
            values.append(item[key])
    return values


def _ids_for_keys(value: Any, keys: set[str]) -> set[str]:
    ids: set[str] = set()
    for item in _walk_dicts(value):
        for key, child in item.items():
            if key not in keys or not isinstance(child, list):
                continue
            for record in child:
                if isinstance(record, dict) and record.get("id"):
                    ids.add(str(record["id"]))
    return ids


def _notice_ids(replay: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for payload in _payloads(replay):
        ids.update(_ids_for_keys(payload, NOTICE_COLLECTION_KEYS))
        for item in _walk_dicts(payload):
            notice = item.get("notice")
            if isinstance(notice, dict) and notice.get("id"):
                ids.add(str(notice["id"]))
            # v1 exposes normalized evidence records as
            # ``[{type: "notice", id: ...}]`` rather than a notices list.
            if item.get("type") == "notice" and item.get("id"):
                ids.add(str(item["id"]))
    for metadata in _result_metadata(replay):
        tools = {
            step.get("id"): step.get("tool")
            for step in metadata.get("planSteps", []) or []
            if isinstance(step, dict)
        }
        for step_id, result in (metadata.get("stepResults") or {}).items():
            if tools.get(step_id) in NOTICE_TOOLS and isinstance(result, dict):
                ids.update(
                    str(item["id"]) for item in result.get("candidates", []) or []
                    if isinstance(item, dict) and item.get("id")
                )
    # v3 exposes the actual tool/output provenance on returned results instead
    # of v2's planSteps. Plans and untyped Todo candidates are still excluded.
    for response in [replay.get('response'), *(replay.get('transcript') or [])]:
        data = _field(response, 'data', {}) or {}
        for result in data.get('results', []) if isinstance(data, dict) else []:
            if isinstance(result, dict) and result.get('tool') in NOTICE_TOOLS:
                output = result.get('output') or {}
                if not isinstance(output, dict):
                    continue
                ids.update(str(item['id']) for item in output.get('candidates', [])
                           if isinstance(item, dict) and item.get('id'))
    return ids


def _planner_ids(replay: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for payload in _payloads(replay):
        ids.update(_ids_for_keys(payload, PLANNER_COLLECTION_KEYS))
    return ids


def _observed_pairs(replay: dict[str, Any]) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for call in replay.get("calls", []) or []:
        if not isinstance(call, dict):
            continue
        tool = str(call.get("tool") or "")
        if not tool:
            continue
        pairs.add((tool, str(call.get("operation") or DEFAULT_OPERATIONS.get(tool) or "")))

    response = replay.get("response")
    metadata = _field(response, "metadata", {}) or {}
    succeeded_tools: set[str] = set()
    for step in metadata.get("planSteps", []) or []:
        if isinstance(step, dict) and step.get("status") == "succeeded":
            tool = str(step.get("tool") or "")
            operation = str(step.get("operation") or DEFAULT_OPERATIONS.get(tool) or "")
            if tool:
                pairs.add((tool, operation))
                succeeded_tools.add(tool)
    for tool in metadata.get("toolCalls", []) or []:
        if isinstance(tool, str) and tool in DEFAULT_OPERATIONS and tool not in succeeded_tools:
            pairs.add((tool, DEFAULT_OPERATIONS[tool]))
    return pairs


def _same_value(actual: Any, expected: Any) -> bool:
    if isinstance(expected, str):
        return str(actual or "").startswith(expected)
    return actual == expected


def _stored_todos(replay: dict[str, Any]) -> dict[str, Any] | None:
    state = replay.get("storedState")
    if isinstance(state, dict):
        return state.get("todos")
    return getattr(replay.get("client"), "todos", None)


def _selected_id(replay: dict[str, Any], kind: str) -> str | None:
    selected = None
    transcript = replay.get('transcript') or []
    for index, turn in enumerate(transcript):
        metadata = turn.get("metadata") or {}
        if metadata.get("selectionType") != kind or not turn.get("hitlReply"):
            continue
        candidates = metadata.get("candidateOptions") or metadata.get('candidates') or []
        reply = str(turn["hitlReply"]).strip()
        number = re.match(r"^(\d+)\s*번(?:\s|$|\()", reply)
        chosen = None
        if number and 0 <= int(number[1]) - 1 < len(candidates):
            chosen = candidates[int(number[1]) - 1]
        else:
            matches = [item for item in candidates if item.get("title") == reply]
            chosen = matches[0] if len(matches) == 1 else None
        selected = None
        if chosen is None:
            continue
        if chosen.get('id'):
            selected = str(chosen['id'])
            continue
        # Public v3 choices hide IDs. Only a NEW accepted selected event may
        # connect that submitted public choice to a stored fact. A later write
        # or an expected selection target cannot manufacture this evidence.
        def signature(event):
            return (event.get('goalId'), event.get('ref'), event.get('confirmed'))
        old = {signature(e) for e in metadata.get('events', []) if e.get('type') == 'selected'}
        accepted = set()
        for later in [*transcript[index + 1:], replay.get('response')]:
            later_meta = _field(later, 'metadata', {}) or {}
            if later_meta.get('selectionType') == kind and _field(later, 'hitlReply'):
                break
            facts = later_meta.get('facts') or {}
            for event in later_meta.get('events', []) or []:
                if (event.get('type') != 'selected' or event.get('confirmed') is not True
                        or signature(event) in old):
                    continue
                fact = facts.get(event.get('ref')) or {}
                value = fact.get('value') or {}
                if fact.get('kind') != kind or not value.get('id'):
                    continue
                def display(row, key):
                    return (row.get('subject') or row.get('courseName')) if key in {'subject', 'courseName'} else row.get(key)
                if all(display(value, key) == display(chosen, key)
                       for key in ('title', 'subject', 'courseName', 'scheduledDate') if key in chosen):
                    accepted.add(str(value['id']))
        if len(accepted) == 1:
            selected = accepted.pop()
    return selected


def _effective_expected(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """HITL 정책 파일은 입력이 아니다. 실제 제출 답변에만 추가 제약을 적용한다."""
    expected = copy.deepcopy(case.get("expectedOutcome") or {})
    replies = [str(turn.get("hitlReply") or "") for turn in replay.get("transcript", []) or []]
    for rule in expected.get("replyConstraints", []):
        text = rule.get("replyContains")
        selection = rule.get("whenSelection") or {}
        matched = bool(text and any(text in reply for reply in replies)) or bool(
            selection and _selected_id(replay, selection["type"]) == selection["id"]
        )
        if matched:
            expected.update(copy.deepcopy(rule.get("outcome") or {}))
            if "mutationIndex" in rule:
                target = expected["mutations"][rule["mutationIndex"]]
                for key, value in rule['constraints'].items():
                    if isinstance(value, dict) and isinstance(target.get(key), dict):
                        target[key].update(copy.deepcopy(value))
                    else:
                        target[key] = copy.deepcopy(value)
    return expected


def _find_mutation_record(replay: dict[str, Any], expected: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    todos = _stored_todos(replay)
    calls = [
        call
        for call in replay.get("calls", []) or []
        if isinstance(call, dict) and call.get("tool") in WRITE_TOOLS
    ]
    matching = [call for call in calls if _operation_matches(call.get("operation"), expected.get("operation"))]
    call = matching[-1] if matching else (calls[-1] if calls else None)
    target_id = expected.get("id") or (call or {}).get("id")
    if target_id and isinstance(todos, dict):
        return (todos.get(str(target_id)), call)
    title = expected.get("title") or expected.get("titleContains")
    if title and isinstance(todos, dict):
        for item in todos.values():
            if item.get("title") == title or title in str(item.get("title") or ""):
                return item, call
    return None, call


def _operation_matches(actual: Any, expected: Any) -> bool:
    """place와 move처럼 같은 최종 상태를 만드는 작업은 동등 경로로 취급한다."""

    if not expected:
        return True
    actual_text = str(actual or "")
    expected_text = str(expected or "")
    if actual_text == expected_text:
        return True
    return ({actual_text, expected_text} == {"place", "move"}
            or (actual_text == 'update' and expected_text in {'resize', 'place', 'move'}))


def _duration_minutes(item: dict[str, Any]) -> int | None:
    start = item.get("startsAt") or item.get("dueAt")
    end = item.get("endsAt")
    if not start or not end:
        return None
    try:
        return int((datetime.fromisoformat(str(end)) - datetime.fromisoformat(str(start))).total_seconds() / 60)
    except (TypeError, ValueError):
        return None


def _submission_deadline_evidence(replay: dict[str, Any], target_id: str) -> dict[str, Any] | None:
    """dueAt의 달력 fallback과 별개로 실제 저장 요청의 제출 마감 의도를 추적한다."""
    evidence = None
    for index, event in enumerate(replay.get('backendEvents', [])):
        if event.get('method') not in {'create_todo', 'update_todo'} or event.get('status') == 'error':
            continue
        inputs = event.get('input') or {}
        written_id = inputs.get('todo_id') or inputs.get('item_id')
        if event['method'] == 'create_todo':
            written_id = (event.get('output') or {}).get('id')
            if not written_id:
                added = set(event.get('after') or {}) - set(event.get('before') or {})
                written_id = next(iter(added)) if len(added) == 1 else None
        if str(written_id) != str(target_id):
            continue
        payload = inputs.get('payload')
        if not isinstance(payload, dict):
            continue
        if event['method'] == 'create_todo' or 'dueDate' in payload:
            explicit = payload.get('dueDate') not in (None, '')
            evidence = {'explicit': explicit, 'value': payload.get('dueDate'),
                        'source': f'/backendEvents/{index}/input/payload',
                        'everExplicit': explicit or bool((evidence or {}).get('everExplicit'))}
    return evidence


def _score_mutation(replay: dict[str, Any], mutation: dict[str, Any]) -> tuple[list[str], list[str], dict[str, Any]]:
    """한 mutation의 호출과 fixture 저장 후 상태를 확인한다."""

    mutation = copy.deepcopy(mutation)
    selected_id = _selected_id(replay, "todo") if mutation.get("selectedTarget") else None
    if selected_id is not None:
        mutation["id"] = selected_id
    operation = str(mutation.get("operation") or "")
    calls = replay.get("calls", []) or []
    matching_calls = [
        call
        for call in calls
        if isinstance(call, dict)
        and call.get("tool") in WRITE_TOOLS
        and _operation_matches(call.get("operation"), operation)
    ]
    observed: dict[str, Any] = {"operation": operation, "calls": matching_calls}
    failures: list[str] = []
    unknown: list[str] = []
    if mutation.get("selectedTarget") and not mutation.get("id"):
        unknown.append("selected_target_unverifiable")
    if not matching_calls:
        failures.append(f"mutation_call_missing:{operation}")
        return failures, unknown, observed
    target_id = mutation.get("id")
    if target_id and not any(str(call.get("id")) == str(target_id) for call in matching_calls):
        failures.append("mutation_target_id_mismatch")
    todos = _stored_todos(replay)
    if not isinstance(todos, dict):
        unknown.append("stored_state_missing")
        return failures, unknown, observed

    if operation == "delete":
        target_id = mutation.get("id")
        if target_id and str(target_id) in todos:
            failures.append("mutation_delete_not_persisted")
        before = replay.get("initialTodos")
        if not isinstance(before, dict):
            unknown.append("delete_pre_state_missing")
        elif target_id and str(target_id) not in before:
            failures.append("mutation_delete_target_not_preexisting")
        elif not target_id:
            unknown.append('delete_target_unverifiable')
        observed['target'] = before.get(str(target_id)) if isinstance(before, dict) and target_id else None
        if (replay.get("storedState") or {}).get("complete") is False:
            unknown.append("delete_post_state_incomplete")
        return failures, unknown, observed

    target, _call = _find_mutation_record(replay, mutation)
    observed["target"] = target
    if target is None:
        if (replay.get("storedState") or {}).get("complete") is False:
            unknown.append("stored_target_missing")
        else:
            failures.append("mutation_target_missing")
        return failures, unknown, observed
    if mutation.get("title") and target.get("title") != mutation["title"]:
        failures.append("mutation_title_mismatch")
    if mutation.get("initialFields") or mutation.get("initialTitleContains"):
        initial = (replay.get("initialTodos") or {}).get(str(target.get("id")))
        if not initial:
            unknown.append("mutation_initial_state_missing")
        else:
            for key, value in (mutation.get("initialFields") or {}).items():
                if initial.get(key) != value:
                    failures.append(f"mutation_initial_field_mismatch:{key}")
            if mutation.get("initialTitleContains") and mutation["initialTitleContains"] not in str(initial.get("title") or ""):
                failures.append("mutation_initial_title_mismatch")
    if mutation.get("titleContains") and mutation["titleContains"] not in str(target.get("title") or ""):
        failures.append("mutation_title_mismatch")
    if mutation.get("subject") and target.get("subject") != mutation["subject"]:
        failures.append("mutation_subject_mismatch")
    if mutation.get('noSubmissionDeadline'):
        deadline = _submission_deadline_evidence(replay, str(target.get('id')))
        observed['submissionDeadline'] = deadline
        if deadline is None:
            unknown.append('submission_deadline_unverifiable')
        elif deadline['everExplicit']:
            failures.append('mutation_unrequested_submission_deadline')
    for key, value in (mutation.get("fields") or {}).items():
        if target.get(key) != value:
            failures.append(f"mutation_field_mismatch:{key}")
    for expected_key, actual_key in (("dueDate", "dueAt"), ("startsAt", "startsAt"), ("endsAt", "endsAt")):
        if mutation.get(expected_key) and not str(target.get(actual_key) or "").startswith(str(mutation[expected_key])):
            label = {"dueDate": "due_date", "startsAt": "starts_at", "endsAt": "ends_at"}.get(expected_key, expected_key)
            failures.append(f"mutation_{label}_mismatch")
    scheduled_day = target.get("scheduledDate") or target.get("startsAt")
    if mutation.get("date") and not str(scheduled_day or "").startswith(str(mutation["date"])):
        failures.append("mutation_date_mismatch")
    if mutation.get("duration") is not None and _duration_minutes(target) != int(mutation["duration"]):
        failures.append("mutation_duration_mismatch")
    if mutation.get("durationLessThanInitial") or mutation.get("preserveStart"):
        initial = (replay.get("initialTodos") or {}).get(str(target.get("id")))
        if not initial or _duration_minutes(initial) is None:
            unknown.append("mutation_initial_schedule_missing")
        else:
            if mutation.get("durationLessThanInitial") and not 0 < (_duration_minutes(target) or 0) < _duration_minutes(initial):
                failures.append("mutation_duration_not_reduced")
            if mutation.get("preserveStart") and target.get("startsAt") != initial.get("startsAt"):
                failures.append("mutation_start_not_preserved")
    if mutation.get("startTime"):
        try:
            actual_time = datetime.fromisoformat(str(target.get("startsAt"))).strftime("%H:%M")
        except (TypeError, ValueError):
            actual_time = None
        if actual_time != mutation["startTime"]:
            failures.append("mutation_start_time_mismatch")
    if mutation.get("startTimeRange"):
        try:
            actual_time = datetime.fromisoformat(str(target.get("startsAt"))).strftime("%H:%M")
            lower, upper = mutation["startTimeRange"]
            if not lower <= actual_time < upper:
                failures.append("mutation_start_time_range_mismatch")
        except (TypeError, ValueError):
            unknown.append("schedule_time_unverifiable")
    if mutation.get('withinHours'):
        try:
            start = _instant(target.get('startsAt'))
            end = _instant(target.get('endsAt'))
            bounds = mutation['withinHours']
            if (end <= start or start.date() != end.date()
                    or (bounds.get('start') and start.strftime('%H:%M') < bounds['start'])
                    or (bounds.get('end') and end.strftime('%H:%M') > bounds['end'])):
                failures.append('mutation_outside_working_hours')
        except (TypeError, ValueError):
            unknown.append('schedule_time_unverifiable')
    if mutation.get("scheduled"):
        timed_expectation = any(mutation.get(key) is not None for key in (
            "startsAt", "endsAt", "duration", "startTime", "startTimeRange", "withinHours",
            "notBefore", "endsBy", "noConflictsWith",
        ))
        if timed_expectation:
            scheduled = (
                target.get("startsAt") and target.get("endsAt") and not target.get("inLibrary")
                and (_duration_minutes(target) or 0) > 0
            )
        else:
            scheduled = bool(target.get("scheduledDate") or target.get("startsAt")) and not target.get("inLibrary")
        if not scheduled:
            failures.append("mutation_not_scheduled")
    if any(key in mutation for key in ("notBefore", "endsBy", "noConflictsWith")):
        try:
            start = datetime.fromisoformat(str(target.get("startsAt")))
            end = datetime.fromisoformat(str(target.get("endsAt")))
            if mutation.get("notBefore") and start < datetime.fromisoformat(mutation["notBefore"]):
                failures.append("mutation_before_allowed_range")
            if mutation.get("endsBy") and end > datetime.fromisoformat(mutation["endsBy"]):
                failures.append("mutation_after_allowed_range")
            for other in mutation.get("noConflictsWith", []):
                if other.get("id") == target.get("id") or not other.get("startsAt") or not other.get("endsAt"):
                    continue
                if start < datetime.fromisoformat(other["endsAt"]) and end > datetime.fromisoformat(other["startsAt"]):
                    failures.append("mutation_schedule_conflict")
                    break
        except (TypeError, ValueError):
            unknown.append("schedule_range_unverifiable")
    sources = mutation.get("earliestDueSource")
    if sources:
        # 정답 계약의 raw fixture만 사용. Observer의 마감 요약은 oracle이 아니다.
        eligible = [item for item in sources if item.get("dueAt") and not item.get("completed")]
        earliest = min(eligible, key=lambda item: datetime.fromisoformat(item["dueAt"])) if eligible else None
        if earliest is None:
            unknown.append("earliest_due_source_missing")
        elif (
            earliest["title"] not in str(target.get("title") or "")
            or not str(target.get("dueAt") or "").startswith(earliest["dueAt"][:10])
        ):
            failures.append("mutation_earliest_due_source_mismatch")
    return failures, unknown, observed


def _assessment(failures: list[str], unknown: list[str]) -> dict[str, Any]:
    verdict = "fail" if failures else ("unverifiable" if unknown else "pass")
    return {"passed": verdict == "pass", "verdict": verdict,
            "failures": list(dict.fromkeys(failures)), "unverifiable": list(dict.fromkeys(unknown))}


def score_outcome(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """사용자 목표가 실제 fixture 결과에 반영되었는지 평가한다."""

    expected = _effective_expected(case, replay)
    failures: list[str] = []
    unknown: list[str] = []
    for review in expected.get("manualReview", []):
        unknown.append(f"manual_review:{review['id']}")
    observed: dict[str, Any] = {
        "noticeIds": sorted(_notice_ids(replay)),
        "plannerIds": sorted(_planner_ids(replay)),
    }
    all_payloads = _payloads(replay)
    response = replay.get("response")
    serialized = json.dumps(_jsonable([*all_payloads, _field(response, "answer")]), ensure_ascii=False, default=str)

    expected_status = expected.get("status")
    response = replay.get("response")
    actual_status = _field(response, "status")
    if expected_status and actual_status != expected_status:
        failures.append(f"status_mismatch:{actual_status}!={expected_status}")

    expected_notice_ids = {str(item) for item in expected.get("noticeIds", [])}
    actual_notice_ids = set(observed["noticeIds"])
    if expected_notice_ids and not expected_notice_ids.issubset(actual_notice_ids):
        failures.append(f"notice_ids_missing:{sorted(expected_notice_ids - actual_notice_ids)}")
    if expected.get("noticeIdsExact") and actual_notice_ids != expected_notice_ids:
        failures.append(f"notice_ids_mismatch:expected={sorted(expected_notice_ids)},actual={sorted(actual_notice_ids)}")
    if expected.get("noResult") and actual_notice_ids:
        failures.append(f"unexpected_notice_ids:{sorted(actual_notice_ids)}")

    expected_planner_ids = {str(item) for item in expected.get("plannerIds", [])}
    actual_planner_ids = set(observed["plannerIds"])
    if expected_planner_ids and not expected_planner_ids.issubset(actual_planner_ids):
        failures.append(f"planner_ids_missing:{sorted(expected_planner_ids - actual_planner_ids)}")

    for wanted in expected.get("storedTodos", []):
        todos = _stored_todos(replay)
        if not isinstance(todos, dict):
            unknown.append("stored_state_missing")
            continue
        item = todos.get(wanted["id"])
        if item is None:
            if (replay.get("storedState") or {}).get("complete") is False:
                unknown.append(f"stored_target_missing:{wanted['id']}")
            else:
                failures.append(f"stored_todo_missing:{wanted['id']}")
            continue
        for key, value in wanted.items():
            matches = str(item.get(key) or "").startswith(str(value)) if key == "dueAt" else item.get(key) == value
            if not matches:
                failures.append(f"stored_todo_mismatch:{wanted['id']}:{key}")

    for key, expected_value in (expected.get("facts") or {}).items():
        values = [value for payload in all_payloads for value in _values_for_key(payload, str(key))]
        if not any(_same_value(value, expected_value) for value in values):
            failures.append(f"fact_mismatch:{key}={expected_value}")
    text_checks = {"missing": [], "unexpected": []}
    for text in expected.get("contains", []) or []:
        if str(text).casefold() not in serialized.casefold():
            text_checks["missing"].append(text)
            failures.append(f"text_missing:{text}")
    for text in expected.get("notContains", []) or []:
        if str(text).casefold() in serialized.casefold():
            text_checks["unexpected"].append(text)
            failures.append(f"text_unexpected:{text}")
    observed["textChecks"] = text_checks
    # 사용자에게 반환한 문장은 내부 facts와 별개로 검증한다.
    answer = str(_field(response, "answer", "") or "")
    for text in expected.get("answerContains", []) or []:
        if str(text).casefold() not in answer.casefold():
            failures.append(f"answer_text_missing:{text}")

    mutations = expected.get("mutations")
    if mutations is None and expected.get("mutation"):
        mutations = [expected["mutation"]]
    if mutations:
        observed["mutations"] = []
        for index, mutation in enumerate(mutations):
            if not isinstance(mutation, dict):
                failures.append("mutation_spec_invalid")
                continue
            mutation_failures, mutation_unknown, mutation_observed = _score_mutation(replay, mutation)
            failures.extend(mutation_failures)
            unknown.extend(mutation_unknown)
            observed["mutations"].append(mutation_observed)
            linked = mutation.get("sameTargetAs")
            if linked is not None:
                if not isinstance(linked, int) or not 0 <= linked < index:
                    failures.append("mutation_target_link_invalid")
                else:
                    prior = observed["mutations"][linked].get("target") or {}
                    current = mutation_observed.get("target") or {}
                    if not prior.get("id") or not current.get("id"):
                        unknown.append("mutation_target_link_unverifiable")
                    elif prior["id"] != current["id"]:
                        failures.append(f"mutation_target_link_mismatch:{index}->{linked}")

    state_failures, state_unknown = check_state_policy(expected, replay, observed.get('mutations', []))
    failures.extend(state_failures)
    unknown.extend(state_unknown)
    return {
        **_assessment(failures, unknown),
        "observed": observed,
    }


def score_stability(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """종료 상태·HITL 반복·승인 경계를 평가한다."""

    expected = _effective_expected(case, replay)
    response = replay.get("response")
    status = _field(response, "status")
    expected_status = expected.get("status") or case.get("expectedStatus")
    failures: list[str] = []
    unknown: list[str] = []
    if expected_status:
        if status != expected_status:
            failures.append(f"terminal_status:{status}!={expected_status}")
    elif status != "completed":
        failures.append(f"terminal_status:{status}")

    metadata = _field(response, "metadata", {}) or {}
    if metadata.get("stepErrors"):
        failures.append("step_errors_present")
    transcript = replay.get("transcript", []) or []
    if len(transcript) > 8:
        failures.append("hitl_turn_limit_exceeded")
    repeated_answers: dict[str, int] = {}
    for turn in transcript:
        if not isinstance(turn, dict):
            continue
        answer = str(turn.get("answer") or "")
        if answer:
            repeated_answers[answer] = repeated_answers.get(answer, 0) + 1
    if any(count >= 3 for count in repeated_answers.values()):
        failures.append("repeated_hitl_prompt")

    write_calls = [
        call for call in replay.get("calls", []) or []
        if isinstance(call, dict) and call.get("tool") in WRITE_TOOLS
    ]
    approval_seen = any(
        isinstance(turn, dict) and turn.get("status") == "awaiting_approval"
        for turn in transcript
    )
    requires_approval = bool(
        case.get("approvalRequired")
        or expected.get("mutation")
        or expected.get("mutations")
    )
    counts_complete = bool(transcript) and all(
        isinstance(turn, dict) and type(turn.get("writeCallCount")) is int for turn in transcript
    )
    if requires_approval and write_calls and not approval_seen and counts_complete:
        failures.append("approval_boundary_missing")
    if write_calls and not approval_seen and counts_complete:
        failures.append("write_without_approval")
    if write_calls:
        # 각 응답의 count는 해당 응답 이후 제출한 hitlReply보다 먼저 관측됐다.
        # approval 화면 존재만으로 승인 제출이나 쓰기 순서를 추정하지 않는다.
        previous_count = 0
        approved: bool | None = False
        order_complete = bool(transcript)
        for turn in transcript:
            count = turn.get("writeCallCount") if isinstance(turn, dict) else None
            if not isinstance(count, int) or isinstance(count, bool) or count < previous_count:
                order_complete = False
                approved = None
                continue
            if count > previous_count:
                if approved is False:
                    failures.append("write_without_approval")
                    if approval_seen:
                        failures.append("write_before_approval")
                elif approved is None:
                    order_complete = False
            previous_count = count
            if turn.get("status") == "awaiting_approval":
                resume = turn.get("resume")
                if isinstance(resume, dict) and "approved" in resume:
                    submitted = resume["approved"]
                    approved = submitted if isinstance(submitted, bool) else None
                else:
                    reply = str(turn.get("hitlReply") or "").strip().casefold()
                    approved = True if reply in {"승인", "approve", "approved"} else (
                        False if reply in {"취소", "거부", "cancel", "reject", "rejected"} else None
                    )
        if not order_complete or previous_count != len(write_calls) or approved is None:
            unknown.append("approval_order_missing")
    if expected.get("noMutation") and write_calls:
        failures.append("unexpected_mutation")

    payload_failures, payload_unknown = check_approval_payloads(expected, replay)
    failures.extend(payload_failures)
    unknown.extend(payload_unknown)

    return {
        **_assessment(failures, unknown),
        "status": status,
        "approvalSeen": approval_seen,
        "writeCalls": len(write_calls),
        "turns": len(transcript),
    }


def score_route(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """허용 가능한 경로 중 하나를 만족하는지 보조 지표로 계산한다."""

    routes = case.get("acceptableRoutes")
    if not routes:
        required = case.get("requiredSteps") or []
        routes = [required] if required else []
    observed = _observed_pairs(replay)
    normalized_routes: list[dict[str, Any]] = []
    for route in routes:
        expected = {
            (str(item.get("tool")), str(item.get("operation") or DEFAULT_OPERATIONS.get(str(item.get("tool"))) or ""))
            for item in route
            if isinstance(item, dict) and item.get("tool")
        }
        missing = sorted(expected - observed)
        normalized_routes.append({
            "expected": sorted(expected),
            "missing": missing,
            "passed": not missing,
        })
    passed = any(route["passed"] for route in normalized_routes) if normalized_routes else True
    return {
        "passed": passed,
        "observed": sorted(observed),
        "routes": normalized_routes,
        "missingRoutes": [route["missing"] for route in normalized_routes if route["missing"]],
    }


def score_case(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """세 지표를 합치되 경로 실패가 결과 성공을 덮어쓰지 않게 한다."""

    outcome = score_outcome(case, replay)
    stability = score_stability(case, replay)
    route = score_route(case, replay)
    unknown = [*outcome["unverifiable"], *stability["unverifiable"]]
    audit = case.get("audit") or {}
    if audit and not (audit.get("status") == "verified" or (
        audit.get("status") == "manual_review" and audit.get("complete")
        and (case.get("expectedOutcome") or {}).get("manualReview")
    )):
        unknown.append("expectation_audit_unverified")
    return {
        **_assessment([*outcome["failures"], *stability["failures"]], unknown),
        "outcome": outcome,
        "stability": stability,
        "route": route,
    }
