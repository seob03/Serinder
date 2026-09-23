#!/usr/bin/env python3
"""Opt-in, read-only comparison of v4 legacy and atomic interpretation parsers."""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import random
import re
from time import perf_counter
from typing import Any

from serinder_agent.config import Settings
from serinder_agent.observability import (
    evaluation_case_span, phoenix_tracing, record_v4_interpretation,
)
from serinder_agent.v4.request_parser import parse_interpretation, parse_request

DEFAULT_CASES = Path(__file__).resolve().parents[1] / "evaluations/v4-interpretation-cases.json"


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return value.model_dump(mode="json")


def normalize(value: Any) -> dict[str, Any]:
    """Normalize either parser's result without inventing missing operations."""
    data = _as_dict(value)
    if "request" in data:
        data = data["request"]
    if "interpretation" in data:
        data = data["interpretation"]
    if "kind" in data:
        if data["kind"] in {"unsupported", "compound"}:
            return {"status": "unsupported", "operation_count": 0, "kinds": [], "operations": []}
        return {"status": "resolved", "operation_count": 1, "kinds": [data["kind"]],
                "operations": [data]}
    status = data["status"]
    operations = data.get("operations") or data.get("supported_operations") or []
    result = {"status": status, "operation_count": len(operations),
              "kinds": [item["kind"] for item in operations], "operations": operations}
    if status == "unsupported":
        result["category"] = data.get("category")
    elif status == "needs_clarification":
        result["reason"] = data.get("reason")
    elif status == "partially_supported":
        result["unsupported_categories"] = [part.get("category") for part in data["unsupported_parts"]]
    return result


def _field(outcome: dict[str, Any], path: str) -> Any:
    value: Any = outcome.get("operations", [])
    for segment in path.split("."):
        try:
            value = value[int(segment)] if isinstance(value, list) else value[segment]
        except (IndexError, KeyError, TypeError, ValueError):
            return None
    return value


def score_outcome(outcome: dict[str, Any], allowed: list[dict[str, Any]]) -> bool:
    for gold in allowed:
        if any(outcome.get(key) != gold[key] for key in ("status", "operation_count", "kinds") if key in gold):
            continue
        if "category" in gold and outcome.get("category") != gold["category"]:
            continue
        if "reason" in gold and outcome.get("reason") != gold["reason"]:
            continue
        if "unsupported_categories" in gold and outcome.get("unsupported_categories") != gold["unsupported_categories"]:
            continue
        if all(_field(outcome, path) == expected for path, expected in gold.get("fields", {}).items()):
            return True
    return False


def build_schedule(cases: list[dict[str, Any]], repeats: int, seed: int) -> list[dict[str, Any]]:
    """Shuffle pairs, then alternate arm order to reduce temporal bias."""
    if repeats < 1:
        raise ValueError("repeats must be positive")
    pairs = [(case, variant, repeat) for case in cases
             for variant in range(len(case["questions"])) for repeat in range(repeats)]
    random.Random(seed).shuffle(pairs)
    schedule = []
    for index, (case, variant, repeat) in enumerate(pairs):
        order = ("legacy", "atomic") if index % 2 == 0 else ("atomic", "legacy")
        for parser in order:
            schedule.append({"case_id": case["id"], "variant": variant,
                             "repeat": repeat, "parser": parser})
    return schedule


def _signature(outcome: dict[str, Any] | None, gold: list[dict[str, Any]]) -> str:
    if outcome is None:
        return "error"
    paths = sorted({path for choice in gold for path in choice.get("fields", {})})
    canonical = json.dumps({"status": outcome["status"], "kinds": outcome["kinds"],
                            "operation_count": outcome["operation_count"],
                            "fields": {path: _field(outcome, path) for path in paths}},
                           ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    lower, upper = int(index), min(int(index) + 1, len(ordered) - 1)
    return round(ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower), 2)


