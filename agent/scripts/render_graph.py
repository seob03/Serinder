"""Compile the Agent graph and export its Mermaid representation for review."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph import build_graph
from serinder_agent.router import FallbackQuestionRouter


class GraphOnlyBackend:
    """No-op client: graph compilation must not perform a network request."""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT.parent / "docs" / "agent" / "agent-graph.mmd",
        help="Mermaid output path",
    )
    args = parser.parse_args()

    graph = build_graph(
        GraphOnlyBackend(),
        "JSESSIONID=graph-compile-only",
        router=FallbackQuestionRouter(),
        checkpointer=MemorySaver(),
    )
    expected_nodes = {
        "extract_plan",
        "select_tools",
        "ask_fields",
        "execute_reads",
        "select_todo_target",
        "draft_mutation",
        "apply_mutations",
        "verify_results",
        "format_result",
    }
    actual_nodes = set(graph.get_graph().nodes) - {"__start__", "__end__"}
    missing = expected_nodes - actual_nodes
    if missing:
        raise RuntimeError(f"graph is missing expected nodes: {sorted(missing)}")

    mermaid = graph.get_graph().draw_mermaid()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(mermaid, encoding="utf-8")
    print(f"compiled nodes={len(actual_nodes)} output={args.output}")
    print(mermaid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
