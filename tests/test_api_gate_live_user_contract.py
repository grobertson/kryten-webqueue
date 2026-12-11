"""Contract-only tests for the future Webqueue live admin guard."""

from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError

from kryten_webqueue.api_gate.client import ApiGateClient
from kryten_webqueue.api_gate.contracts import parse_live_user_response


def test_live_user_response_fixture_is_strict() -> None:
    online = parse_live_user_response(
        {"status": "online", "username": "Alice", "rank": 3}
    )
    offline = parse_live_user_response({"status": "offline"})

    assert online.status == "online"
    assert online.rank == 3  # type: ignore[attr-defined]
    assert offline.status == "offline"
    with pytest.raises(ValidationError):
        parse_live_user_response({"status": "offline", "username": "Alice"})
    with pytest.raises(ValidationError):
        parse_live_user_response({"status": "online", "username": "Alice", "rank": "3"})


@pytest.mark.asyncio
async def test_live_user_client_uses_separate_scoped_endpoint() -> None:
    transport = AsyncMock()
    response = httpx.Response(
        200,
        json={"status": "online", "username": "Alice Smith", "rank": 4},
        request=httpx.Request(
            "GET", "http://fixture/api/v1/state/live-user/Alice%20Smith"
        ),
    )
    transport.get.return_value = response
    client = ApiGateClient("http://fixture", "fixture-key")
    client._client = transport  # type: ignore[assignment]

    result = await client.get_live_user("Alice Smith")

    assert result.status == "online"
    assert result.rank == 4  # type: ignore[attr-defined]
    transport.get.assert_awaited_once_with("/state/live-user/Alice%20Smith", params={})


@pytest.mark.asyncio
async def test_live_user_client_preserves_unavailable_as_http_503() -> None:
    transport = AsyncMock()
    response = httpx.Response(
        503,
        json={"detail": "live roster unavailable"},
        request=httpx.Request("GET", "http://fixture/api/v1/state/live-user/Alice"),
    )
    transport.get.return_value = response
    client = ApiGateClient("http://fixture", "fixture-key")
    client._client = transport  # type: ignore[assignment]

    with pytest.raises(httpx.HTTPStatusError):
        await client.get_live_user("Alice")
