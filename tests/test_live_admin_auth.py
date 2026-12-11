from types import SimpleNamespace

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from kryten_webqueue.auth import session as session_module
from kryten_webqueue.auth.session import (
    create_session_token,
    get_current_user,
    require_admin,
)

SECRET = "live-admin-secret-key-that-is-long-123"


class StubLiveUserGate:
    def __init__(self, *responses: object):
        self.responses = list(responses)
        self.usernames: list[str] = []

    async def get_live_user(self, username: str) -> object:
        self.usernames.append(username)
        if not self.responses:
            raise AssertionError("Unexpected live-user lookup")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def admin_app(gate: StubLiveUserGate) -> FastAPI:
    app = FastAPI()
    app.state.config = SimpleNamespace(
        secret_key=SECRET,
        session_previous_secret_keys=[],
    )
    app.state.api_gate = gate

    @app.get("/protected")
    async def protected(user: dict = Depends(require_admin)):
        return user

    @app.get("/ordinary")
    async def ordinary(user: dict = Depends(get_current_user)):
        return user

    return app


def client_for(app: FastAPI, *, rank: int = 3) -> TestClient:
    return TestClient(
        app,
        cookies={"session": create_session_token("Alice", rank, SECRET)},
    )


def test_cookie_rank_below_three_does_not_trigger_live_lookup() -> None:
    gate = StubLiveUserGate()
    response = client_for(admin_app(gate), rank=2).get("/protected")

    assert response.status_code == 403
    assert gate.usernames == []


@pytest.mark.parametrize(
    "live_result",
    [
        {"status": "offline"},
        {"status": "online", "username": "Alice", "rank": 2},
        {"status": "online", "username": "Bob", "rank": 5},
        {"status": "online", "username": "Alice", "rank": "3"},
        {"status": "online", "username": "Alice", "rank": 3, "extra": True},
        {"status": "unavailable"},
        None,
    ],
)
def test_live_admin_failures_and_malformed_results_are_denied(
    live_result: object,
) -> None:
    gate = StubLiveUserGate(live_result)
    response = client_for(admin_app(gate)).get("/protected")

    assert response.status_code == 403
    assert gate.usernames == ["Alice"]


def test_live_admin_lookup_outage_is_denied_without_negative_cache() -> None:
    gate = StubLiveUserGate(
        httpx.ReadTimeout("Gateway timeout"),
        httpx.ConnectError("Gateway down"),
    )
    client = client_for(admin_app(gate))

    assert client.get("/protected").status_code == 403
    assert client.get("/protected").status_code == 403
    assert gate.usernames == ["Alice", "Alice"]


def test_live_admin_grant_uses_positive_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = iter((100.0, 129.0))
    monkeypatch.setattr(session_module, "monotonic", lambda: next(clock))
    gate = StubLiveUserGate(
        {"status": "online", "username": "alice", "rank": 3},
    )
    app = admin_app(gate)
    client = client_for(app)

    assert client.get("/protected").status_code == 200
    assert client.get("/protected").status_code == 200
    assert gate.usernames == ["Alice"]
    assert app.state.live_admin_grants["alice"] == 130.0


@pytest.mark.parametrize(
    "replacement",
    [
        {"status": "offline"},
        {"status": "online", "username": "Alice", "rank": 2},
        httpx.ReadError("Gateway unavailable"),
        {"status": "online", "username": "Alice", "rank": 3, "unexpected": True},
    ],
)
def test_expired_positive_grant_never_falls_back_when_privilege_is_lost(
    monkeypatch: pytest.MonkeyPatch,
    replacement: object,
) -> None:
    clock = iter((0.0, 30.1))
    monkeypatch.setattr(session_module, "monotonic", lambda: next(clock))
    gate = StubLiveUserGate(
        {"status": "online", "username": "Alice", "rank": 4},
        replacement,
    )
    client = client_for(admin_app(gate))

    assert client.get("/protected").status_code == 200
    assert client.get("/protected").status_code == 403
    assert gate.usernames == ["Alice", "Alice"]


def test_ordinary_signed_in_route_still_works_during_live_lookup_outage() -> None:
    gate = StubLiveUserGate(httpx.ConnectError("Gateway down"))
    response = client_for(admin_app(gate)).get("/ordinary")

    assert response.status_code == 200
    assert response.json() == {"username": "Alice", "rank": 3}
    assert gate.usernames == []


def test_live_admin_positive_cache_bound_is_at_most_thirty_seconds() -> None:
    assert 0 < session_module.LIVE_ADMIN_CACHE_SECONDS <= 30
