from copy import deepcopy
from datetime import datetime
import json

import pytest


def test_fixture_deadline_is_due_at_not_schedule_end():
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo({
        "id": "task", "title": "과제", "dueAt": "2026-09-30T23:59:59+09:00",
        "startsAt": "2026-09-17T10:00:00+09:00",
        "endsAt": "2026-09-17T11:00:00+09:00",
    })

    assert result["dueAt"] == "2026-09-30T23:59:59+09:00"
    assert result["endsAt"] == "2026-09-17T11:00:00+09:00"
    assert result["deadlineKnown"] is True


def test_missing_deadline_does_not_use_display_or_end_time():
    from serinder_agent.v3.facts import normalize_todo

    result = normalize_todo({"id": "task", "endsAt": "2026-09-17T11:00:00+09:00"})

    assert result["dueAt"] is None
    assert result["duePrecision"] is None
    assert result["deadlineKnown"] is False
    assert result["scheduledDate"] is None


def test_store_deduplicates_normalized_values_and_keeps_changed_versions():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    original = {"id": "t1", "dueAt": "2026-09-30T14:59:59Z"}
    first = store.add("todo", original, "todos/all")
    first_snapshot = store.snapshot()
    same = store.add("todo", original | {"dueAt": "2026-09-30T23:59:59+09:00"}, "todos/all")
    changed = store.add("todo", original | {"dueAt": "2026-10-01"}, "todos/all")

    assert first == same
    assert first != changed
    assert store.resolve(first, kind="todo", field="dueAt") == "2026-09-30T23:59:59+09:00"
    assert store.resolve(changed, field="dueAt") == "2026-10-01"
    snapshot = store.snapshot()
    assert snapshot[first]["source"] == "todos/all"
    assert snapshot[first]["run_id"] == "run-1"
    assert snapshot[first]["version"] == 1
    assert snapshot[changed]["version"] == 2
    assert first in snapshot[changed]["supersedes"]
    assert snapshot[first]["created_at"] == first_snapshot[first]["created_at"]
    assert snapshot[first]["observed_at"] >= first_snapshot[first]["observed_at"]
    assert datetime.fromisoformat(snapshot[first]["observed_at"]).tzinfo is not None


def test_versions_are_scoped_to_object_and_source_not_unrelated_todos():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    a = store.add("todo", {"id": "a", "dueAt": "2026-09-30"}, "todos/all")
    b = store.add("todo", {"id": "b", "dueAt": "2026-10-01"}, "todos/all")
    assert store.snapshot()[b]["version"] == 1
    assert store.snapshot()[b]["supersedes"] == []
    assert a != store.add("todo", {"id": "a", "dueAt": "2026-09-30"}, "user")


def test_snapshot_round_trip_and_returned_values_do_not_alias_store():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    value = {"id": "notice-1", "title": "과제", "content": "2026-09-30까지 제출"}
    ref = store.add("notice", value, "academic_detail")
    value["content"] = "외부 수정"
    store.resolve(ref)["content"] = "조회값 수정"
    saved = json.loads(json.dumps(store.snapshot()))
    restored = FactStore("run-1", entries=saved)
    saved[ref]["value"]["content"] = "snapshot 수정"

    assert restored.resolve(ref, kind="notice", field="content") == "2026-09-30까지 제출"
    assert restored.add("notice", store.resolve(ref), "academic_detail") == ref
    assert store.resolve(ref, field="content") == "2026-09-30까지 제출"


def test_confirmed_user_slot_change_preserves_source_and_previous_fact():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    notice = store.add("notice", {"content": "2026-09-30까지"}, "notice:1")
    first = store.add("scalar", "2026-09-30", "user:dueDate", confirmed=True)
    second = store.add("scalar", "2026-10-01", "user:dueDate", confirmed=True)
    assert store.resolve(first) == "2026-09-30"
    assert store.resolve(second) == "2026-10-01"
    assert store.resolve(notice, field="content") == "2026-09-30까지"
    assert store.snapshot()[second]["confirmed"] is True
    assert store.add("scalar", "2026-10-01", "user:dueDate") == second
    assert store.snapshot()[second]["confirmed"] is True


