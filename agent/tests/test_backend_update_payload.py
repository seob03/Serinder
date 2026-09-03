import json

import httpx
import pytest

from serinder_agent.backend_client import BackendClient


@pytest.mark.asyncio
async def test_update_todo_forwards_title_and_changed_fields():
    captured: list[dict] = []

    def transport(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"id": "todo-1", "title": "새 제목"}, request=request)

    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))
    await client.update_todo(
        "JSESSIONID=abc",
        "todo-1",
        {"title": "새 제목", "important": True},
    )
    await client.aclose()

    assert captured == [{"title": "새 제목", "important": True}]
