#!/usr/bin/env python3
"""최종 결과·안정성·도구 경로를 분리해 Graph v1/v2를 비교한다.

이 runner는 60개 자연어 케이스에 대해 실제 LLM이 IntentPlan/TaskPlan을
생성하고, 같은 계획을 Graph v1·v2에 각각 재생한다. 두 그래프 모두 확장
fixture backend만 사용하며, 평가는 고정 경로가 아니라 최종 fixture 상태를
우선한다.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import logging
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
SCRIPTS_DIR = AGENT_DIR / "scripts"
for path in (SRC_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from evaluate_llm_task_plan_e2e import (  # noqa: E402
    _drive_replay,
    _generate_case,
    load_cases,
    redact_trace,
    replay_evidence,
)
from outcome_evaluator import score_case  # noqa: E402
from serinder_agent.config import Settings  # noqa: E402
from serinder_agent.router import create_question_router  # noqa: E402


LOGGER = logging.getLogger("outcome-e2e")
DEFAULT_MANIFEST = AGENT_DIR / "evaluations" / "outcome-e2e-60-cases.json"
DEFAULT_HITL_REPLIES = AGENT_DIR / "evaluations" / "outcome-e2e-60-hitl-replies.json"
DEFAULT_PLANS = AGENT_DIR / "evaluations" / "outcome-e2e-60-plans.json"
DEFAULT_JSON = AGENT_DIR / "evaluations" / "outcome-e2e-60-results.json"
DEFAULT_MARKDOWN = AGENT_DIR / "evaluations" / "outcome-e2e-60-report.md"


def _apply_hitl_defaults(cases: list[dict[str, Any]], path: Path | None) -> None:
    """override가 없는 케이스에도 승인·선택 기본 답변을 붙인다."""

    defaults: dict[str, Any] = {
        "selection": {"todo": "1번", "notice": "1번", "default": "1번"},
        "approval": "승인",
        "fields": [],
    }
    if path is not None and path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("_defaults"), dict):
            defaults.update(copy.deepcopy(raw["_defaults"]))
    for case in cases:
        policy = case.get("hitlReplies")
        if not isinstance(policy, dict):
            case["hitlReplies"] = copy.deepcopy(defaults)
            continue
        merged = {**copy.deepcopy(defaults), **copy.deepcopy(policy)}
        if isinstance(policy.get("selection"), dict):
            merged["selection"] = {**defaults["selection"], **policy["selection"]}
        for key in ("approval", "fields"):
            if key in policy:
                merged[key] = copy.deepcopy(policy[key])
        case["hitlReplies"] = merged


def _failed_replay(case: dict[str, Any], error: Exception) -> dict[str, Any]:
    """한 케이스의 예외를 전체 suite 중단 없이 평가 실패로 보존한다."""

    return {
        "caseId": case["id"],
        "question": case["query"],
        "error": f"{type(error).__name__}: {error}",
        "transcript": [],
        "calls": [],
        "judgeDecisions": [],
        "observationDecisions": [],
    }


def _empty_score(error: str) -> dict[str, Any]:
    return {
        "passed": False,
        "outcome": {"passed": False, "failures": ["replay_exception", error], "observed": {}},
        "stability": {"passed": False, "failures": ["replay_exception", error]},
        "route": {"passed": False, "missingRoutes": []},
    }


async def _replay_version(
    cases: list[dict[str, Any]],
    records: dict[str, dict[str, Any]],
    *,
    version: str,
    judge_mode: str,
    runtime_router: Any,
    fixture_profile: str,
) -> dict[str, Any]:
    """한 그래프 버전을 모든 케이스에 대해 fixture에서 재생한다."""

    results: list[dict[str, Any]] = []
    for case in cases:
        record = records.get(str(case["id"]))
        if not record or record.get("status") != "generated":
            score = _empty_score("missing_generated_plan")
            results.append({
                "caseId": case["id"],
                "question": case["query"],
                "passed": False,
                "score": score,
                "failures": ["missing_generated_plan"],
                "transcript": [],
                "calls": [],
            })
            continue
        try:
            replay = await _drive_replay(
                case,
                record,
                version=version,
                repeat=1,
                judge_mode=judge_mode,
                judge_router=runtime_router if judge_mode == "on" else None,
                hitl_router=runtime_router,
                fixture_profile=fixture_profile,
            )
            score = score_case(case, replay)
            result = {
                "caseId": case["id"],
                "question": case["query"],
                "passed": score["passed"],
                **replay_evidence(replay),
                "score": score,
                "failures": score["outcome"]["failures"] + score["stability"]["failures"],
                "transcript": replay["transcript"],
                "calls": replay["calls"],
                "judgeDecisions": replay.get("judgeDecisions", []),
                "observationDecisions": replay.get("observationDecisions", []),
            }
        except Exception as exc:  # keep a failed case inspectable
            LOGGER.exception("replay failed version=%s case=%s", version, case["id"])
            result = _failed_replay(case, exc)
            result["passed"] = False
            result["score"] = _empty_score(str(exc))
            result["failures"] = [f"{type(exc).__name__}: {exc}"]
        results.append(result)
        LOGGER.info(
            "outcome-e2e stage=case version=%s case=%s outcome=%s stability=%s route=%s",
            version,
            case["id"],
            result["score"]["outcome"]["passed"],
            result["score"]["stability"]["passed"],
            result["score"]["route"]["passed"],
        )

    outcome_pass = sum(int(item["score"]["outcome"]["passed"]) for item in results)
    stability_pass = sum(int(item["score"]["stability"]["passed"]) for item in results)
    route_pass = sum(int(item["score"]["route"]["passed"]) for item in results)
    overall_pass = sum(int(item["passed"]) for item in results)
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"outcome": 0, "stability": 0, "route": 0, "total": 0})
    for item in results:
        category = next((str(case.get("category")) for case in cases if str(case["id"]) == str(item["caseId"])), "unknown")
        bucket = by_category[category]
        bucket["total"] += 1
        bucket["outcome"] += int(item["score"]["outcome"]["passed"])
        bucket["stability"] += int(item["score"]["stability"]["passed"])
        bucket["route"] += int(item["score"]["route"]["passed"])
    total = len(results)
    return {
        "version": version,
        "judgeMode": judge_mode,
        "fixtureProfile": fixture_profile,
        "cases": len(cases),
        "totalRuns": total,
        "passed": overall_pass,
        "successRate": round(overall_pass / total * 100, 1) if total else 0,
        "outcomePassed": outcome_pass,
        "outcomeSuccessRate": round(outcome_pass / total * 100, 1) if total else 0,
        "stabilityPassed": stability_pass,
        "stabilityRate": round(stability_pass / total * 100, 1) if total else 0,
        "routePassed": route_pass,
        "routeContractRate": round(route_pass / total * 100, 1) if total else 0,
        "byCategory": dict(by_category),
        "results": results,
    }


def restore_saved_replay(record: dict[str, Any]) -> dict[str, Any]:
    """저장 증거만 복원한다. 호출 성공·도구 응답에서 저장 상태를 합성하지 않는다."""

    transcript = copy.deepcopy(record.get("transcript") or [])
    response = copy.deepcopy(record.get("response"))
    if response is None and transcript:
        last = transcript[-1]
        response = {key: copy.deepcopy(last[key]) for key in ("status", "answer", "data", "evidence", "metadata") if key in last}
    replay = {"response": response, "transcript": transcript, "calls": copy.deepcopy(record.get("calls") or [])}
    for key in ("storedState", "initialTodos"):
        if key in record:
            replay[key] = copy.deepcopy(record[key])
    if "storedState" not in replay:
        # 구 outcome scorer가 client.todos에서 읽어 저장한 target은 실제
        # 저장 후 snapshot이다. 조회/도구 응답과 달리 이 출처만 재사용한다.
        mutations = record.get("score", {}).get("outcome", {}).get("observed", {}).get("mutations", [])
        targets = {str(m["target"]["id"]): copy.deepcopy(m["target"]) for m in mutations
                   if isinstance(m.get("target"), dict) and m["target"].get("id")}
        if targets:
            replay["storedState"] = {"todos": targets, "complete": False, "source": "legacy_score.outcome.observed.mutations.target"}
    return replay


def _manual_decisions(source, cases, review, contract_sha256, trace_sha256):
    """별도 검토 파일만 허용하며 계약·실행·criterion·증거 위치를 결합한다."""
    if review is None:
        return {}
    if (review.get("schemaVersion") != "v3-blinded-manual-review/1"
            or not contract_sha256 or not trace_sha256
            or review.get("contractSha256") != contract_sha256
            or review.get("traceSha256") != trace_sha256
            or review.get("blinded") is not True or not review.get("reviewer")
            or not isinstance(review.get("decisions"), list)):
        raise ValueError("manual review must be separately authored, blinded and hash-bound")
    decisions = {}
    for decision in review["decisions"]:
        key = (decision.get("runIndex"), decision.get("caseId"), decision.get("criterionId"))
        case = cases.get(key[1], {})
        criteria = {item["id"] for item in (case.get("expectedOutcome") or {}).get("manualReview", [])}
        if (key in decisions or type(key[0]) is not int or not 0 <= key[0] < len(source["replay"])
                or key[2] not in criteria or decision.get("verdict") not in {"pass", "fail", "unverifiable"}
                or not str(decision.get("rationale") or "").strip() or not decision.get("evidence")):
            raise ValueError("manual review has duplicate, unknown or incomplete criterion decision")
        for evidence in decision["evidence"]:
            pointer = evidence.get("pointer", "")
            parts = pointer.split("/")[1:]
            try:
                if (not pointer.startswith("/replay/") or len(parts) < 5
                        or parts[1] != str(key[0]) or parts[2] != "results"
                        or parts[4] not in {"response", "transcript", "storedState", "initialTodos", "calls"}):
                    raise ValueError()
                record = source["replay"][key[0]]["results"][int(parts[3])]
                if record["caseId"] != key[1]:
                    raise ValueError()
                value = record
                for part in parts[4:]:
                    part = part.replace("~1", "/").replace("~0", "~")
                    value = value[int(part)] if isinstance(value, list) else value[part]
            except (ValueError, TypeError, KeyError, IndexError):
                raise ValueError("manual review evidence must resolve to this run/case trace") from None
        decisions[key] = decision
    return decisions


def _adjudicate_manual(score, decisions):
    """수동 의무만 해소한다. 자동 실패·승인/저장 증거 누락은 덮지 않는다."""
    result = copy.deepcopy(score)
    for decision in decisions:
        if decision["verdict"] == "unverifiable":
            continue
        marker = "manual_review:" + decision["criterionId"]
        for assessment in (result, result["outcome"]):
            assessment["unverifiable"] = [item for item in assessment["unverifiable"] if item != marker]
            if decision["verdict"] == "fail":
                assessment["failures"].append("manual_review_failed:" + decision["criterionId"])
            assessment["verdict"] = "fail" if assessment["failures"] else (
                "unverifiable" if assessment["unverifiable"] else "pass")
            assessment["passed"] = assessment["verdict"] == "pass"
    return result


def rescore_saved_results(source: dict[str, Any], contract: dict[str, Any], *,
                         manual_review=None, contract_sha256=None, trace_sha256=None) -> dict[str, Any]:
    """동일 실행의 원래 판정과 교정 판정을 비교한다. 라우터/graph 호출은 없다."""

    for key in ("referenceNow", "fixtureProfile"):
        if key in contract and source.get(key) != contract[key]:
            raise ValueError(f"contract {key} differs from source")
    cases = {case["id"]: case for case in contract["cases"]}
    originals = {case["id"]: case for case in source["cases"]}
    if len(cases) != len(contract["cases"]) or set(cases) != set(originals):
        raise ValueError("contract case ids differ from source")
    for case_id, case in cases.items():
        if case["query"] != originals[case_id]["query"]:
            raise ValueError(f"contract query changed: {case_id}")
    decisions = _manual_decisions(source, cases, manual_review, contract_sha256, trace_sha256)
    results = []
    for run_index, run in enumerate(source["replay"]):
        ids = [item["caseId"] for item in run["results"]]
        if len(set(ids)) != len(ids) or set(ids) != set(cases):
            raise ValueError("saved result case ids differ from contract")
        for record in run["results"]:
            case = cases[record["caseId"]]
            if record.get("question") != case["query"]:
                raise ValueError(f"saved result query changed: {case['id']}")
            replay = restore_saved_replay(record)
            corrected = score_case(case, replay)
            corrected = _adjudicate_manual(corrected, [value for key, value in decisions.items()
                                                       if key[:2] == (run_index, case["id"])])
            results.append({
                "caseId": case["id"], "question": case["query"], "version": run["version"],
                "originalRecorded": copy.deepcopy(record.get("score") or {"passed": record.get("passed", False)}),
                "originalExpectationsRescored": score_case(originals[case["id"]], replay),
                "corrected": corrected, "audit": copy.deepcopy(case.get("audit")),
                "storedStateSource": (replay.get("storedState") or {}).get("source"),
                "finalAnswer": (replay.get("response") or {}).get("answer"),
                "hitl": [{key: copy.deepcopy(turn[key]) for key in ("turn", "status", "answer", "hitlReply", "writeCallCount") if key in turn}
                         for turn in replay["transcript"]],
            })
    return {
        "suite": "T21-동일실행-재채점", "newModelCalls": 0,
        "manualReview": copy.deepcopy(manual_review),
        "originalScorePolicy": "구 scorer가 동일 trace에 남긴 판정을 원문 그대로 보존. 구 scorer 재실행 아님.",
        "officialComparisonReady": bool(contract.get("officialComparisonReady", False)),
        "blockers": copy.deepcopy(contract.get("blockers") or []),
        "sources": copy.deepcopy(contract.get("sources") or {}),
        "total": len(results),
        "originalPassed": sum(bool(item["originalRecorded"]["passed"]) for item in results),
        "verdictCounts": {value: sum(item["corrected"]["verdict"] == value for item in results)
                          for value in ("pass", "fail", "unverifiable")},
        "results": results,
    }


def rescore_markdown(payload: dict[str, Any]) -> str:
    """재채점 수치와 실패·미확인 근거를 한국어로 제공한다."""

    counts = payload["verdictCounts"]
    lines = [
        "# T21 동일 실행 재채점 보고서", "",
        f"별도 blinded criterion 판정 적용: {'있음' if payload.get('manualReview') is not None else '없음'}. 수동 PASS는 자동 실패·승인/저장 증거 누락을 면제하지 않는다.", "",
        f"기존 저장 판정 PASS {payload['originalPassed']}/{payload['total']}. 교정 판정은 pass {counts['pass']}, fail {counts['fail']}, unverifiable {counts['unverifiable']}건이다.", "",
        "이 수치는 동일 trace의 평가 교정이며 모델 성능 개선이 아니다. 기대값 감사가 미완료인 판정은 잠정값이고 공식 정답률로 사용할 수 없다. `unverifiable`은 실패에 합산하지 않는다.", "",
        "- 새 LLM 호출·graph 실행: 0회",
        f"- 구 기준: {payload['originalScorePolicy']}",
        "- originalExpectationsRescored: 같은 trace·기존 기대값에 교정 scorer를 적용한 중간 판정",
        "- corrected: 같은 trace·교정 기대값·audit 상태에 교정 scorer를 적용한 판정",
        "- 과거 사용자 답변은 원본 transcript 그대로 사용; 새 HITL 정책을 소급 적용하지 않음",
        "- 승인 순서: writeCallCount 관측 후 실제 제출된 hitlReply를 사용. 승인 화면만으로 승인 추정 금지",
        "- 저장 결과: 구 scorer가 client.todos에서 저장한 target만 부분 사용. 전체 pre/post snapshot 없는 삭제는 확인 불가", "",
        "## 공식 비교 차단 조건", "",
        *[f"- {item}" for item in payload.get("blockers", [])], "",
        "## 입력 증거", "",
    ]
    for name, source in payload.get("sources", {}).items():
        lines.append(f"- {name}: `{source['path']}` · SHA-256 `{source['sha256']}`")
    lines.extend(["", "## 60문항 판정", "", "| ID | 기존 저장 | 교정 scorer·기존 기대값 | 교정 계약 | 감사 |", "|---|---|---|---|---|"])
    for item in payload["results"]:
        lines.append(f"| {item['caseId']} | {'pass' if item['originalRecorded']['passed'] else 'fail'} | {item['originalExpectationsRescored']['verdict']} | {item['corrected']['verdict']} | {(item.get('audit') or {}).get('status', '미지정')} |")
    lines.extend(["", "## 사례별 원문·반환 답변·근거", ""])
    for item in payload["results"]:
        lines.extend([f"### {item['caseId']}", "", item["question"], "",
                      f"최종 답변: {item.get('finalAnswer') or '(기록 없음)'}", "",
                      f"실패 근거: {'; '.join(item['corrected']['failures']) or '없음'}", "",
                      f"미확인: {'; '.join(item['corrected']['unverifiable']) or '없음'}", ""])
        audit = item.get("audit") or {}
        for correction in audit.get("corrections", []):
            lines.extend([f"- 교정: {correction}"])
        for source in audit.get("sources", []):
            lines.extend([f"- 감사 출처: `{source['path']}{source.get('pointer', '')}` — {source.get('basis', '')}"])
        for pending in audit.get("pending", []):
            lines.extend([f"- 남은 감사: {pending}"])
        lines.append("")
        for turn in item.get("hitl", []):
            if "hitlReply" in turn:
                lines.extend([f"- HITL: {turn.get('answer', '')} → {turn['hitlReply']} (답변 전 쓰기 수: {turn.get('writeCallCount', '미기록')})"])
        lines.append("")
    return "\n".join(lines)


def _generation_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    generated = sum(1 for item in records if item.get("status") == "generated")
    return {
        "total": len(records),
        "generated": generated,
        "generationErrors": len(records) - generated,
        "generationSuccessRate": round(generated / len(records) * 100, 1) if records else 0,
        "planStepPass": sum(int((item.get("generationScore") or {}).get("passed", False)) for item in records),
        "contractPass": sum(int((item.get("contractValidation") or {}).get("passed", False)) for item in records),
        "records": records,
    }


def _markdown(payload: dict[str, Any]) -> str:
    generation = payload["generation"]
    lines = [
        "# Outcome E2E 60-case 평가",
        "",
        f"- manifest: `{payload['manifest']}`",
        f"- 기준 시각: `{payload['referenceNow']}`",
        f"- 모델: `{payload.get('model', 'unknown')}` · Judge: `{payload.get('judge', 'unknown')}`",
        f"- fixture profile: `{payload.get('fixtureProfile', 'unknown')}`",
        "- 최종 결과 정확성과 안정성을 주 지표로, 도구 경로 계약은 보조 지표로 계산",
        "- v1/v2는 동일하게 생성된 LLM 계획을 재생해 그래프 실행 차이만 비교",
        "",
        "## 정답 기준·fixture 범위",
        "",
        "- 결과 정확성: fixture에 실제 존재하는 공지·Todo ID, 본문 사실, 저장 후 상태를 확인",
        "- 안정성: 정상 종료, HITL 반복 제한, 승인 전 쓰기 차단을 확인",
        "- 경로 지표: 허용 경로 보조지표이며 place·move처럼 같은 최종 상태를 만드는 경로는 동등 처리",
        "- robust fixture: 공지 9건과 Todo 9건(중복 제목·시간표 배치·다음 주·공지 연계 상태 포함)",
        "- 케이스의 expectedOutcome·mutation ID는 fixture profile에 대해 사전 검증해 누락 참조가 없도록 구성",
        "",
        "## LLM 계획 생성",
        "",
        f"- 생성 성공: **{generation['generated']}/{generation['total']} ({generation['generationSuccessRate']}%)**",
        f"- 단계·binding 계약 통과: **{generation['planStepPass']}/{generation['total']}**",
        f"- validator 계약 통과: **{generation['contractPass']}/{generation['total']}**",
        "",
        "## 그래프 비교",
        "",
        "| 그래프 | 결과 정확성 | 안정성 | 도구 경로(보조) | 전체(결과+안정성) |",
        "|---|---:|---:|---:|---:|",
    ]
    for run in payload.get("replay", []):
        lines.append(
            f"| {run['version']} | {run['outcomePassed']}/{run['totalRuns']} ({run['outcomeSuccessRate']}%) | "
            f"{run['stabilityPassed']}/{run['totalRuns']} ({run['stabilityRate']}%) | "
            f"{run['routePassed']}/{run['totalRuns']} ({run['routeContractRate']}%) | "
            f"{run['passed']}/{run['totalRuns']} ({run['successRate']}%) |"
        )
    lines.extend(["", "### 범주별 결과", "", "| 그래프 | 범주 | 결과 | 안정성 | 경로 | 전체 |", "|---|---|---:|---:|---:|---:|"])
    for run in payload.get("replay", []):
        for category, values in sorted(run.get("byCategory", {}).items()):
            total = values["total"]
            overall = sum(
                int(item["passed"])
                for item in run.get("results", [])
                if next((str(case.get("category")) for case in payload["cases"] if str(case["id"]) == str(item["caseId"])), "unknown") == category
            )
            lines.append(f"| {run['version']} | {category} | {values['outcome']}/{total} | {values['stability']}/{total} | {values['route']}/{total} | {overall}/{total} |")
    lines.extend(["", "## 실패 케이스", "", "| 그래프 | 케이스 | 질문 | 결과 실패 | 안정성 실패 | 경로 실패 |", "|---|---|---|---|---|---|"])
    for run in payload.get("replay", []):
        for item in run.get("results", []):
            score = item.get("score", {})
            if item.get("passed"):
                continue
            lines.append(
                f"| {run['version']} | {item['caseId']} | {item['question']} | "
                f"{'; '.join(score.get('outcome', {}).get('failures', [])) or '-'} | "
                f"{'; '.join(score.get('stability', {}).get('failures', [])) or '-'} | "
                f"{'; '.join(str(x) for x in score.get('route', {}).get('missingRoutes', [])) or '-'} |"
            )
    lines.extend([
        "",
        "## 경로 보조지표 전용 불일치",
        "",
        "결과·안정성은 통과했지만 허용 경로 계약만 맞지 않은 케이스다. 이 목록은 전체 성공률을 낮추지 않는다.",
        "",
        "| 그래프 | 케이스 | 질문 | 누락 경로 |",
        "|---|---|---|---|",
    ])
    for run in payload.get("replay", []):
        for item in run.get("results", []):
            score = item.get("score", {})
            if not score.get("outcome", {}).get("passed") or not score.get("stability", {}).get("passed"):
                continue
            if score.get("route", {}).get("passed"):
                continue
            lines.append(
                f"| {run['version']} | {item['caseId']} | {item['question']} | "
                f"{'; '.join(str(x) for x in score.get('route', {}).get('missingRoutes', [])) or '-'} |"
            )
    lines.extend([
        "",
        "## 지표 해석",
        "",
        "결과 정확성은 fixture에 기대한 공지 ID·Todo ID·사실·저장 후 상태가 실제 결과에 반영됐는지 본다.",
        "안정성은 정상 종료, HITL 반복 제한, 승인 전 쓰기 차단을 본다.",
        "도구 경로는 허용 가능한 도구·operation 집합 중 하나를 만족하는지 확인하는 보조 지표이며, 경로가 달라도 결과가 맞으면 전체 성공을 덮어쓰지 않는다.",
    ])
    return "\n".join(lines) + "\n"


async def _main(args: argparse.Namespace) -> int:
    if args.mode == "rescore":
        if args.saved_results is None or args.contract is None:
            raise ValueError("rescore requires --saved-results and --contract")
        outputs = (args.json_out, args.markdown_out)
        if outputs[0].resolve() == outputs[1].resolve():
            raise ValueError("rescore outputs must have different paths")
        for path in outputs:
            if path.exists():
                raise FileExistsError(f"rescore refuses to overwrite: {path}")
        source = json.loads(args.saved_results.read_text(encoding="utf-8"))
        contract = json.loads(args.contract.read_text(encoding="utf-8"))
        review_path = getattr(args, "manual_review", None)
        review = json.loads(review_path.read_text(encoding="utf-8")) if review_path else None
        payload = rescore_saved_results(source, contract, manual_review=review,
            contract_sha256=hashlib.sha256(args.contract.read_bytes()).hexdigest(),
            trace_sha256=hashlib.sha256(args.saved_results.read_bytes()).hexdigest())
        payload["sources"].update({
            name: {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for name, path in (("savedTrace", args.saved_results), ("evaluationContract", args.contract),
                               ("scorer", SCRIPTS_DIR / "outcome_evaluator.py"))
        })
        contents = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n", rescore_markdown(payload))
        for path, content in zip(outputs, contents):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(content)
        return 0
    cases = load_cases(args.manifest, limit=args.limit, hitl_replies_path=args.hitl_replies, require_audited=True)
    _apply_hitl_defaults(cases, args.hitl_replies)
    runtime_router = create_question_router(Settings())
    records: list[dict[str, Any]] = []
    if args.mode in {"generate", "both"}:
        for case in cases:
            LOGGER.info("outcome-e2e stage=plan case=%s question=%s", case["id"], case["query"])
            records.append(await _generate_case(runtime_router, case))
        args.plans_out.parent.mkdir(parents=True, exist_ok=True)
        args.plans_out.write_text(
            json.dumps(redact_trace({"manifest": str(args.manifest), "records": records}), ensure_ascii=False, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
    else:
        saved = json.loads(args.plans_out.read_text(encoding="utf-8"))
        records = list(saved.get("records") or [])
    by_id = {str(record.get("caseId")): record for record in records}
    generation = _generation_summary(records)
    replay: list[dict[str, Any]] = []
    if args.mode in {"replay", "both"}:
        versions = ["v1", "v2"] if args.version == "both" else [args.version]
        for version in versions:
            replay.append(
                await _replay_version(
                    cases,
                    by_id,
                    version=version,
                    judge_mode=args.judge,
                    runtime_router=runtime_router,
                    fixture_profile=args.fixture_profile,
                )
            )
    payload = redact_trace({
        "suite": "OUTCOME-E2E-60",
        "manifest": str(args.manifest),
        "referenceNow": "2026-09-07T09:00:00+09:00",
        "model": Settings().openai_agent_model,
        "mode": args.mode,
        "version": args.version,
        "judge": args.judge,
        "fixtureProfile": args.fixture_profile,
        "cases": cases,
        "generation": generation,
        "replay": replay,
    })
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.write_text(_markdown(payload), encoding="utf-8")
    print(f"LLM plans: {generation['generated']}/{generation['total']} ({generation['generationSuccessRate']}%)")
    for run in replay:
        print(
            f"{run['version']}: 결과 {run['outcomePassed']}/{run['totalRuns']} ({run['outcomeSuccessRate']}%), "
            f"안정성 {run['stabilityPassed']}/{run['totalRuns']} ({run['stabilityRate']}%), "
            f"경로 {run['routePassed']}/{run['totalRuns']} ({run['routeContractRate']}%)"
        )
    print(f"json={args.json_out}")
    print(f"markdown={args.markdown_out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("generate", "replay", "both", "rescore"), default="both")
    parser.add_argument("--saved-results", type=Path)
    parser.add_argument("--contract", type=Path)
    parser.add_argument("--manual-review", type=Path, help="별도 blinded criterion 판정 JSON (rescore 전용)")
    parser.add_argument("--version", choices=("v1", "v2", "both"), default="both")
    parser.add_argument("--judge", choices=("off", "on"), default="off")
    parser.add_argument("--fixture-profile", choices=("base", "outcome", "robust"), default="outcome")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--hitl-replies", type=Path, default=DEFAULT_HITL_REPLIES)
    parser.add_argument("--plans-out", type=Path, default=DEFAULT_PLANS)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--markdown-out", type=Path, default=DEFAULT_MARKDOWN)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
