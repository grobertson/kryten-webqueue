import asyncio
import os
from urllib.parse import urlsplit
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from kryten.checkout import CheckoutActor, sign_context

from kryten_webqueue.catalog.db import Database
from kryten_webqueue.checkout import CheckoutService
from kryten_webqueue.config import (
    CheckoutConfig,
    Config,
    DatabaseConfig,
    PostgresConfig,
)

SECRET = "synthetic-checkout-test-key-" * 2


class Playback:
    def __init__(self):
        self.items = [{"uid": 1, "media": {"type": "cm", "id": "playing"}}]
        self.spends = {}
        self.balance = 1000
        self.add_calls = 0
        self.refunds = 0
        self.lose_spend_ack = False
        self.lose_add_ack = False
        self.cost = 100

    async def get_live_user(self, name):
        return SimpleNamespace(status="online", rank=1, username=name)

    async def get_playlist(self):
        return list(self.items)

    async def get_now_playing(self):
        return {"uid": 1, "type": "cm", "id": "playing"}

    async def queue_preview(self, **kwargs):
        return {"available": True, "cost_z": self.cost}

    async def queue_spend_status(self, username, request_id):
        return {
            "success": True,
            "status": "charged" if request_id in self.spends else "not_found",
            "cost_z": self.spends.get(request_id),
        }

    async def queue_spend(self, *, request_id, expected_cost_z, **kwargs):
        if self.cost != expected_cost_z:
            return {"success": False, "error_code": "price_changed"}
        if request_id not in self.spends:
            self.spends[request_id] = self.cost
            self.balance -= self.cost
        if self.lose_spend_ack:
            self.lose_spend_ack = False
            raise TimeoutError("committed spend response lost")
        return {"success": True, "cost_z": self.spends[request_id]}

    async def queue_refund(self, username, request_id, reason):
        cost = self.spends.pop(request_id)
        self.refunds += 1
        self.balance += cost
        return {"success": True, "refunded": cost}

    async def playlist_add(self, kind, media_id, **kwargs):
        self.add_calls += 1
        self.items.append({"uid": 42, "media": {"type": kind, "id": media_id}})
        if self.lose_add_ack:
            raise TimeoutError("enqueue succeeded but response lost")
        return {"success": True, "uid": 42}

    async def playlist_move(self, uid, anchor):
        item = next(i for i in self.items if i["uid"] == uid)
        self.items.remove(item)
        self.items.insert(
            next(i for i, row in enumerate(self.items) if row["uid"] == anchor) + 1,
            item,
        )
        return {"success": True}


@pytest.fixture(params=["monolith", "partitioned", "postgres"])
async def checkout(request, tmp_path, monkeypatch):
    monkeypatch.setenv("KRYTEN_CHECKOUT_SIGNING_SECRET", SECRET)
    cfg = Config(
        secret_key="synthetic",
        api_gate_token="synthetic",
        mediacms_token="synthetic",
        channel="Channel-Z",
        checkout=CheckoutConfig(enabled=True),
        catalog_recently_played_hide_days=0,
        database=DatabaseConfig(
            layout="monolith" if request.param == "postgres" else request.param,
            db_path=str(tmp_path / "mono.sqlite"),
            data_dir=str(tmp_path / "domains"),
        ),
    )
    if request.param == "postgres":
        dsn = os.environ.get("KRYTEN_CHECKOUT_STAGE_DSN")
        if not dsn:
            pytest.skip("disposable checkout_stage PostgreSQL DSN not configured")
        if urlsplit(dsn).path != "/checkout_stage":
            raise ValueError(
                "checkout tests require the disposable checkout_stage database"
            )
        cfg.database = DatabaseConfig(
            backend="postgres",
            postgres=PostgresConfig(dsn_env="KRYTEN_CHECKOUT_STAGE_DSN"),
        )
    db = Database(cfg)
    await db.connect()
    await db.run_migrations()
    if request.param == "postgres":
        await db.queue._execute(
            "TRUNCATE checkout_quotes, queue_history, spend_requests, queue_shadow"
        )
        await db.catalog._execute("TRUNCATE catalog CASCADE")
    target = db.catalog if db._domain_dispatch else db
    await target._execute(
        "INSERT INTO catalog (friendly_token, title, duration_sec, manifest_url) "
        "VALUES (?, ?, ?, ?)",
        ["film1", "Synthetic Film (1982)", 600, "https://media.invalid/film1.json"],
    )
    api = Playback()
    shadow = SimpleNamespace(
        items=[{"uid": 1, "media_type": "cm", "media_id": "playing"}],
        now_playing={"uid": 1},
        insert_at=AsyncMock(),
    )
    service = CheckoutService(db=db, api_gate=api, shadow=shadow, config=cfg)
    try:
        yield service, db, api
    finally:
        await service.close()
        await db.close()


async def call(service, operation, args, user="Alice", event_id=None):
    actor = CheckoutActor(
        username=user,
        bot="FaxHeadroom",
        domain="cytu.be",
        channel="Channel-Z",
        event_id=event_id or str(uuid4()),
        event_time=int(time.time()),
    )
    ticket = sign_context(SECRET, actor, operation, args)
    return await service.handle(operation, args, ticket)


