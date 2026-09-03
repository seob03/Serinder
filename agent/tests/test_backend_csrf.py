import httpx
import pytest

from serinder_agent.backend_client import BackendClient


@pytest.mark.asyncio
async def test_mutation_forwards_decoded_xsrf_token_from_session_cookie():
    requests: list[httpx.Request] = []

    def transport(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"id": "todo-1"}, request=request)

    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))
    try:
        result = await client.create_todo(
            "JSESSIONID=abc; XSRF-TOKEN=csrf%2Btoken",
            {"title": "과제 복습"},
        )
    finally:
        await client.aclose()

    assert result["id"] == "todo-1"
    assert requests[0].headers["cookie"] == "JSESSIONID=abc; XSRF-TOKEN=csrf%2Btoken"
    assert requests[0].headers["x-xsrf-token"] == "csrf+token"


@pytest.mark.asyncio
async def test_read_does_not_require_or_send_xsrf_header():
    requests: list[httpx.Request] = []

    def transport(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"notices": []}, request=request)

    client = BackendClient("http://java.test", transport=httpx.MockTransport(transport))
    try:
        await client.get_notice_list("JSESSIONID=abc; XSRF-TOKEN=csrf-token")
    finally:
        await client.aclose()

    assert "x-xsrf-token" not in requests[0].headers
