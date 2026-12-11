from http.cookies import SimpleCookie
import json
from pathlib import Path
from types import SimpleNamespace

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from kryten_webqueue.auth.session import create_session_token, decode_session_token
from kryten_webqueue.config import Config
from kryten_webqueue.routes.auth import router as auth_router

CURRENT_KEY = "current-session-key-that-is-long-enough-123"
PREVIOUS_KEY = "previous-session-key-that-is-long-enough-12"
TTL_SECONDS = 720 * 60 * 60


class StubDatabase:
    async def verify_otp(self, username: str, code: str) -> bool:
        return username == "Alice" and code == "123456"


class StubGate:
    def __init__(self, user: dict | None):
        self.user = user
        self.live_lookups: list[str] = []

    async def get_user(self, username: str) -> dict | None:
        return self.user

    async def get_live_user(self, username: str):
        self.live_lookups.append(username)
        raise AssertionError("Login must not use the live-admin endpoint")


def auth_app(*, gate: StubGate | None = None, previous_keys: list[str] | None = None):
    app = FastAPI()
    app.state.config = SimpleNamespace(
        secret_key=CURRENT_KEY,
        session_previous_secret_keys=previous_keys or [],
        session_ttl_hours=720,
    )
    app.state.db = StubDatabase()
    app.state.api_gate = gate or StubGate({"username": "Alice", "rank": 3})
    app.include_router(auth_router)
    return app


def read_session_cookie(response) -> str:
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    return cookie["session"].value


def test_config_and_token_helper_default_to_720_hours() -> None:
    config = Config(
        secret_key=CURRENT_KEY,
        api_gate_token="gateway-token",
        mediacms_token="cms-token",
    )
    token = create_session_token("Alice", 1, CURRENT_KEY)
    payload = jwt.decode(token, CURRENT_KEY, algorithms=["HS256"])

    assert config.session_ttl_hours == 720
    assert payload["exp"] - payload["iat"] == TTL_SECONDS


def test_deployment_example_sets_720_hour_override() -> None:
    example_path = Path(__file__).parents[1] / "config.example.json"
    payload = json.loads(example_path.read_text(encoding="utf-8"))

    assert payload["session_ttl_hours"] == 720


def test_normal_login_aligns_jwt_and_cookie_expiry_without_live_admin_lookup() -> None:
    gate = StubGate({"username": "Alice", "rank": 3})
    response = TestClient(auth_app(gate=gate)).post(
        "/auth/otp/verify",
        json={"username": "Alice", "code": "123456"},
    )

    assert response.status_code == 200
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    assert cookie["session"]["max-age"] == str(TTL_SECONDS)
    assert cookie["session"]["httponly"] is True
    assert cookie["session"]["secure"] is True
    assert cookie["session"]["samesite"] == "strict"

    payload = jwt.decode(
        cookie["session"].value,
        CURRENT_KEY,
        algorithms=["HS256"],
    )
    assert payload["exp"] - payload["iat"] == TTL_SECONDS
    assert payload["rank"] == 3
    assert gate.live_lookups == []


def test_normal_login_still_falls_back_to_regular_rank_during_gateway_outage() -> None:
    class OutageGate(StubGate):
        async def get_user(self, username: str) -> dict | None:
            raise ConnectionError("Gateway unavailable")

    response = TestClient(auth_app(gate=OutageGate(None))).post(
        "/auth/otp/verify",
        json={"username": "Alice", "code": "123456"},
    )

    assert response.status_code == 200
    payload = jwt.decode(
        read_session_cookie(response),
        CURRENT_KEY,
        algorithms=["HS256"],
    )
    assert payload["rank"] == 1


def test_existing_24_hour_cookie_keeps_original_expiry_and_is_not_refreshed() -> None:
    token = create_session_token("Alice", 2, CURRENT_KEY, ttl_hours=24)
    original = decode_session_token(token, CURRENT_KEY)
    response = TestClient(auth_app()).get(
        "/auth/me",
        headers={"Cookie": f"session={token}"},
    )

    assert response.status_code == 200
    assert response.headers.get("set-cookie") is None
    assert decode_session_token(token, CURRENT_KEY) == original
    assert original["exp"] - original["iat"] == 24 * 60 * 60


def test_previous_signing_key_remains_valid_for_existing_cookie() -> None:
    token = create_session_token("Alice", 3, PREVIOUS_KEY)
    response = TestClient(auth_app(previous_keys=[PREVIOUS_KEY])).get(
        "/auth/me",
        headers={"Cookie": f"session={token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"username": "Alice", "rank": 3}


def test_new_login_is_signed_only_with_current_key_during_rotation() -> None:
    response = TestClient(auth_app(previous_keys=[PREVIOUS_KEY])).post(
        "/auth/otp/verify",
        json={"username": "Alice", "code": "123456"},
    )

    assert response.status_code == 200
    payload = decode_session_token(
        read_session_cookie(response),
        CURRENT_KEY,
        [PREVIOUS_KEY],
    )
    assert payload["sub"] == "Alice"
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(
            read_session_cookie(response),
            PREVIOUS_KEY,
            algorithms=["HS256"],
        )
