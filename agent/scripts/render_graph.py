"""Agent 그래프를 네트워크 없이 compile하고 Mermaid로 내보내는 점검 스크립트.

``GraphOnlyBackend``를 주입하므로 실제 Java API나 로그인 Cookie에 접근하지
않는다. 노드 목록이 기대값과 다르면 즉시 실패해, 코드와 문서의 그래프 모형이
어긋났는지 빠르게 확인할 수 있다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import build_graph
from serinder_agent.graph_v2 import build_graph_v2
from serinder_agent.router import FallbackQuestionRouter


class GraphOnlyBackend:
    """네트워크 호출 없이 그래프 compile만 허용하는 빈 백엔드 double."""


def main() -> int:
    """그래프를 compile하고 지정한 경로에 Mermaid 텍스트를 저장한다."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--graph-version",
        choices=("v1", "v2"),
        default="v1",
        help="graph topology to compile",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Mermaid output path",
    )
    args = parser.parse_args()

    output = args.output or ROOT / "docs" / (
        "agent-graph.mmd" if args.graph_version == "v1" else "agent-graph-v2.mmd"
    )

    # compile 단계에서 실제 도구가 실행되지 않도록 fallback router와 no-op
    # backend를 사용한다.
    builder = build_graph if args.graph_version == "v1" else build_graph_v2
    graph = builder(
        GraphOnlyBackend(),
        "JSESSIONID=graph-compile-only",
        router=FallbackQuestionRouter(),
        checkpointer=MemorySaver(),
    )
    expected_nodes = (
        {
            "extract_plan",
            "select_tools",
            "ask_fields",
            "execute_reads",
            "select_notice_target",
            "select_todo_target",
            "draft_mutation",
            "apply_mutations",
            "verify_results",
            "format_result",
        }
        if args.graph_version == "v1"
        else {
            "build_task_plan",
            "repair_task_plan",
            "validate_task_plan",
            "judge_gate",
            "judge_task_plan",
            "ask_plan_input",
            "ask_step_selection",
            "find_ready_steps",
            "execute_ready_steps",
            "draft_mutations",
            "apply_mutations",
            "verify_plan",
            "format_plan_result",
        }
    )
    actual_nodes = set(graph.get_graph().nodes) - {"__start__", "__end__"}
    missing = expected_nodes - actual_nodes
    if missing:
        raise RuntimeError(f"graph is missing expected nodes: {sorted(missing)}")

    # LangGraph가 그린 결과를 문서·리뷰에서 그대로 붙여 넣을 수 있는 mmd로 보존한다.
    mermaid = graph.get_graph().draw_mermaid()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(mermaid, encoding="utf-8")
    print(f"compiled graph={args.graph_version} nodes={len(actual_nodes)} output={output}")
    print(mermaid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