def test_extract_fact_canonicalizes_registered_read_result_to_its_unique_notice():
    from serinder_agent.v3.facts import FactStore, accept_fact

    store = FactStore("run-1")
    source = "academic-detail-action"
    notice = store.add("notice", {
        "id": "notice-os",
        "title": "운영체제 과제 제출 공지",
        "content": "과제 제출 마감은 2026년 9월 9일 23시 59분입니다.",
    }, source)
    read_result = store.add("read_result", {
        "tool": "academic_detail",
        "notice": store.resolve(notice),
    }, source)

    accepted = accept_fact(
        store,
        read_result[:-1],
        "2026-09-09 23:59",
        "과제 제출 마감은 2026년 9월 9일 23시 59분입니다.",
    )

    snapshot = store.snapshot()
    assert store.resolve(accepted, kind="scalar") == "2026-09-09T23:59:00+09:00"
    assert snapshot[accepted]["source"] == notice
    assert snapshot[accepted]["evidence"] == [{
        "source_ref": notice,
        "quote": "과제 제출 마감은 2026년 9월 9일 23시 59분입니다.",
    }]

    with pytest.raises(ValueError, match="unknown reference"):
        accept_fact(
            store,
            read_result[:20],
            "2026-09-09 23:59",
            "과제 제출 마감은 2026년 9월 9일 23시 59분입니다.",
        )


@pytest.mark.parametrize("field", ["raw", "raw.id", "free_slots[0].start", "__class__", "madeUp"])
def test_resolve_rejects_arbitrary_fields_and_paths(field):
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    ref = store.add("todo", {"id": "t1", "madeUp": "not an allowed field"}, "todos")
    with pytest.raises(ValueError):
        store.resolve(ref, field=field)


def test_wrong_run_wrong_kind_missing_reference_and_foreign_snapshot_are_rejected():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    ref = store.add("todo", {"id": "t1"}, "todos")
    with pytest.raises(ValueError, match="expected notice, got todo"):
        store.resolve(ref, kind="notice")
    with pytest.raises(ValueError):
        FactStore("run-2").resolve(ref)
    with pytest.raises(ValueError):
        FactStore("run-2", entries=store.snapshot())
    with pytest.raises(ValueError):
        store.resolve("missing")


def test_restore_rejects_value_tampering_under_existing_reference():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    ref = store.add("scalar", "2026-09-30", "user")
    saved = store.snapshot()
    saved[ref]["value"] = "2026-10-01"
    with pytest.raises(ValueError):
        FactStore("run-1", saved)


@pytest.mark.parametrize("kind,value", [
    ("unsupported", "hello"), ("notice", []), ("todo", []),
    ("planner", "all"), ("slots", "any"), ("deadlines", "soon"),
    ("scalar", {"path": "raw.id"}), ("scalar", "2026-02-30"),
    ("scalar", "2026-09-30T12:00:00"), ("scalar", float("nan")),
])
def test_invalid_fact_types_do_not_become_empty_results(kind, value):
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    with pytest.raises(ValueError):
        store.add(kind, value, "source")
    assert store.snapshot() == {}


def test_planner_scope_is_preserved_separately_from_todo_candidates():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    complete_range = {"from": "2026-09-01", "to": "2026-09-30", "scheduled": [
        {"id": "class", "type": "IMPORTED_EVENT", "title": "수업"},
        {"id": "task", "type": "PERSONAL_TODO", "title": "과제"},
    ], "library": []}
    planner = store.add("planner", complete_range, "planner:all")
    candidate = store.add("todo", {"id": "task", "title": "과제"}, "todo:search")
    assert len(store.resolve(planner, field="scheduled")) == 2
    assert store.resolve(planner, field="from") == "2026-09-01"
    assert store.resolve(candidate, field="id") == "task"


@pytest.mark.parametrize("kind", ["slots", "deadlines"])
def test_empty_valid_collections_survive_serialization(kind):
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    ref = store.add(kind, [], "tool")
    restored = FactStore("run-1", json.loads(json.dumps(store.snapshot())))
    assert restored.resolve(ref, kind=kind) == []


def test_individual_slot_exposes_only_named_fields():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    ref = store.add("slot", {
        "start": "2026-09-17T10:00:00+09:00", "end": "2026-09-17T11:00:00+09:00",
        "date": "2026-09-17",
    }, "schedule")
    assert store.resolve(ref, kind="slot", field="start") == "2026-09-17T10:00:00+09:00"
    assert store.resolve(ref, field="date") == "2026-09-17"


