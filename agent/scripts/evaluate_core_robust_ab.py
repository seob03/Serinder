#!/usr/bin/env python3
"""Run the CORE-60/ROBUST-60 A/B router experiment.

The experiment compares the same LLM router with its one-pass repair disabled
(A) and enabled (B). A deterministic fallback run is included as a reference,
but it is not part of the A/B delta. No backend or mutation tool is called.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
SCRIPTS_DIR = AGENT_DIR / "scripts"
for path in (SRC_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from evaluate_router_quality import (  # noqa: E402
    _check_case,
    _json_value,
    _plan_case,
    _repeatability,
    _summary,
)
from serinder_agent.config import Settings  # noqa: E402
from serinder_agent.models import AgentIntent, ToolOperation  # noqa: E402
from serinder_agent.router import create_question_router  # noqa: E402
from serinder_agent.router_eval import (  # noqa: E402
    REFERENCE_NOW_ISO,
    REPRESENTATIVE_QUERIES,
    RouterEvalCase,
    _case,
)
from serinder_agent.router_impl import fallback_intent_plan  # noqa: E402
from serinder_agent import router_impl  # noqa: E402


# The existing 30-case set is the core regression suite. Two runs make CORE-60.
CORE_CASES = REPRESENTATIVE_QUERIES


# ROBUST-60 uses the same contract format but deliberately varies wording,
# compound requests, aliases, relative dates, and mutation boundaries.
ROBUST_CASES: tuple[RouterEvalCase, ...] = (
    _case("R01", "robust-composite", "이번 주 공지랑 일정, 아직 배치하지 않은 할 일을 한 번에 보여줘", AgentIntent.COMPOSITE_READ, ("academic_list", "planner_query"), required=("from", "to"), values=(("unplacedOnly", True),), forbidden=(("todoQuery", ("공지", "시간표", "미배치", "이번 주")),)),
    _case("R02", "robust-analysis", "이번주 시간표에서 겹치는 일정과 비는 시간 모두 알려줘", AgentIntent.SCHEDULE_ANALYSIS, ("planner_query", "schedule_analysis"), required=("from", "to")),
    _case("R03", "robust-filter", "9월 2일에서 9월 8일까지 운영체제 관련 일정만 보여줘", AgentIntent.PLANNER_LIST, ("planner_query",), required=("from", "to", "todoQuery"), values=(("todoQuery", "운영체제"),)),
    _case("R04", "robust-filter", "이번 주에 아직 안 배치한 Todo만 확인해 줘", AgentIntent.PLANNER_LIST, ("planner_query",), required=("from", "to"), values=(("unplacedOnly", True),)),
    _case("R05", "robust-composite", "다음 주 공지 최신 목록과 시간표를 같이 보여줘", AgentIntent.COMPOSITE_READ, ("academic_list", "planner_query"), required=("from", "to")),
    _case("R06", "robust-deadline", "마감이 가까운 순서로 이번 주 할 일 정리해줘", AgentIntent.DEADLINE_SUMMARY, ("planner_query", "deadline_summary"), required=("from", "to")),
    _case("R07", "robust-composite", "오늘 공지와 오늘 일정만 보여줘", AgentIntent.COMPOSITE_READ, ("academic_list", "planner_query"), required=("from", "to")),
    _case("R08", "robust-notice-detail", "수강신청 공지에서 신청 기간을 자세히 알려줘", AgentIntent.NOTICE_DETAIL, ("academic_search", "academic_detail"), required=("query",), values=(("query", "수강신청"),), order=("academic_search", "academic_detail")),
    _case("R09", "robust-notice-search", "장학금 관련 공지 내용을 요약해줘", AgentIntent.NOTICE_SEARCH, ("academic_search",), required=("query",), values=(("query", "장학금"),)),
    _case("R10", "robust-notice-detail", "성폭력 예방교육 공지 원문에서 이수 방법 찾아줘", AgentIntent.NOTICE_DETAIL, ("academic_search", "academic_detail"), required=("query",), values=(("query", "성폭력 예방교육"),), order=("academic_search", "academic_detail")),
    _case("R11", "robust-notice-detail", "공지 하나 자세히 읽어줘", AgentIntent.NOTICE_DETAIL, ("academic_search", "academic_detail"), crag_status="clarify", crag_missing=("query",)),
    _case("R12", "robust-notice-detail", "최근 공지 중 수강신청 글 하나의 본문을 보여줘", AgentIntent.NOTICE_DETAIL, ("academic_search", "academic_detail"), required=("query",), values=(("query", "수강신청"),), order=("academic_search", "academic_detail")),
    _case("R13", "robust-create", "모레 오전 8시에 자료구조 복습을 90분 일정으로 추가해줘", AgentIntent.TODO_CREATE, ("todo_mutation", "schedule_mutation"), required=("title", "date", "start", "duration"), operation=ToolOperation.CREATE, values=(("title", "자료구조 복습"), ("date", "2026-09-09"), ("start", "2026-09-09T08:00:00+09:00"), ("duration", 90))),
    _case("R14", "robust-create", "다음 주 화요일 오후 3시에 팀플 회의를 45분 등록해줘", AgentIntent.TODO_CREATE, ("todo_mutation", "schedule_mutation"), required=("title", "date", "start", "duration"), operation=ToolOperation.CREATE, values=(("title", "팀플 회의"), ("date", "2026-09-15"), ("start", "2026-09-15T15:00:00+09:00"), ("duration", 45))),
    _case("R15", "robust-create", "9월 20일 오전 11시에 운영체제 중간고사 준비를 120분 넣어줘", AgentIntent.TODO_CREATE, ("todo_mutation", "schedule_mutation"), required=("title", "date", "start", "duration"), operation=ToolOperation.CREATE, values=(("title", "운영체제 중간고사 준비"), ("date", "2026-09-20"), ("start", "2026-09-20T11:00:00+09:00"), ("duration", 120))),
    _case("R16", "robust-create", "이번 주 금요일 저녁 7시에 발표 자료 정리 30분 추가해줘", AgentIntent.TODO_CREATE, ("todo_mutation", "schedule_mutation"), required=("title", "date", "start", "duration"), operation=ToolOperation.CREATE, values=(("title", "발표 자료 정리"), ("date", "2026-09-11"), ("start", "2026-09-11T19:00:00+09:00"), ("duration", 30))),
    _case("R17", "robust-update", "과제 복습 Todo 제목을 복습 제출로 바꿔줘", AgentIntent.TODO_UPDATE, ("todo_resolve", "todo_mutation"), required=("targetQuery",), operation=ToolOperation.UPDATE, values=(("targetQuery", "과제 복습"),)),
    _case("R18", "robust-update", "운영체제 과제 색상을 파란색으로 수정해줘", AgentIntent.TODO_UPDATE, ("todo_resolve", "todo_mutation"), required=("targetQuery",), operation=ToolOperation.UPDATE, values=(("targetQuery", "운영체제 과제"),)),
    _case("R19", "robust-delete", "지난주 만든 회의 준비 Todo 삭제해줘", AgentIntent.TODO_DELETE, ("todo_resolve", "todo_mutation"), required=("targetQuery",), operation=ToolOperation.DELETE, values=(("targetQuery", "회의 준비"),)),
    _case("R20", "robust-delete", "완료된 과제 복습 항목 지워줘", AgentIntent.TODO_DELETE, ("todo_resolve", "todo_mutation"), required=("targetQuery",), operation=ToolOperation.DELETE, values=(("targetQuery", "완료된 과제 복습"),)),
    _case("R21", "robust-move", "운영체제 과제를 다음 주 월요일 오전 9시로 옮겨줘", AgentIntent.SCHEDULE_MUTATION, ("todo_resolve", "schedule_mutation"), required=("targetQuery", "date", "start"), operation=ToolOperation.MOVE, values=(("targetQuery", "운영체제 과제"), ("date", "2026-09-14"), ("start", "2026-09-14T09:00:00+09:00"))),
    _case("R22", "robust-move", "회의 준비를 이번 주 목요일 오후 4시로 이동해줘", AgentIntent.SCHEDULE_MUTATION, ("todo_resolve", "schedule_mutation"), required=("targetQuery", "date", "start"), operation=ToolOperation.MOVE, values=(("targetQuery", "회의 준비"), ("date", "2026-09-10"), ("start", "2026-09-10T16:00:00+09:00"))),
    _case("R23", "robust-resize", "과제 복습 일정 45분으로 늘려줘", AgentIntent.SCHEDULE_MUTATION, ("todo_resolve", "schedule_mutation"), required=("targetQuery", "duration"), operation=ToolOperation.RESIZE, values=(("targetQuery", "과제 복습"), ("duration", 45))),
    _case("R24", "robust-resize", "자료구조 복습 시간을 30분으로 줄여줘", AgentIntent.SCHEDULE_MUTATION, ("todo_resolve", "schedule_mutation"), required=("targetQuery", "duration"), operation=ToolOperation.RESIZE, values=(("targetQuery", "자료구조 복습"), ("duration", 30))),
    _case("R25", "robust-filter", "이번 주 시간표에서 운영체제 관련 일정만 보여줘", AgentIntent.PLANNER_LIST, ("planner_query",), required=("from", "to", "todoQuery"), values=(("todoQuery", "운영체제"),)),
    _case("R26", "robust-composite", "이번 주 공지와 시간표에서 운영체제 관련 항목을 확인해줘", AgentIntent.COMPOSITE_READ, ("academic_list", "planner_query"), required=("from", "to"), values=(("todoQuery", "운영체제"),)),
    _case("R27", "robust-analysis", "내일 일정이 겹치는지 확인하고 비는 시간도 계산해줘", AgentIntent.SCHEDULE_ANALYSIS, ("planner_query", "schedule_analysis"), required=("from", "to")),
    _case("R28", "robust-deadline", "9월 1일부터 9월 14일까지 마감 순서로 과제만 정리해줘", AgentIntent.DEADLINE_SUMMARY, ("planner_query", "deadline_summary"), required=("from", "to", "todoQuery"), values=(("todoQuery", "과제"),)),
    _case("R29", "robust-deadline", "이번 달 마감 일정만 가까운 순서로 보여줘", AgentIntent.DEADLINE_SUMMARY, ("planner_query", "deadline_summary"), required=("from", "to")),
    _case("R30", "robust-composite", "eCampus 공지와 이번 주 미배치 할 일을 한 번에 확인해줘", AgentIntent.COMPOSITE_READ, ("academic_list", "planner_query"), required=("from", "to"), values=(("unplacedOnly", True),)),
)


@contextmanager
def _repair_mode(enabled: bool) -> Iterator[None]:
    """A/B variants differ only in whether the existing repair call is enabled."""

    original = router_impl._needs_route_repair
    if not enabled:
        router_impl._needs_route_repair = lambda plan, question=None: False
    try:
        yield
    finally:
        router_impl._needs_route_repair = original


async def _run_suite_variant(
    suite: str,
    cases: tuple[RouterEvalCase, ...],
    variant: str,
    *,
    repeats: int,
    now: datetime,
    settings: Settings,
) -> list[dict[str, Any]]:
    """Run one suite/variant cell and return serializable case results."""

    if variant == "fallback-reference":
        router = None
        mode = "fallback"
        context = _repair_mode(True)
    else:
        router = create_question_router(settings)
        mode = variant
        context = _repair_mode(variant == "B-repair")

    results: list[dict[str, Any]] = []
    with context:
        for run in range(1, repeats + 1):
            for case in cases:
                result = await _plan_case(router, case, now=now, run=run, mode=mode)
                payload = _json_value(asdict(result))
                payload["suite"] = suite
                payload["variant"] = variant
                results.append(payload)
    return results


def _cell_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize one suite/variant cell without discarding failure diagnostics."""

    total = len(results)
    failures = [item for item in results if not item["success"]]
    failure_counts = Counter(
        failure.split(":", 1)[0]
        for item in failures
        for failure in item.get("failures", [])
    )
    return {
        "total": total,
        "success": sum(bool(item["success"]) for item in results),
        "successRate": round(sum(bool(item["success"]) for item in results) / total * 100, 1) if total else 0,
        "routeRate": round(sum(bool(item["route_ok"]) for item in results) / total * 100, 1) if total else 0,
        "fieldsRate": round(sum(bool(item["fields_ok"]) for item in results) / total * 100, 1) if total else 0,
        "cragRate": round(sum(bool(item["crag_ok"]) for item in results) / total * 100, 1) if total else 0,
        "failureKinds": dict(failure_counts),
        "failedCases": [
            {"caseId": item["case_id"], "run": item["run"], "failures": item["failures"]}
            for item in failures
        ],
    }


