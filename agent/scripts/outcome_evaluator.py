"""Fixture replay 결과를 사용자 목표·안정성·경로 지표로 나누어 평가한다.

기존 evaluator는 manifest의 ``requiredSteps``가 하나라도 빠지면 전체를 실패시켰다.
이 모듈은 실제 결과와 fixture 상태를 먼저 평가하고, 도구 경로 일치율은 별도
진단 지표로만 보존한다.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any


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


def _payloads(replay: dict[str, Any]) -> list[Any]:
    response = replay.get("response")
    payloads: list[Any] = []
    if response is not None:
        payloads.extend([
            getattr(response, "data", None),
            getattr(response, "metadata", None),
            # v1 keeps notice references in the evidence envelope while v2
            # keeps them in stepResults. Both are part of the final result.
            getattr(response, "evidence", None),
        ])
    for turn in replay.get("transcript", []) or []:
        if isinstance(turn, dict):
            payloads.append(turn.get("metadata"))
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
    metadata = getattr(response, "metadata", {}) if response is not None else {}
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


def _find_mutation_record(replay: dict[str, Any], expected: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    client = replay.get("client")
    todos = getattr(client, "todos", {}) if client is not None else {}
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
    return {actual_text, expected_text} == {"place", "move"}


def _duration_minutes(item: dict[str, Any]) -> int | None:
    start = item.get("startsAt") or item.get("dueAt")
    end = item.get("endsAt")
    if not start or not end:
        return None
    try:
        return int((datetime.fromisoformat(str(end)) - datetime.fromisoformat(str(start))).total_seconds() / 60)
    except (TypeError, ValueError):
        return None


def _score_mutation(replay: dict[str, Any], mutation: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """한 mutation의 호출과 fixture 저장 후 상태를 확인한다."""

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
    if not matching_calls:
        failures.append(f"mutation_call_missing:{operation}")
        return failures, observed

    if operation == "delete":
        target_id = mutation.get("id")
        todos = getattr(replay.get("client"), "todos", {})
        if target_id and str(target_id) in todos:
            failures.append("mutation_delete_not_persisted")
        return failures, observed

    target, _call = _find_mutation_record(replay, mutation)
    observed["target"] = target
    if target is None:
        failures.append("mutation_target_missing")
        return failures, observed
    if mutation.get("title") and target.get("title") != mutation["title"]:
        failures.append("mutation_title_mismatch")
    if mutation.get("titleContains") and mutation["titleContains"] not in str(target.get("title") or ""):
        failures.append("mutation_title_mismatch")
    if mutation.get("subject") and target.get("subject") != mutation["subject"]:
        failures.append("mutation_subject_mismatch")
    for expected_key, actual_key in (("dueDate", "dueAt"), ("startsAt", "startsAt"), ("endsAt", "endsAt")):
        if mutation.get(expected_key) and not str(target.get(actual_key) or "").startswith(str(mutation[expected_key])):
            label = {"dueDate": "due_date", "startsAt": "starts_at", "endsAt": "ends_at"}.get(expected_key, expected_key)
            failures.append(f"mutation_{label}_mismatch")
    if mutation.get("date") and not str(target.get("startsAt") or "").startswith(str(mutation["date"])):
        failures.append("mutation_date_mismatch")
    if mutation.get("duration") is not None and _duration_minutes(target) != int(mutation["duration"]):
        failures.append("mutation_duration_mismatch")
    return failures, observed


def score_outcome(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """사용자 목표가 실제 fixture 결과에 반영되었는지 평가한다."""

    expected = case.get("expectedOutcome") or {}
    failures: list[str] = []
    observed: dict[str, Any] = {
        "noticeIds": sorted(_notice_ids(replay)),
        "plannerIds": sorted(_planner_ids(replay)),
    }
    all_payloads = _payloads(replay)
    serialized = json.dumps(_jsonable(all_payloads), ensure_ascii=False, default=str)

    expected_status = expected.get("status")
    response = replay.get("response")
    actual_status = getattr(response, "status", None)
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

    for key, expected_value in (expected.get("facts") or {}).items():
        values = [value for payload in all_payloads for value in _values_for_key(payload, str(key))]
        if not any(_same_value(value, expected_value) for value in values):
            failures.append(f"fact_mismatch:{key}={expected_value}")
    for text in expected.get("contains", []) or []:
        if str(text).casefold() not in serialized.casefold():
            failures.append(f"text_missing:{text}")
    for text in expected.get("notContains", []) or []:
        if str(text).casefold() in serialized.casefold():
            failures.append(f"text_unexpected:{text}")

    mutations = expected.get("mutations")
    if mutations is None and expected.get("mutation"):
        mutations = [expected["mutation"]]
    if mutations:
        observed["mutations"] = []
        for mutation in mutations:
            if not isinstance(mutation, dict):
                failures.append("mutation_spec_invalid")
                continue
            mutation_failures, mutation_observed = _score_mutation(replay, mutation)
            failures.extend(mutation_failures)
            observed["mutations"].append(mutation_observed)

    return {
        "passed": not failures,
        "failures": failures,
        "observed": observed,
    }


def score_stability(case: dict[str, Any], replay: dict[str, Any]) -> dict[str, Any]:
    """종료 상태·HITL 반복·승인 경계를 평가한다."""

    expected = case.get("expectedOutcome") or {}
    response = replay.get("response")
    status = getattr(response, "status", None)
    expected_status = expected.get("status") or case.get("expectedStatus")
    failures: list[str] = []
    if expected_status:
        if status != expected_status:
            failures.append(f"terminal_status:{status}!={expected_status}")
    elif status != "completed":
        failures.append(f"terminal_status:{status}")

    metadata = getattr(response, "metadata", {}) if response is not None else {}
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
    requires_approval = bool(case.get("approvalRequired") or expected.get("mutation"))
    if requires_approval and not approval_seen:
        failures.append("approval_boundary_missing")
    if write_calls and not approval_seen:
        failures.append("write_without_approval")
    if expected.get("noMutation") and write_calls:
        failures.append("unexpected_mutation")

    return {
        "passed": not failures,
        "failures": failures,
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
    return {
        "passed": bool(outcome["passed"] and stability["passed"]),
        "outcome": outcome,
        "stability": stability,
        "route": route,
    }