def summarize(records: list[dict[str, Any]], cases: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {case["id"]: case for case in cases}
    report = {}
    for parser in ("legacy", "atomic"):
        arm = [record for record in records if record["parser"] == parser]
        groups: dict[tuple[str, int], list[str]] = defaultdict(list)
        variants: dict[tuple[str, int], list[str]] = defaultdict(list)
        for record in arm:
            groups[(record["case_id"], record["variant"])].append(record["signature"])
            variants[(record["case_id"], record["repeat"])].append(record["signature"])
        supported = [record for record in arm if any(
            choice.get("status") == "resolved" and choice.get("operation_count") == 1
            for choice in by_id[record["case_id"]]["gold"])]
        unsafe = [record for record in arm if any(
            choice.get("status") in {"unsupported", "partially_supported"}
            for choice in by_id[record["case_id"]]["gold"])]
        field_scores = []
        for record in arm:
            gold = by_id[record["case_id"]]["gold"][0]
            outcome = record.get("outcome")
            shape_matches = outcome is not None and all(
                outcome.get(key) == gold.get(key) for key in ("status", "operation_count", "kinds")
            )
            field_scores.extend(
                bool(shape_matches and _field(outcome, path) == expected)
                for path, expected in gold.get("fields", {}).items()
            )
        latencies = [record["latency_ms"] for record in arm]
        report[parser] = {
            "samples": len(arm),
            "accuracy": _rate(sum(record["passed"] for record in arm), len(arm)),
            "false_rejection_rate": _rate(sum((record.get("outcome") or {}).get("status")
                                              in {"unsupported", "needs_clarification"}
                                              for record in supported), len(supported)),
            "false_acceptance_rate": _rate(sum((record.get("outcome") or {}).get("status") == "resolved"
                                               and record["outcome"]["operation_count"] == 1
                                               for record in unsafe), len(unsafe)),
            "repeat_consistency": _rate(sum(len(set(items)) == 1 for items in groups.values()), len(groups)),
            "variant_consistency": _rate(sum(len(set(items)) == 1 for items in variants.values()), len(variants)),
            "field_accuracy": _rate(sum(field_scores), len(field_scores)),
            "retry_rate": _rate(sum(record["retry_count"] > 0 for record in arm), len(arm)),
            "error_rate": _rate(sum(record.get("error_code") is not None for record in arm), len(arm)),
            "latency_p50_ms": _percentile(latencies, 0.5),
            "latency_p95_ms": _percentile(latencies, 0.95),
            "latency_total_ms": round(sum(latencies), 2),
            "input_tokens": sum(record["input_tokens"] for record in arm),
            "output_tokens": sum(record["output_tokens"] for record in arm),
            "cache_tokens": sum(record["cache_tokens"] for record in arm),
        }
    return report


class _RecordedRunnable:
    def __init__(self, runnable: Any, usage: list[dict[str, int]]):
        self.runnable, self.usage = runnable, usage

    async def ainvoke(self, messages: Any) -> Any:
        result = await self.runnable.ainvoke(messages)
        raw = result.get("raw") if isinstance(result, dict) else result
        metadata = getattr(raw, "usage_metadata", None) or {}
        details = metadata.get("input_token_details") or {}
        self.usage.append({
            "input_tokens": int(metadata.get("input_tokens") or 0),
            "output_tokens": int(metadata.get("output_tokens") or 0),
            "cache_tokens": int(details.get("cache_read") or 0),
        })
        return result


class _RecordedModel:
    def __init__(self, model: Any):
        self.model = model
        self.usage: list[dict[str, int]] = []

    def with_structured_output(self, *args: Any, **kwargs: Any) -> _RecordedRunnable:
        return _RecordedRunnable(self.model.with_structured_output(*args, **kwargs), self.usage)


async def evaluate(
    cases: list[dict[str, Any]], *, repeats: int, seed: int, model: Any,
    parsers: dict[str, Any] | None = None, reference_now: str = "2026-09-22T09:00:00+09:00",
    timezone: str = "Asia/Seoul", provider: Any = None,
) -> dict[str, Any]:
    parsers = parsers or {"legacy": parse_request, "atomic": parse_interpretation}
    by_id = {case["id"]: case for case in cases}
    records = []
    context = {"reference_now": datetime.fromisoformat(reference_now), "timezone": timezone}
    for item in build_schedule(cases, repeats, seed):
        case = by_id[item["case_id"]]
        collector = _RecordedModel(model)
        started = perf_counter()
        outcome = None
        error_code = None
        exception_retry_count = 0
        with evaluation_case_span(provider, case_id=case["id"], version="v4",
                                  repeat=item["repeat"], category=case["category"]) as span:
            try:
                parsed = await parsers[item["parser"]](case["questions"][item["variant"]],
                                                         context, collector)
                outcome = normalize(parsed)
            except Exception as exc:
                # Never store exception text: providers may echo prompts or credentials.
                code = str(getattr(exc, "code", type(exc).__name__))
                error_code = code if re.fullmatch(r"[A-Z][A-Z0-9_]{1,79}", code) else type(exc).__name__
                exception_retry_count = int(getattr(exc, "retry_count", 0))
            elapsed = round((perf_counter() - started) * 1000, 2)
            usage = {key: sum(call[key] for call in collector.usage)
                     for key in ("input_tokens", "output_tokens", "cache_tokens")}
            retry_count = max(0, len(collector.usage) - 1)
            if error_code is not None and error_code.startswith("PARSER_"):
                retry_count = max(retry_count, exception_retry_count)
            record = {**item, "category": case["category"], "outcome": outcome,
                      "passed": outcome is not None and score_outcome(outcome, case["gold"]),
                      "signature": _signature(outcome, case["gold"]),
                      "error_code": error_code, "latency_ms": elapsed,
                      "retry_count": retry_count, **usage}
            records.append(record)
            record_v4_interpretation(span, parser_version=("atomic-v1" if item["parser"] == "atomic"
                                                        else "legacy-v1"),
                                     status=outcome["status"] if outcome else "error",
                                     operation_kinds=outcome["kinds"] if outcome else [],
                                     routing_reason=error_code or "evaluation",
                                     retry_count=retry_count, latency_ms=elapsed, **usage)
    summary = summarize(records, cases)
    # Report only bounded, non-content fields even when --cases points to private data.
    for record in records:
        outcome = record["outcome"]
        record.pop("signature", None)
        if outcome is not None:
            record["outcome"] = {key: outcome[key] for key in (
                "status", "operation_count", "kinds", "category", "reason",
                "unsupported_categories") if key in outcome}
    return {"schema_version": "v4-interpretation-eval/1", "reference_now": reference_now,
            "timezone": timezone, "seed": seed, "repeats": repeats,
            "case_count": len(cases), "call_count": len(records),
            "summary": summary, "records": records}


def load_cases(path: Path) -> dict[str, Any]:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    cases = fixture["cases"]
    if any(re.fullmatch(r"[A-Z][0-9]{2,3}", case["id"]) is None for case in cases):
        raise ValueError("case id must be a synthetic code such as R01")
    categories = {"single_read", "todo_write", "schedule_write", "missing_field",
                  "ambiguous", "out_of_scope", "mixed", "multiple_goals", "deadline_context"}
    if any(case["category"] not in categories for case in cases):
        raise ValueError("unknown synthetic case category")
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("duplicate case id")
    if any(len(case["questions"]) != 3 or not case["gold"] for case in cases):
        raise ValueError("each case needs a base question, two variants, and gold")
    return fixture


def _model(settings: Settings) -> Any:
    if not settings.openai_api_key or not settings.openai_api_key.strip():
        raise ValueError("OPENAI_API_KEY is required for an opt-in live evaluation")
    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {"api_key": settings.openai_api_key,
                              "model": settings.openai_agent_model,
                              "timeout": 60, "max_retries": 0}
    if settings.openai_agent_model.lower().startswith("gpt-5.6"):
        effort = settings.openai_task_planner_reasoning_effort
        kwargs["reasoning_effort"] = effort
        if effort != "none":
            kwargs["use_responses_api"] = True
    else:
        kwargs["temperature"] = 0
    return ChatOpenAI(**kwargs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--allow-llm", action="store_true", help="explicitly permit paid model calls")
    args = parser.parse_args()
    fixture = load_cases(args.cases)
    cases = fixture["cases"][:args.limit] if args.limit else fixture["cases"]
    calls = len(build_schedule(cases, args.repeats, args.seed))
    print(f"{len(cases)} base cases × 3 variants × {args.repeats} repeats × 2 parsers = {calls} calls")
    if not args.allow_llm:
        print("Dry run only. Add --allow-llm to run the paid, read-only parser comparison.")
        return
    if args.output is None:
        parser.error("--output is required with --allow-llm")
    settings = Settings()
    with phoenix_tracing() as provider:
        result = asyncio.run(evaluate(cases, repeats=args.repeats, seed=args.seed,
                                      model=_model(settings), provider=provider,
                                      reference_now=fixture["referenceNow"],
                                      timezone=fixture["timezone"]))
    result["model"] = settings.openai_agent_model
    result["reasoning_effort"] = settings.openai_task_planner_reasoning_effort
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    args.output.with_suffix(".md").write_text(
        "# v4 해석 비교 평가\n\n" +
        f"- 사례: {len(cases)}개 × 3변형 × {args.repeats}회\n"
        f"- 모델: {settings.openai_agent_model}\n"
        f"- 결과: {json.dumps(result['summary'], ensure_ascii=False, indent=2)}\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