def _render_report(
    *,
    generated_at: str,
    reference_now: str,
    summaries: dict[str, dict[str, Any]],
    results: list[dict[str, Any]],
    repeats: int,
) -> str:
    lines = [
        "# CORE-60 / ROBUST-60 A/B 라우터 평가",
        "",
        f"- 생성 시각: `{generated_at}`",
        f"- 기준 시각: `{reference_now}`",
        f"- 반복: 각 스위트 30개 케이스 × {repeats}회 = 60회",
        "- A안: LLM 첫 계획만 사용(실행 전 repair 비활성)",
        "- B안: 현재 LLM 계획 + 조건부 1회 repair + Tool-CRAG 검증",
        "- fallback-reference: A/B 비교가 아닌 로컬 fallback 참고선",
        "- 실제 Java 백엔드·변경 도구는 호출하지 않음",
        "",
        "## 셀별 결과",
        "",
        "| 스위트 | 변형 | 성공 | 전체 | 성공률 | 라우팅 | 필드 | CRAG |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key, summary in summaries.items():
        suite, variant = key.split("/", 1)
        lines.append(
            f"| {suite} | {variant} | {summary['success']} | {summary['total']} | {summary['successRate']}% | {summary['routeRate']}% | {summary['fieldsRate']}% | {summary['cragRate']}% |"
        )

    lines.extend(["", "## A/B 효과", "", "| 스위트 | A안 | B안 | 변화 | 해석 |", "|---|---:|---:|---:|---|"])
    for suite in ("CORE-60", "ROBUST-60"):
        a = summaries[f"{suite}/A-first-pass"]["success"]
        b = summaries[f"{suite}/B-repair"]["success"]
        total = summaries[f"{suite}/A-first-pass"]["total"]
        delta = b - a
        points = (b - a) / total * 100 if total else 0
        interpretation = "repair 효과 확인" if delta > 0 else "기본 회귀 유지" if delta == 0 else "repair 후퇴 확인"
        lines.append(f"| {suite} | {a}/{total} | {b}/{total} | {delta:+d}회 ({points:+.1f}%p) | {interpretation} |")

    lines.extend(["", "## 실패 유형", ""])
    for key, summary in summaries.items():
        if not summary["failureKinds"]:
            continue
        lines.append(f"### {key}")
        for failure, count in sorted(summary["failureKinds"].items(), key=lambda item: (-item[1], item[0])):
            lines.append(f"- `{failure}`: {count}회")

    lines.extend(["", "## 실패 케이스 상세", "", "| 스위트/변형 | 케이스 | 실행 | 실패 원인 |", "|---|---|---:|---|"])
    for item in results:
        if item["success"]:
            continue
        lines.append(
            f"| {item['suite']}/{item['variant']} | {item['case_id']} | {item['run']} | {'; '.join(item['failures'])} |"
        )
    lines.extend([
        "",
        "## 해석상의 주의",
        "",
        "- 이 실험의 B안은 별도 LLM Judge가 아니라 현재 구현된 조건부 route repair를 켠 변형입니다. Judge Agent 자체의 효과를 측정하려면 별도 judge 모델·루브릭을 추가한 후 같은 CORE/ROBUST 세트를 재실행해야 합니다.",
        "- CORE-60은 기존 30개 회귀 케이스를 2회 반복한 세트라 기존 기능 회귀와 repair의 부작용을 확인합니다.",
        "- ROBUST-60은 표현 변형·복합 조회·상대 날짜·공지 의존성·mutation 경계를 의도적으로 섞은 별도 30개 케이스를 2회 반복한 세트입니다.",
        "- 성공률은 라우터 계획·날짜 정규화·Tool-CRAG 선택 strict 지표이며 실제 백엔드 저장 성공률이 아닙니다.",
    ])
    return "\n".join(lines) + "\n"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--reference-now", default=REFERENCE_NOW_ISO)
    parser.add_argument("--json-out", type=Path, default=AGENT_DIR / "evaluations/core-robust-ab-results.json")
    parser.add_argument("--markdown-out", type=Path, default=AGENT_DIR / "evaluations/core-robust-ab-report.md")
    return parser.parse_args()


async def _main() -> int:
    args = _parse_args()
    if args.repeat < 1:
        raise SystemExit("--repeat must be >= 1")
    now = datetime.fromisoformat(args.reference_now)
    settings = Settings()
    if not settings.openai_api_key:
        raise SystemExit("CORE/ROBUST A/B 실험에는 OPENAI_API_KEY가 필요합니다.")

    suites = {"CORE-60": CORE_CASES, "ROBUST-60": ROBUST_CASES}
    variants = ("A-first-pass", "B-repair", "fallback-reference")
    all_results: list[dict[str, Any]] = []
    for suite, cases in suites.items():
        for variant in variants:
            all_results.extend(
                await _run_suite_variant(
                    suite,
                    cases,
                    variant,
                    repeats=args.repeat,
                    now=now,
                    settings=settings,
                )
            )

    summaries = {
        f"{suite}/{variant}": _cell_summary(
            [item for item in all_results if item["suite"] == suite and item["variant"] == variant]
        )
        for suite in suites
        for variant in variants
    }
    generated_at = datetime.now().astimezone().isoformat()
    payload = {
        "generatedAt": generated_at,
        "referenceNow": args.reference_now,
        "suites": {name: len(cases) for name, cases in suites.items()},
        "repeat": args.repeat,
        "variants": {
            "A-first-pass": "LLM first plan with route repair disabled",
            "B-repair": "LLM first plan with conditional one-pass repair enabled",
            "fallback-reference": "deterministic fallback reference, not part of A/B",
        },
        "summaries": summaries,
        "results": all_results,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.write_text(
        _render_report(
            generated_at=generated_at,
            reference_now=args.reference_now,
            summaries=summaries,
            results=all_results,
            repeats=args.repeat,
        )
    )

    print(f"suites=CORE-60,ROBUST-60 repeat={args.repeat} variants={','.join(variants)}")
    for key, summary in summaries.items():
        print(
            f"{key}: success={summary['success']}/{summary['total']} ({summary['successRate']}%) "
            f"route={summary['routeRate']}% fields={summary['fieldsRate']}% crag={summary['cragRate']}%"
        )
    print(f"json={args.json_out}")
    print(f"markdown={args.markdown_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