def test_distinct_slots_from_same_read_do_not_version_each_other():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-slots")
    for hour in range(10, 20):
        store.add("slot", {
            "start": f"2026-09-17T{hour:02d}:00:00+09:00",
            "end": f"2026-09-17T{hour:02d}:30:00+09:00",
            "date": "2026-09-17",
        }, "planner-read")

    snapshot = store.snapshot()
    assert len(snapshot) == 10
    assert all(entry["version"] == 1 for entry in snapshot.values())
    assert all(entry["supersedes"] == [] for entry in snapshot.values())


def test_deadline_summary_filters_and_sorts_due_dates_in_seoul():
    from serinder_agent.v3.facts import deadline_summary

    items = [
        {"id": "later", "dueAt": "2026-09-30T23:59:59+09:00", "endsAt": "2026-09-17T11:00:00+09:00"},
        {"id": "early", "dueAt": "2026-09-29T15:00:00Z", "scheduledDate": "2026-10-05"},
        {"id": "outside", "dueAt": "2026-09-29T14:59:59Z", "scheduledDate": "2026-09-30"},
        {"id": "unknown", "endsAt": "2026-09-30T11:00:00+09:00"},
        {"id": "event", "type": "IMPORTED_EVENT", "originalStartsAt": "2026-09-30T10:00:00+09:00"},
    ]
    before = deepcopy(items)
    result = deadline_summary(items, from_date="2026-09-30", to_date="2026-09-30")
    assert [item["id"] for item in result] == ["early", "later"]
    assert items == before


def test_deadline_summary_date_precision_and_ties_are_stable():
    from serinder_agent.v3.facts import deadline_summary

    result = deadline_summary([
        {"id": "a", "dueAt": "2026-09-30"}, {"id": "b", "dueAt": "2026-09-30"},
    ])
    assert [item["id"] for item in result] == ["a", "b"]
    assert result[0]["dueAt"] == "2026-09-30"
    assert result[0]["duePrecision"] == "date"
    assert deadline_summary([]) == []


@pytest.mark.parametrize("start,end", [("bad", None), (None, "2026-02-30"), ("2026-10-01", "2026-09-01")])
def test_deadline_summary_rejects_invalid_ranges_even_if_empty(start, end):
    from serinder_agent.v3.facts import deadline_summary

    with pytest.raises(ValueError):
        deadline_summary([], from_date=start, to_date=end)


def test_select_slot_orders_instants_filters_duration_and_keeps_ties_stable():
    from serinder_agent.v3.facts import select_slot

    slots = [
        {"id": "late", "start": "2026-09-17T11:00:00+09:00", "end": "2026-09-17T12:00:00+09:00"},
        {"id": "first", "start": "2026-09-17T01:00:00Z", "end": "2026-09-17T02:00:00Z"},
        {"id": "tie", "start": "2026-09-17T10:00:00+09:00", "end": "2026-09-17T11:00:00+09:00"},
        {"id": "too-short", "start": "2026-09-17T09:00:00+09:00", "end": "2026-09-17T09:15:00+09:00", "durationMinutes": 999},
    ]
    assert select_slot(slots, duration=30)["id"] == "first"
    assert select_slot(slots, order="latest", duration=30)["id"] == "late"
    assert select_slot(slots[1:3], order="latest")["id"] == "first"
    chosen = select_slot(slots, duration=60)
    assert chosen == slots[1]
    chosen["id"] = "changed"
    assert slots[1]["id"] == "first"


@pytest.mark.parametrize("slots,kwargs", [
    ([], {}), ([], {"order": "random"}), ([], {"duration": 0}),
    ([], {"duration": -1}), ([], {"duration": True}), ([], {"duration": "30"}),
    ([{"start": "2026-09-17T10:00:00", "end": "2026-09-17T11:00:00+09:00"}], {}),
    ([{"start": "2026-09-17T11:00:00+09:00", "end": "2026-09-17T10:00:00+09:00"}], {}),
    ([{"start": "2026-09-17T10:00:00+09:00"}], {}),
    ([{"start": "2026-09-17T10:00:00+09:00", "end": "2026-09-17T10:15:00+09:00"}], {"duration": 30}),
])
def test_select_slot_rejects_invalid_or_unavailable_slots(slots, kwargs):
    from serinder_agent.v3.facts import select_slot

    with pytest.raises(ValueError):
        select_slot(slots, **kwargs)


