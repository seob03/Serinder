from pathlib import Path


LEGACY_MODULES = (
    "crag.py",
    "dynamic_planner.py",
    "evidence.py",
    "formatters.py",
    "graph.py",
    "graph_impl.py",
    "graph_v2.py",
    "graph_versions.py",
    "plan_judge.py",
    "plan_observer.py",
    "plan_validator.py",
    "router.py",
    "router_eval.py",
    "router_impl.py",
    "state.py",
    "step_executor.py",
    "task_plan.py",
    "utils.py",
)


def test_v1_v2_runtime_modules_are_removed():
    package = Path(__file__).parents[1] / "src" / "serinder_agent"

    remaining = [name for name in LEGACY_MODULES if (package / name).exists()]

    assert remaining == []
