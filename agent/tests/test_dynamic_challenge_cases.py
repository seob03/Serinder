import json
from collections import Counter
from pathlib import Path


def test_dynamic_challenge_manifest_is_deep_and_balanced() -> None:
    """Challenge 세트가 모든 케이스에서 2단계 이상인지 고정한다."""

    path = Path(__file__).parents[1] / "evaluations" / "dynamic-challenge-60-cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))

    assert len(cases) == 60
    assert len({case["id"] for case in cases}) == 60
    assert min(len(case["requiredSteps"]) for case in cases) >= 2
    assert all(
        {"tool", "operation"} <= set(step)
        for case in cases
        for step in case["requiredSteps"]
    )

    categories = Counter(case["category"] for case in cases)
    assert len(categories) == 6
    assert set(categories.values()) == {10}
