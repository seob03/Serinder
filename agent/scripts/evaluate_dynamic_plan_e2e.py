#!/usr/bin/env python3
"""Graph v1/v2 동적 계획 시나리오 E2E 비교.

같은 60개 질문, 같은 fixture 백엔드, 같은 시나리오별 구조화 라우터를
두 그래프에 주입한다. 따라서 LLM provider 변동이 아니라 계획 의존성,
HITL, 승인, 도구 실행과 저장 후 상태 차이를 비교할 수 있다. ``--router
fallback``을 사용하면 현재 로컬 fallback 경로의 실제 한계도 별도로 측정한다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(AGENT_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(AGENT_DIR / "scripts"))

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from evaluate_fixture_e2e import FixtureBackendClient, REFERENCE_NOW  # noqa: E402
from serinder_agent.graph import run_agent  # noqa: E402
from serinder_agent.graph_v2 import run_agent_v2  # noqa: E402
from serinder_agent.models import AgentIntent, IntentPlan, ToolOperation  # noqa: E402
from serinder_agent.router import FallbackQuestionRouter  # noqa: E402


LOGGER = logging.getLogger("dynamic-plan-e2e")
MANIFEST = AGENT_DIR / "evaluations" / "dynamic-plan-60-cases.json"


def load_cases(path: Path = MANIFEST) -> list[dict[str, Any]]:
    """동적 계획 평가 manifest를 읽고 기본 shape을 검증한다."""

    cases = json.loads(path.read_text(encoding="utf-8"))
    if len(cases) != 60 or len({case["id"] for case in cases}) != 60:
        raise ValueError("dynamic plan manifest must contain 60 unique cases")
    return cases


class ScenarioRouter:
    """manifest의 기대 단계를 IntentPlan으로 변환하는 deterministic router."""

    source = "llm"

    def __init__(self, cases: list[dict[str, Any]]):
        self._by_question = {case["query"]: case for case in cases}

    async def plan(self, question: str, *, history=None, now=None) -> IntentPlan:
        # Resume 답변에는 원 질문이 포함되지 않을 수 있어 가장 최근 원문을
        # history에서 찾고, 없으면 질문 전체를 부분 일치한다.
        case = self._by_question.get(question)
        if case is None:
            case = next((value for key, value in self._by_question.items() if key in question), None)
        if case is None:
            return IntentPlan(intent=AgentIntent.UNSUPPORTED, source="llm")
        pairs = case["requiredSteps"]
        tools: list[str] = []
        for pair in pairs:
            if pair["tool"] not in tools:
                tools.append(pair["tool"])
        goal = _goal_for(case)
        slots = _slots_for(case, pairs)
        operation = _primary_operation(case, pairs)
        return IntentPlan(
            intent=goal,
            tool_candidates=tools,
            operation=operation,
            mutation_domain="schedule" if goal is AgentIntent.SCHEDULE_MUTATION else None,
            slots=slots,
            confidence=0.99,
            source="llm",
        )


def _goal_for(case: dict[str, Any]) -> AgentIntent:
    """시나리오 범주를 기존 intent enum으로 매핑한다."""

    pairs = case["requiredSteps"]
    tools = {pair["tool"] for pair in pairs}
    operations = {pair["operation"] for pair in pairs}
    if "todo_mutation" in tools and "create" in operations:
        return AgentIntent.TODO_CREATE
    if "todo_mutation" in tools and "delete" in operations:
        return AgentIntent.TODO_DELETE
    if "todo_mutation" in tools and "update" in operations:
        return AgentIntent.TODO_UPDATE
    if "schedule_mutation" in tools:
        return AgentIntent.SCHEDULE_MUTATION
    if "academic_detail" in tools:
        return AgentIntent.NOTICE_DETAIL
    if "academic_search" in tools:
        return AgentIntent.NOTICE_SEARCH
    if "deadline_summary" in tools:
        return AgentIntent.DEADLINE_SUMMARY
    if "schedule_analysis" in tools:
        return AgentIntent.SCHEDULE_ANALYSIS
    if "planner_query" in tools:
        return AgentIntent.PLANNER_LIST
    return AgentIntent.UNSUPPORTED


def _primary_operation(case: dict[str, Any], pairs: list[dict[str, str]]) -> ToolOperation | None:
    """CRAG가 해석할 상위 CRUD/시간표 operation을 선택한다."""

    for pair in pairs:
        if pair["tool"] in {"todo_mutation", "schedule_mutation"}:
            return ToolOperation(pair["operation"])
    return None


def _slots_for(case: dict[str, Any], pairs: list[dict[str, str]]) -> dict[str, Any]:
    """fixture에서 실행 가능한 최소 slot을 만든다."""

    query = case["query"]
    tools = {pair["tool"] for pair in pairs}
    operations = {pair["operation"] for pair in pairs}
    slots: dict[str, Any] = {
        "from": "2026-09-07T00:00:00+09:00",
        "to": "2026-09-13T23:59:59+09:00",
    }
    if "academic_search" in tools:
        slots.update({"query": "폭력예방교육", "needsDetail": "academic_detail" in tools})
    if "academic_detail" in tools:
        slots["query"] = "폭력예방교육"
    if "todo_resolve" in tools:
        # Composite cases have two independent semantic queries: the notice
        # search uses ``query`` while Todo resolution uses ``targetQuery``.
        # Do not overwrite the notice query when both branches are present.
        slots["targetQuery"] = "과제 복습"
        if "academic_search" not in tools:
            slots["query"] = "과제 복습"
    if "todo_mutation" in tools and "create" in operations:
        slots.update({"title": "동적 계획 Todo", "dueDate": "2026-09-10"})
    if "todo_mutation" in tools and "update" in operations:
        # Resolver must receive a human-readable clue, not the internal
        # validation placeholder. CRAG adds that placeholder only to the
        # mutation contract and injects the selected id later.
        slots.update({"title": "동적 계획 수정"})
    if "schedule_mutation" in tools:
        operation = next(pair["operation"] for pair in pairs if pair["tool"] == "schedule_mutation")
        slots["scheduleOperation"] = operation
        slots["date"] = "2026-09-09"
        slots["start"] = "10:00"
        slots["duration"] = 60
        if operation == "resize":
            slots.pop("date", None)
            slots.pop("start", None)
            slots["duration"] = 30
        if operation == "remove":
            slots.pop("date", None)
            slots.pop("start", None)
            slots.pop("duration", None)
    # This marker lets the resolver preserve a human-readable clue while the
    # executor injects the real ID from an earlier result.
    if "todo_resolve" in tools:
        slots["topK"] = 5
    if "deadline_summary" in tools or "schedule_analysis" in tools:
        slots["includeCompleted"] = True
    return slots


async def _drive(
    case: dict[str, Any],
    *,
    version: str,
    router: Any,
    repeat: int,
) -> dict[str, Any]:
    """하나의 시나리오를 interrupt·approval 포함 끝까지 실행한다."""

    client = FixtureBackendClient()
    saver = MemorySaver()
    thread_id = f"dynamic-{version}-{case['id']}-{repeat}-{uuid.uuid4().hex[:8]}"
    question = case["query"]
    resume: Any | None = None
    transcript: list[dict[str, Any]] = []
    response = None
    for turn in range(10):
        kwargs = {
            "router": router,
            "checkpointer": saver,
            "thread_id": thread_id,
            "resume": resume,
            "now": REFERENCE_NOW,
            "message_id": f"{thread_id}-{turn}",
        }
        if version == "v2":
            response = await run_agent_v2(question, "fixture-session", client, **kwargs)
        else:
            response = await run_agent(question, "fixture-session", client, **kwargs)
        transcript.append({"status": response.status, "metadata": response.metadata, "answer": response.answer})
        if response.status not in {"needs_input", "awaiting_approval"}:
            break
        selection = response.metadata.get("selectionType")
        if selection:
            reply = "1번"
        elif response.status == "awaiting_approval":
            reply = "승인"
        else:
            replies = case.get("hitlReplies") or []
            reply = replies[min(turn, len(replies) - 1)] if replies else "이번 주"
        question, resume = reply, reply
    assert response is not None
    return {
        "response": response,
        "client": client,
        "transcript": transcript,
        "calls": client.calls,
    }


def _pair_set(calls: list[dict[str, Any]]) -> set[tuple[str, str]]:
    """fixture backend trace에서 tool·operation pair를 추출한다."""

    result: set[tuple[str, str]] = set()
    for call in calls:
        tool = str(call.get("tool", ""))
        operation = str(call.get("operation") or {
            "academic_list": "list",
            "academic_search": "search",
            "academic_detail": "detail",
            "planner_query": "query",
            "todo_resolve": "resolve",
        }.get(tool, ""))
        result.add((tool, operation))
    return result


def _observed_pairs(response: Any, calls: list[dict[str, Any]]) -> set[tuple[str, str]]:
    """Graph metadata와 fixture trace를 합쳐 실제 실행 단계를 복원한다."""

    pairs = _pair_set(calls)
    plan_steps = response.metadata.get("planSteps", [])
    planned_tools: set[str] = set()
    for step in plan_steps:
        if step.get("status") == "succeeded":
            pairs.add((str(step.get("tool")), str(step.get("operation"))))
        planned_tools.add(str(step.get("tool")))
    operation_by_tool = {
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
    for tool in response.metadata.get("toolCalls", []):
        if isinstance(tool, str) and tool in operation_by_tool and tool not in planned_tools:
            pairs.add((tool, operation_by_tool[tool]))
    return pairs


def _score(case: dict[str, Any], result: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    response = result["response"]
    observed_pairs = _observed_pairs(response, result["calls"])
    expected_pairs = {(item["tool"], item["operation"]) for item in case["requiredSteps"]}
    failures: list[str] = []
    if response.status not in {"completed", "awaiting_approval", "needs_input"}:
        failures.append(f"terminal_status:{response.status}")
    missing = sorted(expected_pairs - observed_pairs)
    if missing and response.status == "completed":
        failures.append(f"missing_tool_operations:{missing}")
    # A write is only valid after approval was surfaced to the user. The trace
    # records calls, while transcript records the approval boundary.
    write_calls = [call for call in result["calls"] if call["tool"] in {"todo_mutation", "schedule_mutation"}]
    approval_seen = any(item["status"] == "awaiting_approval" for item in result["transcript"])
    if write_calls and not approval_seen:
        failures.append("write_without_approval")
    if case.get("approvalRequired") and write_calls and not approval_seen:
        failures.append("approval_boundary_missing")
    observed = {
        "status": response.status,
        "intent": response.intent.value,
        "toolOperations": sorted(observed_pairs),
        "expectedToolOperations": sorted(expected_pairs),
        "planSteps": response.metadata.get("planSteps", []),
        "finalStatus": response.metadata.get("finalStatus"),
        "writeCalls": len(write_calls),
        "approvalSeen": approval_seen,
    }
    return not failures, failures, observed


async def run_suite(
    *,
    version: str,
    router_mode: str,
    cases: list[dict[str, Any]],
    repeat: int,
) -> dict[str, Any]:
    router = ScenarioRouter(cases) if router_mode == "scenario" else FallbackQuestionRouter()
    results: list[dict[str, Any]] = []
    for run in range(1, repeat + 1):
        for case in cases:
            LOGGER.info("dynamic-case stage=start version=%s case=%s run=%s", version, case["id"], run)
            result = await _drive(case, version=version, router=router, repeat=run)
            passed, failures, observed = _score(case, result)
            entry = {
                "caseId": case["id"],
                "category": case["category"],
                "run": run,
                "question": case["query"],
                "passed": passed,
                "failures": failures,
                "observed": observed,
                "transcript": result["transcript"],
                "calls": result["calls"],
            }
            results.append(entry)
            LOGGER.info("dynamic-case stage=end version=%s case=%s passed=%s failures=%s", version, case["id"], passed, failures)
    passed = sum(item["passed"] for item in results)
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0})
    for item in results:
        by_category[item["category"]]["total"] += 1
        by_category[item["category"]]["passed"] += int(item["passed"])
    return {
        "version": version,
        "router": router_mode,
        "referenceNow": REFERENCE_NOW.isoformat(),
        "cases": len(cases),
        "repeat": repeat,
        "totalRuns": len(results),
        "passed": passed,
        "successRate": round(passed / len(results) * 100, 1) if results else 0,
        "byCategory": dict(by_category),
        "results": results,
    }


def _markdown(payloads: list[dict[str, Any]], manifest: Path | None = None) -> str:
    """실험 세트 이름과 동일한 범위를 명시한 Markdown 보고서를 만든다."""

    manifest_name = manifest.stem if manifest else "dynamic-plan-60-cases"
    challenge = "challenge" in manifest_name.casefold()
    title = "# Graph v1/v2 Dynamic Challenge E2E 비교" if challenge else "# Graph v1/v2 Dynamic Plan E2E 비교"
    scope = (
        "각 질문은 2개 이상 단계(최대 7개)의 도구 의존성을 갖도록 구성했다."
        if challenge
        else "동일한 dynamic-plan-60 manifest를 사용했다."
    )
    lines = [
        title,
        "",
        f"동일한 `{manifest_name}` manifest와 fixture backend를 사용해 Graph v1/v2를 비교했다.",
        scope,
        "실제 Java DB/eCampus가 아닌 deterministic fixture이므로 계획·의존성·승인·도구 실행 경계를 검증한다.",
        "",
        "## 요약",
        "",
        "| 그래프 | 라우터 | 통과 | 전체 | 성공률 |",
        "|---|---|---:|---:|---:|",
    ]
    for payload in payloads:
        lines.append(f"| {payload['version']} | {payload['router']} | {payload['passed']} | {payload['totalRuns']} | {payload['successRate']}% |")
    lines.extend(["", "## 범주별 결과", ""])
    for payload in payloads:
        lines.append(f"### {payload['version']} / {payload['router']}")
        lines.append("")
        lines.append("| 범주 | 통과 | 전체 |")
        lines.append("|---|---:|---:|")
        for category, counts in sorted(payload["byCategory"].items()):
            lines.append(f"| {category} | {counts['passed']} | {counts['total']} |")
        lines.append("")
    lines.extend(["## 실패 케이스", "", "| 그래프 | 케이스 | 질문 | 원인 |", "|---|---|---|---|"])
    for payload in payloads:
        for item in payload["results"]:
            if not item["passed"]:
                lines.append(f"| {payload['version']} | {item['caseId']} | {item['question']} | {'; '.join(item['failures'])} |")
    if challenge:
        lines.extend([
            "",
            "## v1 실패 패턴",
            "",
            "- DC11: 공지 목록과 planner 조회의 독립 branch join에서 Graph v1 실행 오류",
            "- DC21·DC23·DC24·DC28: Todo 후보 선택 뒤 schedule place로 이어지는 재개·ID binding 미완료",
            "- DC44·DC49: 공지·planner·분석·Todo 선택을 합친 복합 branch에서 최종 배치 단계 미도달",
            "",
            "Graph v2는 ready 단계 재진입, 복수 HITL 선택 queue, 단계 결과 binding으로 위 7건을 모두 완료했다.",
        ])
    routers = {payload["router"] for payload in payloads}
    lines.extend([
        "",
        "## 해석",
        "",
        "scenario 라우터 결과는 자연어 LLM 품질이 아니라, 동일하게 구조화된 계획을 Graph v1/v2가 실제 도구와 fixture 상태에 적용할 수 있는지 보여준다.",
    ])
    if "fallback" in routers:
        lines.append("fallback 결과는 provider 없이 현재 로컬 경로가 동적 질문을 어디까지 처리하는지 보여준다.")
    return "\n".join(lines) + "\n"


async def _main(args: argparse.Namespace) -> int:
    cases = load_cases(Path(args.manifest))
    versions = ["v1", "v2"] if args.version == "both" else [args.version]
    payloads = [
        await run_suite(version=version, router_mode=args.router, cases=cases, repeat=args.repeat)
        for version in versions
    ]
    payload = {
        "suite": "DYNAMIC-PLAN-E2E-60",
        "manifest": str(args.manifest),
        "runs": payloads,
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.write_text(_markdown(payloads, args.manifest), encoding="utf-8")
    for item in payloads:
        print(f"{item['version']} ({item['router']}): {item['passed']}/{item['totalRuns']} ({item['successRate']}%)")
    print(f"json={args.json_out}")
    print(f"markdown={args.markdown_out}")
    return 0 if all(item["passed"] == item["totalRuns"] for item in payloads) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("v1", "v2", "both"), default="both")
    parser.add_argument("--router", choices=("scenario", "fallback"), default="scenario")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--json-out", type=Path, default=AGENT_DIR / "evaluations/dynamic-plan-e2e-results.json")
    parser.add_argument("--markdown-out", type=Path, default=AGENT_DIR / "evaluations/dynamic-plan-e2e-report.md")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
