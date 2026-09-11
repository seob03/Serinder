from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from evaluate_fixture_e2e import FixtureBackendClient  # noqa: E402


def test_base_fixture_stays_compatible_with_historical_three_notices() -> None:
    client = FixtureBackendClient()

    assert {notice["id"] for notice in client.notices} == {
        "notice-svp",
        "notice-enroll",
        "notice-scholarship",
    }


def test_outcome_fixture_covers_topics_used_by_the_new_suite() -> None:
    client = FixtureBackendClient(fixture_profile="outcome")
    ids = {notice["id"] for notice in client.notices}

    assert {
        "notice-svp",
        "notice-enroll",
        "notice-scholarship",
        "notice-os",
        "notice-capstone",
        "notice-makeup",
        "notice-online",
        "notice-midterm",
        "notice-assignment",
    }.issubset(ids)


async def _search(client: FixtureBackendClient, query: str) -> list[str]:
    result = await client.search_notices("fixture", query)
    return [str(item["id"]) for item in result["notices"]]


def test_outcome_fixture_search_returns_each_extended_notice() -> None:
    import asyncio

    client = FixtureBackendClient(fixture_profile="outcome")
    assertions = {
        "운영체제 과제 제출": "notice-os",
        "캡스톤디자인 발표": "notice-capstone",
        "운영체제 보강": "notice-makeup",
        "온라인 강의": "notice-online",
        "중간고사": "notice-midterm",
        "과제 제출": "notice-assignment",
    }
    for query, expected_id in assertions.items():
        assert expected_id in asyncio.run(_search(client, query))