def test_accept_fact_preserves_notice_quote_and_date_precision():
    from serinder_agent.v3.facts import FactStore, accept_fact

    store = FactStore("run-1")
    source = store.add("notice", {"id": "n1", "content": "과제는 2026년 9월 30일까지 제출하세요."}, "notice:1")
    ref = accept_fact(store, source, "2026-09-30", "2026년 9월 30일까지")
    assert store.resolve(ref, kind="scalar") == "2026-09-30"
    assert store.snapshot()[ref]["source"] == source
    assert store.snapshot()[ref]["evidence"] == [{"source_ref": source, "quote": "2026년 9월 30일까지"}]
    assert store.snapshot()[ref]["confirmed"] is False


@pytest.mark.parametrize("content,value,quote", [
    ("2026-09-30까지", "2026-09-30", "없는 근거"),
    ("2026-09-30까지", "2026-10-01", "2026-09-30까지"),
    ("2026-09-30까지", "2026-09-30T23:59:59+09:00", "2026-09-30까지"),
    ("2026-09-30 또는 2026-10-01까지", "2026-09-30", "2026-09-30 또는 2026-10-01까지"),
    ("2025년 9월 30일까지", "2026-09-30", "2025년 9월 30일까지"),
    ("2026-09-30까지", "2026-09-30", ""),
])
def test_accept_fact_rejects_absent_conflicting_or_overprecise_evidence(content, value, quote):
    from serinder_agent.v3.facts import FactStore, accept_fact

    store = FactStore("run-1")
    source = store.add("notice", {"content": content}, "notice:1")
    before = store.snapshot()
    with pytest.raises(ValueError):
        accept_fact(store, source, value, quote)
    assert store.snapshot() == before


def test_accept_fact_does_not_search_metadata_or_cross_run_sources():
    from serinder_agent.v3.facts import FactStore, accept_fact

    store = FactStore("run-1")
    source = store.add("notice", {"content": "본문", "sourceUrl": "https://example.com/2026-09-30"}, "notice:1")
    with pytest.raises(ValueError):
        accept_fact(store, source, "2026-09-30", "2026-09-30")
    with pytest.raises(ValueError):
        accept_fact(FactStore("run-2"), source, "본문", "본문")


def test_accept_fact_allows_full_iso_datetime_evidence():
    from serinder_agent.v3.facts import FactStore, accept_fact

    store = FactStore("run-1")
    source = store.add("notice", {"body": "마감: 2026-09-30T14:59:59Z"}, "notice:1")
    ref = accept_fact(store, source, "2026-09-30T23:59:59+09:00", "2026-09-30T14:59:59Z")
    assert store.resolve(ref) == "2026-09-30T23:59:59+09:00"


def test_snapshot_rejects_non_json_raw_provenance():
    from serinder_agent.v3.facts import FactStore

    with pytest.raises(ValueError):
        FactStore("run-1").add("todo", {"id": "t1", "raw": {"data": {1, 2}}}, "todos")


def test_restored_equivalent_wire_spelling_resolves_canonical_value():
    from serinder_agent.v3.facts import FactStore

    store = FactStore("run-1")
    ref = store.add("scalar", "2026-09-30T14:59:59Z", "user")
    saved = store.snapshot()
    saved[ref]["value"] = "2026-09-30T14:59:59Z"
    assert FactStore("run-1", saved).resolve(ref) == "2026-09-30T23:59:59+09:00"


def test_slot_duration_larger_than_datetime_range_is_unsatisfiable():
    from serinder_agent.v3.facts import select_slot

    with pytest.raises(ValueError):
        select_slot([{"start": "2026-09-17T10:00:00+09:00", "end": "2026-09-17T11:00:00+09:00"}], duration=1e100)


def test_planner_does_not_admit_invalid_datetimes_in_schedule_items():
    from serinder_agent.v3.facts import FactStore

    with pytest.raises(ValueError):
        FactStore("run-1").add("planner", {"scheduled": [{"id": "class", "startsAt": "garbage"}]}, "planner")
