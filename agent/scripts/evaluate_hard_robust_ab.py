#!/usr/bin/env python3
"""HARD-ROBUST-60 전용 라우터 A/B 평가.

기존 CORE/ROBUST 세트는 다시 실행하지 않고, 의미 경계가 더 촘촘한 30개
질의를 2회 반복한다. A/B의 차이는 기존 조건부 route repair 활성화 여부뿐이며,
별도 LLM Judge나 실제 Java 백엔드·변경 도구는 포함하지 않는다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from evaluate_core_robust_ab import _cell_summary, _run_suite_variant
from hard_robust_cases import HARD_ROBUST_CASES
from serinder_agent.config import Settings
from serinder_agent.router_eval import REFERENCE_NOW_ISO


AGENT_DIR = Path(__file__).resolve().parents[1]


def _render_report(
    *,
    generated_at: str,
    reference_now: str,
    summaries: dict[str, dict[str, Any]],
    results: list[dict[str, Any]],
    repeats: int,
) -> str:
    """실험 결과를 재현 가능한 Markdown 보고서로 저장한다."""

    lines = [
        "# HARD-ROBUST-60 라우터 A/B 평가",
        "",
        f"- 생성 시각: `{generated_at}`",
        f"- 기준 시각: `{reference_now}`",
        f"- 반복: 30개 케이스 × {repeats}회 = 60회",
        "- HARD-ROBUST: 복합 도구 조합·공지 상세 의존성·부정/한정 표현·상대 날짜·mutation 경계를 집중 평가",
        "- A안: LLM 첫 계획만 사용(현재 route repair 비활성)",
        "- B안: 현재 LLM 계획 + 조건부 1회 route repair 활성화",
        "- fallback-reference: 로컬 fallback 참고선이며 A/B 효과 계산에서 제외",
        "- 실제 Java 백엔드·DB·변경 도구는 호출하지 않음",
        "",
        "## 셀별 결과",
        "",
        "| 변형 | 성공 | 전체 | 성공률 | 라우팅 | 필드 | CRAG |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for variant in ("A-first-pass", "B-repair", "fallback-reference"):
        summary = summaries[variant]
        lines.append(
            f"| {variant} | {summary['success']} | {summary['total']} | {summary['successRate']}% | "
            f"{summary['routeRate']}% | {summary['fieldsRate']}% | {summary['cragRate']}% |"
        )

    a = summaries["A-first-pass"]
    b = summaries["B-repair"]
    delta = b["success"] - a["success"]
    points = b["successRate"] - a["successRate"]
    lines.extend(
        [
            "",
            "## A/B 효과",
            "",
            f"- A안 → B안: `{a['success']}/{a['total']}` → `{b['success']}/{b['total']}` ({delta:+d}회, {points:+.1f}%p)",
            "- 이 B안은 별도 LLM Judge가 아니라 기존 조건부 route repair다.",
            "",
            "## 실패 유형",
            "",
        ]
    )
    for variant in ("A-first-pass", "B-repair", "fallback-reference"):
        failure_kinds = summaries[variant]["failureKinds"]
        if not failure_kinds:
            continue
        lines.append(f"### {variant}")
        for failure, count in sorted(failure_kinds.items(), key=lambda item: (-item[1], item[0])):
            lines.append(f"- `{failure}`: {count}회")

    lines.extend(["", "## 실패 케이스", "", "| 변형 | 케이스 | 실행 | 질문 | 실패 원인 |", "|---|---|---:|---|---|"])
    for item in results:
        if item["success"]:
            continue
        query = item["query"].replace("|", "\\|")
        failures = "; ".join(item["failures"]).replace("|", "\\|")
        lines.append(f"| {item['variant']} | {item['case_id']} | {item['run']} | {query} | {failures} |")

    lines.extend(
        [
            "",
            "## 해석상의 한계",
            "",
            "- 이 수치는 실제 일정 개수·Todo 목록·최종 자연어 답변의 정확도가 아니라 라우터 계획 계약의 정확도다.",
            "- 실제 답변 품질은 고정 fixture와 mock tool 실행을 붙인 별도 end-to-end 평가가 필요하다.",
            "- HARD-ROBUST-60은 현재 Agent의 의미적 취약점을 드러내기 위한 진단 세트이며, Judge 도입 효과를 측정한 결과가 아니다.",
        ]
    )
    return "\n".join(lines) + "\n"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--reference-now", default=REFERENCE_NOW_ISO)
    parser.add_argument("--json-out", type=Path, default=AGENT_DIR / "evaluations/hard-robust-ab-results.json")
    parser.add_argument("--markdown-out", type=Path, default=AGENT_DIR / "evaluations/hard-robust-ab-report.md")
    return parser.parse_args()


async def _main() -> int:
    args = _parse_args()
    if args.repeat < 1:
        raise SystemExit("--repeat must be >= 1")
    now = datetime.fromisoformat(args.reference_now)
    settings = Settings()
    if not settings.openai_api_key:
        raise SystemExit("HARD-ROBUST A/B 실험에는 OPENAI_API_KEY가 필요합니다.")

    variants = ("A-first-pass", "B-repair", "fallback-reference")
    all_results: list[dict[str, Any]] = []
    for variant in variants:
        all_results.extend(
            await _run_suite_variant(
                "HARD-ROBUST-60",
                HARD_ROBUST_CASES,
                variant,
                repeats=args.repeat,
                now=now,
                settings=settings,
            )
        )

    summaries = {
        variant: _cell_summary([item for item in all_results if item["variant"] == variant])
        for variant in variants
    }
    generated_at = datetime.now().astimezone().isoformat()
    payload = {
        "generatedAt": generated_at,
        "referenceNow": args.reference_now,
        "suite": "HARD-ROBUST-60",
        "cases": len(HARD_ROBUST_CASES),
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

    print(f"suite=HARD-ROBUST-60 repeat={args.repeat} variants={','.join(variants)}")
    for variant in variants:
        summary = summaries[variant]
        print(
            f"{variant}: success={summary['success']}/{summary['total']} ({summary['successRate']}%) "
            f"route={summary['routeRate']}% fields={summary['fieldsRate']}% crag={summary['cragRate']}%"
        )
    print(f"json={args.json_out}")
    print(f"markdown={args.markdown_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