async def quote(service, **kwargs):
    return await call(service, "quote_queue_item", {"item_token": "film1"}, **kwargs)


async def test_quote_confirm_and_concurrent_retries(checkout):
    service, db, api = checkout
    first = await quote(service, event_id="first")
    assert first["status"] == "quoted"
    assert first["cost_z"] == 100
    assert "balance" not in first and api.balance == 1000
    assert (await quote(service, event_id="first"))["code"] == first["code"]
    assert (
        await call(service, "confirm_queue_quote", {"code": first["code"]}, user="Bob")
    )["status"] == "not_found"
    await asyncio.gather(
        *(
            call(service, "confirm_queue_quote", {"code": first["code"]})
            for _ in range(12)
        )
    )
    await service.close()
    result = await call(service, "get_queue_request_status", {})
    assert result["status"] == "queued" and result["uid"] == 42
    assert api.balance == 900 and api.add_calls == 1
    assert (await call(service, "confirm_queue_quote", {"code": first["code"]}))[
        "status"
    ] == "queued"
    assert (await quote(service))["status"] == "already_queued"
    assert api.balance == 900


async def test_cancel_expiry_and_price_change_do_not_charge(checkout):
    service, db, api = checkout
    first = await quote(service)
    assert (await call(service, "cancel_queue_quote", {"code": first["code"]}))[
        "status"
    ] == "cancelled"
    assert (await call(service, "confirm_queue_quote", {"code": first["code"]}))[
        "status"
    ] == "cancelled"
    second = await quote(service)
    target = db.queue if db._domain_dispatch else db
    await target._execute(
        "UPDATE checkout_quotes SET expires_at = ? WHERE request_id = ?",
        [int(time.time()) - 1, second["request_id"]],
    )
    assert (await call(service, "confirm_queue_quote", {"code": second["code"]}))[
        "status"
    ] == "expired"
    third = await quote(service)
    api.cost = 110
    await call(service, "confirm_queue_quote", {"code": third["code"]})
    await service.close()
    assert (await call(service, "get_queue_request_status", {}))[
        "error_code"
    ] == "price_changed"
    assert api.balance == 1000 and api.add_calls == 0


async def test_lost_spend_response_recovers_without_second_debit(checkout):
    service, db, api = checkout
    first = await quote(service)
    api.lose_spend_ack = True
    await call(service, "confirm_queue_quote", {"code": first["code"]})
    await service.close()
    assert api.balance == 900 and api.add_calls == 0
    restarted = CheckoutService(
        db=db, api_gate=api, shadow=service.shadow, config=service.config
    )
    await restarted.recover()
    await restarted.close()
    assert (await call(restarted, "get_queue_request_status", {}))["status"] == "queued"
    assert api.balance == 900 and api.add_calls == 1


async def test_lost_enqueue_ack_never_blindly_adds_or_refunds(checkout):
    service, db, api = checkout
    first = await quote(service)
    api.lose_add_ack = True
    await call(service, "confirm_queue_quote", {"code": first["code"]})
    await service.close()
    assert (await call(service, "get_queue_request_status", {}))[
        "status"
    ] == "enqueue_pending"
    restarted = CheckoutService(
        db=db, api_gate=api, shadow=service.shadow, config=service.config
    )
    await restarted.recover()
    assert (await call(restarted, "get_queue_request_status", {}))[
        "status"
    ] == "review_required"
    assert api.balance == 900 and api.add_calls == 1 and api.refunds == 0


async def test_untrusted_or_wrong_operation_context_rejected(checkout):
    service, db, api = checkout
    actor = CheckoutActor(
        username="Alice",
        bot="FaxHeadroom",
        domain="cytu.be",
        channel="Channel-Z",
        event_id="test",
        event_time=int(time.time()),
    )
    ticket = sign_context(SECRET, actor, "search_library", {"query": "Synthetic"})
    with pytest.raises(ValueError):
        await service.handle("quote_queue_item", {"item_token": "film1"}, ticket)
    assert api.balance == 1000


async def test_operator_reconciles_observed_uid_without_spending_again(checkout):
    from kryten_webqueue.checkout_reconcile import reconcile

    service, db, api = checkout
    first = await quote(service)
    api.lose_add_ack = True
    await call(service, "confirm_queue_quote", {"code": first["code"]})
    await service.close()
    await service.recover()
    with pytest.raises(ValueError, match="absent"):
        await reconcile(service, first["request_id"], 999)
    result = await reconcile(service, first["request_id"], 42)
    assert result["status"] == "queued"
    assert api.balance == 900 and api.add_calls == 1


async def test_recovery_does_not_take_over_an_active_worker(checkout):
    service, db, api = checkout
    first = await quote(service)
    owner_quote = await db.checkout_by_request(first["request_id"])
    await db.checkout_transition(owner_quote, "enqueue_pending")
    service.active_ids.add(first["request_id"])
    try:
        await service.recover()
        assert (await db.checkout_by_request(first["request_id"]))[
            "state"
        ] == "enqueue_pending"
    finally:
        service.active_ids.discard(first["request_id"])
