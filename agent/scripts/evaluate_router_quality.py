#!/usr/bin/env python3
"""Run the 30-query router evaluation and write portfolio-ready results.

The evaluator never calls a mutation tool or the Java backend. It only asks the
configured router for an ``IntentPlan``, applies the same date/slot supplement,
and checks the result against the versioned cases in ``router_eval.py``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from serinder_agent.config import Settings  # noqa: E402
from serinder_agent.crag import select_tools  # noqa: E402
from serinder_agent.models import IntentPlan  # noqa: E402
from serinder_agent.router import create_question_router  # noqa: E402
from serinder_agent.router_eval import (  # noqa: E402
    REFERENCE_NOW_ISO,
    REPRESENTATIVE_QUERIES,
    RouterEvalCase,
    semantic_signature,
)
from serinder_agent.router_impl import fallback_intent_plan, supplement_intent_plan  # noqa: E402


# These are manually transcribed from the pre-structured-router transcript.
# They are a historical comparison point, not a controlled gold-label run.
HISTORICAL_BASELINE_9: dict[str, dict[str, Any]] = {
    "Q01": {"success": False, "label": "부분 성공", "evidence": "수량 요약만 반환되고 목록 조회가 누락됨"},
    "Q02": {"success": False, "label": "실패", "evidence": "기간 입력 HITL이 반복됨"},
    "Q03": {"success": False, "label": "부분 성공", "evidence": "범위 밖 미배치 Todo가 섞이거나 필터가 불안정함"},
    "Q04": {"success": False, "label": "실패", "evidence": "요청 범위가 현재 주로 바뀌거나 빈 결과 반환"},
    "Q05": {"success": False, "label": "실패", "evidence": "상대 날짜 전달 뒤 백엔드 400 또는 일부 실패"},
    "Q06": {"success": False, "label": "실패", "evidence": "검색어·공지 식별자 HITL이 반복됨"},
    "Q07": {"success": False, "label": "실패", "evidence": "충돌 분석 요청이 일반 조회·공지 검색으로 잘못 라우팅됨"},
    "Q08": {"success": False, "label": "부분 성공", "evidence": "공지·일정 수량 요약만 반환되고 복합 결과가 누락됨"},
    "Q09": {"success": True, "label": "성공", "evidence": "수정 승인 후 저장 완료"},
}


@dataclass(frozen=True)
class CaseResult:
    """한 실행 경로에서 한 평가 케이스의 판정 결과."""

    run: int
    mode: str
    case_id: str
    category: str
    query: str
    intent: str
    tools: tuple[str, ...]
    operation: str | None
    expected_operation: str | None
    slots: dict[str, Any]
    crag_status: str
    crag_missing: tuple[str, ...]
    route_ok: bool
    fields_ok: bool
    operation_ok: bool
    operation_schema_ok: bool
    crag_ok: bool
    success: bool
    failures: tuple[str, ...]
    notes: str


def _json_value(value: Any) -> Any:
    """JSON 파일에 기록할 수 없는 enum·tuple 값을 일반 값으로 바꾼다."""

    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_value(item) for item in value]
    if hasattr(value, "value"):
        return value.value
    return value


def _canonical_slot(slots: dict[str, Any], key: str) -> Any:
    """의미가 같은 미배치 상태 alias를 평가 시 하나의 값으로 취급한다."""

    if key == "unplacedOnly":
        if slots.get("unplacedOnly") is True:
            return True
        if str(slots.get("todoStatus") or "").casefold() in {
            "unplaced",
            "unplaced_only",
            "unplacedonly",
        }:
            return True
        return None
    return slots.get(key)


def _matches_expected_value(actual: Any, expected: Any) -> bool:
    """정적 기대값 비교를 수행하되 ISO datetime의 동등 표현을 허용한다."""

    if expected is None:
        return actual is None
    if isinstance(expected, str) and isinstance(actual, str):
        return actual.replace("Z", "+00:00") == expected.replace("Z", "+00:00")
    return actual == expected


def _check_case(case: RouterEvalCase, plan: IntentPlan, *, run: int, mode: str) -> CaseResult:
    """계획·CRAG 결과를 케이스 계약과 비교한다."""

    plan_slots = dict(plan.slots)
    crag = select_tools(plan, state={"question": case.query})
    actual_tools = tuple(plan.tool_candidates)
    expected_tools = set(case.expected_tools)
    actual_tool_set = set(actual_tools)
    route_ok = plan.intent is case.expected_intent and actual_tool_set == expected_tools
    failures: list[str] = []
    if plan.intent is not case.expected_intent:
        failures.append(f"intent:{plan.intent.value}!={case.expected_intent.value}")
    if actual_tool_set != expected_tools:
        failures.append(f"tools:{list(actual_tools)}!={list(case.expected_tools)}")
    if case.expected_tool_order:
        positions = {tool: index for index, tool in enumerate(actual_tools)}
        order_ok = all(
            left in positions and right in positions and positions[left] < positions[right]
            for left, right in zip(case.expected_tool_order, case.expected_tool_order[1:])
        )
        if not order_ok:
            route_ok = False
            failures.append(f"toolOrder:{list(actual_tools)}")

    fields_ok = True
    for field in case.required_slots:
        value = _canonical_slot(plan_slots, field)
        if value is None or value == "":
            fields_ok = False
            failures.append(f"missing:{field}")
    for field, expected in case.expected_slot_values:
        actual = _canonical_slot(plan_slots, field)
        if not _matches_expected_value(actual, expected):
            fields_ok = False
            failures.append(f"slot:{field}={actual!r}!={expected!r}")
    for field, forbidden_tokens in case.forbidden_slot_tokens:
        value = str(_canonical_slot(plan_slots, field) or "").casefold()
        leaked = [token for token in forbidden_tokens if token.casefold() in value]
        if leaked:
            fields_ok = False
            failures.append(f"contamination:{field}:{leaked}")

    operation_value = plan.operation.value if plan.operation is not None else None
    operation_schema_ok = operation_value == (
        case.expected_operation.value if case.expected_operation is not None else None
    )
    # ``operation`` is an execution action for mutation intents. Providers may
    # still emit a harmless read label such as ``list`` or ``analyze``; keep
    # that as a schema diagnostic without failing the semantic route score.
    operation_ok = case.expected_operation is None or operation_schema_ok
    if not operation_schema_ok and case.expected_operation is not None:
        failures.append(f"operation:{operation_value}!={case.expected_operation}")

    crag_missing = tuple(crag.missing_fields)
    crag_ok = True
    if case.expected_crag_status is not None and crag.status != case.expected_crag_status:
        crag_ok = False
        failures.append(f"cragStatus:{crag.status}!={case.expected_crag_status}")
    if case.expected_crag_missing:
        missing_set = set(crag_missing)
        if not set(case.expected_crag_missing).issubset(missing_set):
            crag_ok = False
            failures.append(f"cragMissing:{list(crag_missing)}")

    # Read cases have no operation expectation; absence is the correct value.
    success = route_ok and fields_ok and operation_ok and crag_ok
    return CaseResult(
        run=run,
        mode=mode,
        case_id=case.case_id,
        category=case.category,
        query=case.query,
        intent=plan.intent.value,
        tools=actual_tools,
        operation=operation_value,
        expected_operation=(case.expected_operation.value if case.expected_operation is not None else None),
        slots=_json_value(plan_slots),
        crag_status=crag.status,
        crag_missing=crag_missing,
        route_ok=route_ok,
        fields_ok=fields_ok,
        operation_ok=operation_ok,
        operation_schema_ok=operation_schema_ok,
        crag_ok=crag_ok,
        success=success,
        failures=tuple(failures),
        notes=case.notes,
    )


async def _plan_case(
    router: Any,
    case: RouterEvalCase,
    *,
    now: datetime,
    run: int,
    mode: str,
) -> CaseResult:
    """라우터 한 번 호출하고 날짜·slot 보충 후 계약을 평가한다."""

    if mode == "fallback":
        plan = fallback_intent_plan(case.query)
    else:
        plan = await router.plan(case.query, history=[], now=now)
    supplemented = supplement_intent_plan(plan, case.query, now=now)
    return _check_case(case, supplemented, run=run, mode=mode)


async def _run_mode(
    mode: str,
    cases: Iterable[RouterEvalCase],
    *,
    repeats: int,
    now: datetime,
    settings: Settings,
) -> list[CaseResult]:
    """지정 경로를 반복 평가한다."""

    router = create_question_router(settings) if mode == "llm" else None
    if mode == "llm" and not settings.openai_api_key:
        raise RuntimeError("LLM 평가에는 OPENAI_API_KEY가 필요합니다.")
    results: list[CaseResult] = []
    for run in range(1, repeats + 1):
        for case in cases:
            results.append(await _plan_case(router, case, now=now, run=run, mode=mode))
    return results


def _summary(results: list[CaseResult]) -> dict[str, Any]:
    """결과 배열에서 포트폴리오용 집계 지표를 계산한다."""

    total = len(results)
    mutations = [result for result in results if result.expected_operation is not None]
    return {
        "total": total,
        "success": sum(result.success for result in results),
        "successRate": round((sum(result.success for result in results) / total * 100), 1) if total else 0,
        "route": sum(result.route_ok for result in results),
        "routeRate": round((sum(result.route_ok for result in results) / total * 100), 1) if total else 0,
        "fields": sum(result.fields_ok for result in results),
        "fieldsRate": round((sum(result.fields_ok for result in results) / total * 100), 1) if total else 0,
        "operation": sum(result.operation_ok for result in mutations),
        "operationTotal": len(mutations),
        "operationSchema": sum(result.operation_schema_ok for result in results),
        "operationSchemaRate": round((sum(result.operation_schema_ok for result in results) / total * 100), 1) if total else 0,
        "crag": sum(result.crag_ok for result in results),
        "cragRate": round((sum(result.crag_ok for result in results) / total * 100), 1) if total else 0,
        "failures": [
            {
                "caseId": result.case_id,
                "run": result.run,
                "mode": result.mode,
                "failures": list(result.failures),
            }
            for result in results
            if not result.success
        ],
    }


def _repeatability(results: list[CaseResult]) -> dict[str, Any]:
    """같은 케이스 반복 결과가 의미적으로 수렴하는지 집계한다."""

    by_case: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        by_case.setdefault(result.case_id, []).append(asdict(result))
    stable = sum(
        len({semantic_signature(result) for result in case_results}) == 1
        for case_results in by_case.values()
    )
    total = len(by_case)
    return {
        "stable": stable,
        "total": total,
        "rate": round(stable / total * 100, 1) if total else 0,
        "unstableCases": [
            case_id
            for case_id, case_results in sorted(by_case.items())
            if len({semantic_signature(result) for result in case_results}) > 1
        ],
    }


def _historical_comparison(results: list[CaseResult]) -> dict[str, Any]:
    """첫 9개에 대해 과거 수동 로그와 현재 strict 결과를 비교한다."""

    current_by_case: dict[str, list[CaseResult]] = {}
    for result in results:
        if result.case_id in HISTORICAL_BASELINE_9:
            current_by_case.setdefault(result.case_id, []).append(result)
    current_success = sum(
        all(result.success for result in case_results)
        for case_results in current_by_case.values()
    )
    previous_success = sum(item["success"] for item in HISTORICAL_BASELINE_9.values())
    comparable = min(len(current_by_case), len(HISTORICAL_BASELINE_9))
    return {
        "previous": previous_success,
        "current": current_success,
        "total": comparable,
        "previousRate": round(previous_success / comparable * 100, 1) if comparable else 0,
        "currentRate": round(current_success / comparable * 100, 1) if comparable else 0,
        "deltaPoints": round((current_success - previous_success) / comparable * 100, 1) if comparable else 0,
        "caseResults": {
            case_id: {
                "previous": HISTORICAL_BASELINE_9[case_id],
                "currentSuccess": all(result.success for result in current_by_case.get(case_id, [])),
                "currentRuns": [
                    {"run": result.run, "success": result.success, "failures": list(result.failures)}
                    for result in current_by_case.get(case_id, [])
                ],
            }
            for case_id in HISTORICAL_BASELINE_9
        },
    }


def _render_markdown(
    *,
    generated_at: str,
    reference_now: str,
    summaries: dict[str, dict[str, Any]],
    repeatability: dict[str, dict[str, Any]],
    comparison: dict[str, Any],
    results: list[CaseResult],
) -> str:
    """JSON 집계와 케이스 결과를 사람이 읽는 Markdown으로 만든다."""

    lines = [
        "# Serinder Agent 라우터 품질 평가",
        "",
        f"- 생성 시각: `{generated_at}`",
        f"- 기준 시각: `{reference_now}`",
        "- 평가 범위: 라우터 계획·날짜 정규화·Tool-CRAG 선택 단계",
        "- 안전 범위: 실제 Java 백엔드 호출과 Todo 변경은 수행하지 않음",
        "",
        "## 측정 방법",
        "",
        "30개 대표 쿼리를 공지 조회·일정 조회·마감·충돌 분석·Todo 생성/수정/삭제·상대 날짜·복합 요청으로 나눠 평가했다. 각 케이스에 선언한 intent, 도구 집합, 필수 필드, CRUD operation, CRAG 결과를 실제 계획과 비교했다.",
        "",
        "## 경로별 요약",
        "",
        "| 경로 | 성공 | 전체 | 성공률 | 라우팅 정확도 | 필드 완성도 | CRAG 판정 | mutation operation | read operation schema |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, summary in summaries.items():
        operation = (
            f"{summary['operation']}/{summary['operationTotal']}"
            if summary["operationTotal"]
            else "-"
        )
        lines.append(
            f"| {mode} | {summary['success']} | {summary['total']} | {summary['successRate']}% | {summary['routeRate']}% | {summary['fieldsRate']}% | {summary['cragRate']}% | {operation} | {summary['operationSchemaRate']}% |"
        )

    lines.extend(
        [
            "",
            "## 반복 안정성",
            "",
            "| 경로 | 의미적으로 안정한 케이스 | 전체 케이스 | 안정성 | 변동 케이스 |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for mode, value in repeatability.items():
        lines.append(
            f"| {mode} | {value['stable']} | {value['total']} | {value['rate']}% | {', '.join(value['unstableCases']) or '-'} |"
        )

    lines.extend(
        [
            "",
            "## 이전 9개 회귀 쿼리 비교",
            "",
            f"동일한 첫 9개 쿼리에서 과거 사용자 수동 로그의 완전 성공은 **{comparison['previous']}/{comparison['total']} ({comparison['previousRate']}%)**, 현재 LLM 계획의 strict 성공은 **{comparison['current']}/{comparison['total']} ({comparison['currentRate']}%)**로 집계됐다. 차이는 **{comparison['deltaPoints']:+.1f}%p**다.",
            "",
            "> 과거 값은 동일한 실행 harness로 수집한 값이 아니라 당시 사용자 테스트 transcript를 기준으로 분류한 값이다. 따라서 제품 전체 정확도가 아니라 회귀 비교용 지표로 해석해야 한다.",
            "",
            "| ID | 이전 관찰 | 현재 strict 결과 |",
            "|---|---|---|",
        ]
    )
    for case_id, data in comparison["caseResults"].items():
        previous = data["previous"]
        current = "성공" if data["currentSuccess"] else "실패/부분"
        lines.append(f"| {case_id} | {previous['label']} — {previous['evidence']} | {current} |")

    lines.extend(
        [
            "",
            "## 쿼리별 현재 결과",
            "",
            "| 실행 | ID | 질의 | intent | 도구 | 필드 | CRAG | 최종 | 실패 원인 |",
            "|---:|---|---|---|---|---|---|---|---|",
        ]
    )
    for result in results:
        failure = "; ".join(result.failures) if result.failures else "-"
        tools = ", ".join(result.tools) or "-"
        lines.append(
            f"| {result.run} | {result.case_id} | {result.query} | `{result.intent}` | `{tools}` | {'OK' if result.fields_ok else 'FAIL'} | `{result.crag_status}` | {'OK' if result.success else 'FAIL'} | {failure} |"
        )

    lines.extend(
        [
            "",
            "## 포트폴리오 해석",
            "",
            "가장 의미 있는 개선은 로컬 정규식 parser를 확장한 것이 아니라, **LLM structured output + few-shot 예시를 라우팅의 1차 판단으로 두고, Tool-CRAG를 실행 전 검증 계층으로 분리한 것**이다. 이 구조로 자연어에 포함된 `시간표와`, `공지와`, `미배치` 같은 표현이 Todo 검색어로 새는 문제를 줄였고, 공지 검색→상세 조회와 Todo 생성→시간표 배치처럼 의존성이 있는 흐름을 순서대로 실행할 수 있게 됐다.",
            "",
            "fallback은 provider 장애 시 안전망으로 남아 있지만, 현재 평가에서도 LLM 경로보다 검색어·의도·필드 정확도가 낮게 나타날 수 있다. 따라서 fallback 수치는 LLM 성능과 섞지 않고 별도 운영 지표로 관리하는 것이 맞다.",
        ]
    )
    return "\n".join(lines) + "\n"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("llm", "fallback", "both"), default="both")
    parser.add_argument("--repeat", type=int, default=1, help="각 경로 반복 횟수")
    parser.add_argument("--reference-now", default=REFERENCE_NOW_ISO)
    parser.add_argument("--case-id", action="append", dest="case_ids", help="특정 케이스만 실행")
    parser.add_argument("--json-out", type=Path, default=AGENT_DIR / "evaluations/router-quality-results.json")
    parser.add_argument("--markdown-out", type=Path, default=AGENT_DIR / "evaluations/router-quality-report.md")
    return parser.parse_args()


async def _main() -> int:
    args = _parse_args()
    if args.repeat < 1:
        raise SystemExit("--repeat must be >= 1")
    reference_now = datetime.fromisoformat(args.reference_now)
    requested_ids = set(args.case_ids or [])
    cases = [case for case in REPRESENTATIVE_QUERIES if not requested_ids or case.case_id in requested_ids]
    if not cases:
        raise SystemExit("선택한 case-id가 평가 세트에 없습니다.")

    settings = Settings()
    modes = ["llm", "fallback"] if args.mode == "both" else [args.mode]
    all_results: list[CaseResult] = []
    for mode in modes:
        all_results.extend(
            await _run_mode(
                mode,
                cases,
                repeats=args.repeat,
                now=reference_now,
                settings=settings,
            )
        )

    summaries = {
        mode: _summary([result for result in all_results if result.mode == mode])
        for mode in modes
    }
    repeatability = {
        mode: _repeatability([result for result in all_results if result.mode == mode])
        for mode in modes
    }
    comparison = _historical_comparison(
        [result for result in all_results if result.mode == "llm"]
    )
    generated_at = datetime.now().astimezone().isoformat()
    payload = {
        "generatedAt": generated_at,
        "referenceNow": reference_now.isoformat(),
        "caseCount": len(cases),
        "repeat": args.repeat,
        "summaries": summaries,
        "repeatability": repeatability,
        "historicalComparison": comparison,
        "results": [_json_value(asdict(result)) for result in all_results],
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.write_text(
        _render_markdown(
            generated_at=generated_at,
            reference_now=reference_now.isoformat(),
            summaries=summaries,
            repeatability=repeatability,
            comparison=comparison,
            results=all_results,
        )
    )

    print(f"cases={len(cases)} repeat={args.repeat} modes={','.join(modes)}")
    for mode, summary in summaries.items():
        print(
            f"{mode}: success={summary['success']}/{summary['total']} ({summary['successRate']}%) "
            f"route={summary['routeRate']}% fields={summary['fieldsRate']}% crag={summary['cragRate']}%"
        )
    if "llm" in summaries and comparison["total"] == 9:
        print(
            f"historical_9: previous={comparison['previous']}/{comparison['total']} ({comparison['previousRate']}%) "
            f"current={comparison['current']}/{comparison['total']} ({comparison['currentRate']}%) "
            f"delta={comparison['deltaPoints']:+.1f}pp"
        )
    print(f"json={args.json_out}")
    print(f"markdown={args.markdown_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
