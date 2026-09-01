from pathlib import Path


def test_agent_readme_explains_both_tools_and_cookie_forwarding():
    readme = Path(__file__).parents[1].joinpath("README.md").read_text()

    assert "get_notice_list" in readme
    assert "get_planner_items" in readme
    assert "Cookie" in readme
