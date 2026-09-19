import json
from pathlib import Path


def test_dynamic_plan_manifest_has_six_balanced_categories() -> None:
    path = Path(__file__).parents[1] / "evaluations" / "dynamic-plan-60-cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))

    assert len(cases) == 60
    assert len({case["id"] for case in cases}) == 60
    categories = {}
    for case in cases:
        categories[case["category"]] = categories.get(case["category"], 0) + 1
        assert case["requiredSteps"]
        assert all({"tool", "operation"} <= set(step) for step in case["requiredSteps"])
    assert len(categories) == 6
    assert set(categories.values()) == {10}
