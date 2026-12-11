from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from kryten_webqueue.auth.session import create_session_token
from kryten_webqueue.routes.catalog import router as catalog_router
from kryten_webqueue.routes.pages import router as pages_router

SECRET = "synthetic-gateway-token"


class StubLiveUserGate:
    def __init__(self, response: object):
        self.response = response
        self.usernames: list[str] = []

    async def get_live_user(self, username: str) -> object:
        self.usernames.append(username)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class StubCatalog:
    def __init__(self) -> None:
        self.browse_calls: list[dict] = []
        self.search_calls: list[dict] = []
        self.admin_item_calls = 0
        self.public_item_calls = 0

    async def browse(self, **kwargs):
        self.browse_calls.append(kwargs)
        return [
            {
                "friendly_token": "visible",
                "title": "Visible",
                "duration_sec": 600,
            }
        ]

    async def browse_count(self, **kwargs):
        return 1

    async def search(self, query, **kwargs):
        self.search_calls.append({"query": query, **kwargs})
        return [
            {
                "friendly_token": "visible",
                "title": "Visible",
                "duration_sec": 600,
            }
        ]

    async def search_count(self, query, **kwargs):
        return 1

    async def get_categories(self, **kwargs):
        return []

    async def get_tags(self, **kwargs):
        return []

    async def get_item(self, friendly_token):
        self.public_item_calls += 1
        return {
            "friendly_token": friendly_token,
            "title": "Public Item",
            "duration_sec": 600,
        }

    async def get_item_admin(self, friendly_token):
        self.admin_item_calls += 1
        return {
            "friendly_token": friendly_token,
            "title": "Privileged Item",
            "duration_sec": 600,
        }

    async def is_blackout(self, friendly_token):
        return True

    async def get_item_facets(self, friendly_token):
        return {}

    async def watchlist_get(self, username, page=1):
        return []

    async def watchlist_count(self, username):
        return 0


def route_app(
    *, gate_response: object, include_pages: bool
) -> tuple[FastAPI, StubCatalog]:
    app = FastAPI()
    db = StubCatalog()
    app.state.config = SimpleNamespace(
        secret_key=SECRET,
        session_previous_secret_keys=[],
        catalog_recently_played_hide_days=21,
        mediacms_url="https://mediacms.example.test",
    )
    app.state.db = db
    app.state.cover_art = None
    app.state.api_gate = StubLiveUserGate(gate_response)
    app.include_router(pages_router if include_pages else catalog_router)
    return app, db


def signed_client(app: FastAPI, *, rank: int = 3) -> TestClient:
    return TestClient(
        app,
        cookies={"session": create_session_token("Alice", rank, SECRET)},
    )


@pytest.mark.parametrize("operation", ["browse", "search"])
def test_catalog_api_keeps_normal_catalog_on_live_lookup_outage(
    operation: str,
) -> None:
    app, db = route_app(
        gate_response=httpx.ConnectError("Gateway down"),
        include_pages=False,
    )
    client = signed_client(app)

    if operation == "browse":
        response = client.get("/catalog/browse", params={"show_hidden": 1})
        call = db.browse_calls[0]
    else:
        response = client.get(
            "/catalog/search",
            params={"q": "visible", "show_hidden": 1},
        )
        call = db.search_calls[0]

    assert response.status_code == 200
    assert call["show_hidden"] is False
    assert call["recently_played_days"] == 21


def test_catalog_api_applies_live_admin_visibility_only_after_confirmation() -> None:
    app, db = route_app(
        gate_response={"status": "online", "username": "Alice", "rank": 3},
        include_pages=False,
    )
    response = signed_client(app).get(
        "/catalog/browse",
        params={"show_hidden": 1},
    )

    assert response.status_code == 200
    assert db.browse_calls[0]["show_hidden"] is True
    assert db.browse_calls[0]["recently_played_days"] == 0


@pytest.mark.parametrize(
    "path", ["/catalog/browse?show_hidden=1", "/catalog/search?q=visible&show_hidden=1"]
)
def test_catalog_pages_hide_privileged_ui_and_data_on_live_lookup_outage(
    path: str,
) -> None:
    app, db = route_app(
        gate_response=httpx.ReadTimeout("Gateway timeout"),
        include_pages=True,
    )
    response = signed_client(app).get(path)

    assert response.status_code == 200
    call = db.browse_calls[0] if "/browse" in path else db.search_calls[0]
    assert call["show_hidden"] is False
    assert call["recently_played_days"] == 21
    assert 'href="/admin"' not in response.text
    assert "Show hidden items?" not in response.text
    assert "Queue as Admin" not in response.text


def test_catalog_detail_uses_non_admin_view_after_privilege_loss() -> None:
    app, db = route_app(
        gate_response={"status": "offline"},
        include_pages=True,
    )
    response = signed_client(app).get("/catalog/item/hidden")

    assert response.status_code == 200
    assert db.public_item_calls == 1
    assert db.admin_item_calls == 0
    assert "Privileged Item" not in response.text
    assert "Queue as Admin" not in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/admin/playlists",
        "/admin/schedules",
        "/admin/queue-mgmt",
        "/admin/promos",
        "/admin/motd",
        "/admin/media",
    ],
)
def test_all_rendered_admin_pages_deny_demoted_sessions(path: str) -> None:
    app, _ = route_app(
        gate_response={"status": "online", "username": "Alice", "rank": 2},
        include_pages=True,
    )
    response = signed_client(app).get(path, follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/auth/login"


@pytest.mark.parametrize(
    "path", ["/queue", "/race", "/user/dashboard", "/link", "/feedback"]
)
def test_rendered_signed_in_pages_hide_admin_navigation_on_outage(path: str) -> None:
    app, _ = route_app(
        gate_response=httpx.ConnectError("Gateway down"),
        include_pages=True,
    )
    response = signed_client(app).get(path)

    assert response.status_code == 200
    assert 'href="/admin"' not in response.text
