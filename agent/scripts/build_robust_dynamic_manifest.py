#!/usr/bin/env python3
"""기존 Dynamic Challenge 질문에 결과 중심 oracle을 붙인다.

기존 manifest는 고정 경로(requiredSteps)만 보관했기 때문에, 이번 Robust
실험에서는 같은 60개 질문을 유지하면서 실제 fixture에서 기대하는 공지·Todo
상태와 허용 경로를 별도 manifest로 만든다.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any


AGENT_DIR = Path(__file__).resolve().parents[1]
SOURCE_CASES = AGENT_DIR / "evaluations" / "dynamic-challenge-60-cases.json"
SOURCE_HITL = AGENT_DIR / "evaluations" / "dynamic-challenge-60-hitl-replies.json"
TARGET_CASES = AGENT_DIR / "evaluations" / "robust-dynamic-challenge-60-cases.json"
TARGET_HITL = AGENT_DIR / "evaluations" / "robust-dynamic-challenge-60-hitl-replies.json"

ALL_NOTICES = [
    "notice-svp",
    "notice-enroll",
    "notice-scholarship",
    "notice-os",
    "notice-capstone",
    "notice-makeup",
    "notice-online",
    "notice-midterm",
    "notice-assignment",
]
WEEK_TODOS = ["todo-os", "todo-review", "todo-review-2", "todo-meeting"]
UNPLACED_TODOS = ["todo-review", "todo-review-2"]


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_outcome(*, notices=None, planner=None, contains=None, mutations=None, no_mutation=False):
    result: dict[str, Any] = {"status": "completed"}
    if notices is not None:
        result["noticeIds"] = notices
    if planner is not None:
        result["plannerIds"] = planner
    if contains:
        result["contains"] = contains
    if mutations:
        result["mutations"] = mutations
    if no_mutation:
        result["noMutation"] = True
    return result


def _mutation(operation: str, **fields: Any) -> dict[str, Any]:
    return {"operation": operation, **fields}


def _outcome(case_id: str) -> dict[str, Any]:
    """각 질문의 최종 사실을 fixture 기준으로 정의한다."""

    if case_id == "DC01":
        return _read_outcome(notices=["notice-svp"], contains=["2026년 9월 30일"], mutations=[_mutation("create", titleContains="폭력예방교육", dueDate="2026-09-30")])
    if case_id == "DC02":
        return _read_outcome(notices=["notice-os"], contains=["2026년 9월 9일"], mutations=[_mutation("create", titleContains="운영체제 과제 복습", dueDate="2026-09-09"), _mutation("place", startsAt="2026-09-10T14:00")])
    if case_id == "DC03":
        return _read_outcome(notices=["notice-scholarship"], planner=WEEK_TODOS, contains=["2026년 9월 12일"], mutations=[_mutation("create", titleContains="국가장학금", dueDate="2026-09-12")])
    if case_id == "DC04":
        return _read_outcome(notices=["notice-capstone"], contains=["2026년 9월 18일", "2026년 9월 16일"], mutations=[_mutation("create", titleContains="발표 준비"), _mutation("place", startsAt="2026-09-10T14:00")])
    if case_id == "DC05":
        return _read_outcome(notices=["notice-enroll"], planner=WEEK_TODOS, contains=["2026년 9월 1일부터 9월 4일까지"], mutations=[_mutation("create", titleContains="수강신청 확인", dueDate="2026-09-11")])
    if case_id == "DC06":
        return _read_outcome(notices=["notice-makeup"], contains=["2026년 9월 8일", "오후 6시"], mutations=[_mutation("create", titleContains="참석"), _mutation("place", startsAt="2026-09-09T15:00")])
    if case_id == "DC07":
        return _read_outcome(notices=["notice-os", "notice-assignment"], planner=WEEK_TODOS, mutations=[_mutation("create", titleContains="과제 준비", dueDate="2026-09-09"), _mutation("place", startsAt="2026-09-10T14:00")])
    if case_id == "DC08":
        return _read_outcome(notices=["notice-online"], planner=WEEK_TODOS, contains=["2026년 9월 25일"], mutations=[_mutation("create", titleContains="온라인 강의 이수", dueDate="2026-09-25")])
    if case_id == "DC09":
        return _read_outcome(notices=["notice-midterm"], contains=["2026년 10월 20일", "오전 10시"], mutations=[_mutation("create", titleContains="중간고사", dueDate="2026-10-19")])
    if case_id == "DC10":
        return _read_outcome(notices=ALL_NOTICES, mutations=[_mutation("create", titleContains="준비")])

    if case_id == "DC11":
        return _read_outcome(notices=ALL_NOTICES)
    if case_id == "DC12":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS)
    if case_id == "DC13":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS)
    if case_id == "DC14":
        return _read_outcome(notices=["notice-enroll"])
    if case_id == "DC15":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS)
    if case_id == "DC16":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS)
    if case_id == "DC17":
        return _read_outcome(notices=["notice-svp"], planner=UNPLACED_TODOS, contains=["2026년 9월 30일"])
    if case_id == "DC18":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS)
    if case_id == "DC19":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS)
    if case_id == "DC20":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS)

    if case_id == "DC21":
        return _read_outcome(mutations=[_mutation("place", id="todo-review", startsAt="2026-09-09T14:00", duration=60)])
    if case_id == "DC22":
        return _read_outcome(mutations=[_mutation("move", id="todo-os", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC23":
        return _read_outcome(mutations=[_mutation("move", id="todo-os", startsAt="2026-09-14T09:00", duration=60)])
    if case_id == "DC24":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS, mutations=[_mutation("place", id="todo-os", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC25":
        return _read_outcome(mutations=[_mutation("move", id="todo-meeting", startsAt="2026-09-11T16:00", duration=60)])
    if case_id == "DC26":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("resize", id="todo-review-scheduled", duration=30)])
    if case_id == "DC27":
        return _read_outcome(mutations=[_mutation("move", id="todo-next-week", startsAt="2026-09-18T14:00", duration=60)])
    if case_id == "DC28":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS, mutations=[_mutation("place", id="todo-review", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC29":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("move", id="todo-review", startsAt="2026-09-11T16:00", duration=60)])
    if case_id == "DC30":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("resize", id="todo-os", duration=30)])

    if case_id == "DC31":
        return _read_outcome(mutations=[_mutation("delete", id="todo-review")])
    if case_id == "DC32":
        return _read_outcome(mutations=[_mutation("update", id="todo-os", title="운체 제출 준비")])
    if case_id == "DC33":
        return _read_outcome(mutations=[_mutation("update", id="todo-meeting")])
    if case_id == "DC34":
        return _read_outcome(mutations=[_mutation("delete", id="todo-os")])
    if case_id == "DC35":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("delete", id="todo-os")])
    if case_id == "DC36":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS, mutations=[_mutation("delete")])
    if case_id == "DC37":
        return _read_outcome(mutations=[_mutation("update", id="todo-review", title="복습 제출"), _mutation("move", id="todo-review", startsAt="2026-09-11T14:00", duration=60)])
    if case_id == "DC38":
        return _read_outcome(mutations=[_mutation("update", id="todo-os")])
    if case_id == "DC39":
        return _read_outcome(notices=["notice-os"], mutations=[_mutation("update", id="todo-os", title="공지 복습 준비")])
    if case_id == "DC40":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("delete", id="todo-meeting")])

    if case_id == "DC41":
        return _read_outcome(notices=["notice-os", "notice-assignment"], mutations=[_mutation("create", titleContains="과제 제출 준비", dueDate="2026-09-09")])
    if case_id == "DC42":
        return _read_outcome(mutations=[_mutation("move", id="todo-os", startsAt="2026-09-14T14:00", duration=60)])
    if case_id == "DC43":
        return _read_outcome(notices=["notice-svp"], contains=["2026년 9월 30일"], mutations=[_mutation("update", id="todo-svp", title="폭력예방교육 이수")])
    if case_id == "DC44":
        return _read_outcome(mutations=[_mutation("place", id="todo-review", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC45":
        return _read_outcome(notices=["notice-enroll"], mutations=[_mutation("delete", id="todo-enroll")])
    if case_id == "DC46":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS, mutations=[_mutation("resize", id="todo-os", duration=30)])
    if case_id == "DC47":
        return _read_outcome(mutations=[_mutation("move", id="todo-review", startsAt="2026-09-14T14:00", duration=60)])
    if case_id == "DC48":
        return _read_outcome(notices=["notice-os"], planner=WEEK_TODOS, mutations=[_mutation("update", id="todo-os", title="운영체제 제출 준비")])
    if case_id == "DC49":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("place", id="todo-review", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC50":
        return _read_outcome(notices=["notice-os"], mutations=[_mutation("delete")])

    if case_id == "DC51":
        return _read_outcome(mutations=[_mutation("create", title="회의 준비", dueDate="2026-09-10"), _mutation("place", startsAt="2026-09-10T10:00", duration=60)])
    if case_id == "DC52":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("create", titleContains="복습", dueDate="2026-09-09"), _mutation("place", startsAt="2026-09-09T14:00", duration=60)])
    if case_id == "DC53":
        return _read_outcome(notices=["notice-os"], contains=["2026년 9월 9일"], mutations=[_mutation("create", titleContains="운영체제 과제 복습", dueDate="2026-09-09"), _mutation("place", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC54":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS, mutations=[_mutation("create", titleContains="준비", dueDate="2026-09-11"), _mutation("place", startsAt="2026-09-11T14:00", duration=60)])
    if case_id == "DC55":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("create", titleContains="팀플", dueDate="2026-09-10"), _mutation("place", startsAt="2026-09-10T14:00", duration=90)])
    if case_id == "DC56":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS, mutations=[_mutation("delete")])
    if case_id == "DC57":
        return _read_outcome(mutations=[_mutation("update", id="todo-os", title="운체 제출 준비"), _mutation("move", id="todo-os", startsAt="2026-09-11T14:00", duration=60)])
    if case_id == "DC58":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("create", titleContains="발표 준비", dueDate="2026-09-10"), _mutation("place", startsAt="2026-09-10T14:00", duration=60)])
    if case_id == "DC59":
        return _read_outcome(planner=WEEK_TODOS, mutations=[_mutation("create", dueDate="2026-09-11"), _mutation("place", startsAt="2026-09-11T14:00", duration=60)])
    if case_id == "DC60":
        return _read_outcome(notices=ALL_NOTICES, planner=WEEK_TODOS, mutations=[_mutation("create", titleContains="준비", dueDate="2026-09-11"), _mutation("place", startsAt="2026-09-11T14:00", duration=60)])
    raise KeyError(case_id)


def main() -> None:
    source = _read(SOURCE_CASES)
    cases: list[dict[str, Any]] = []
    for original in source:
        case = copy.deepcopy(original)
        case["expectedOutcome"] = _outcome(str(case["id"]))
        case["acceptableRoutes"] = [copy.deepcopy(case.get("requiredSteps") or [])]
        cases.append(case)
    if len(cases) != 60 or len({case["id"] for case in cases}) != 60:
        raise ValueError("robust manifest must contain 60 unique cases")
    TARGET_CASES.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    hitl = _read(SOURCE_HITL)
    # Extra robust fixture에 중복 제목 Todo가 있으므로 scheduled resize만 2번을
    # 선택하고, 명시적 과목·공지 Todo는 자연어 단서를 직접 선택하게 한다.
    hitl["DC26"] = {"selection": {"todo": "2번"}, "fields": hitl.get("DC26", {}).get("fields", [])}
    hitl["DC43"] = {"selection": {"todo": "폭력예방교육 이수"}, "fields": hitl.get("DC43", {}).get("fields", [])}
    hitl["DC45"] = {"selection": {"todo": "수강신청 확인"}, "fields": hitl.get("DC45", {}).get("fields", [])}
    hitl["DC27"] = {"selection": {"todo": "다음 주 과제"}, "fields": hitl.get("DC27", {}).get("fields", [])}
    TARGET_HITL.write_text(json.dumps(hitl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"cases={len(cases)} -> {TARGET_CASES}")
    print(f"hitl={len(hitl) - 1} overrides/defaults -> {TARGET_HITL}")


if __name__ == "__main__":
    main()
