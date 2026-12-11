"""Webqueue-owned chat checkout; models never execute this state machine."""

import asyncio
import hashlib
import json
import logging
import secrets
import time
from uuid import uuid4

from kryten.checkout import validate_arguments, verify_context  # type: ignore[import-untyped]

from .catalog.db._catalog import HIDDEN_CATEGORY_NAMES, HIDDEN_TAG_NAMES
from .catalog.db._checkout import owner_key
from .queue.ordering import (
    _last_pay_uid,
    _now_playing_uid,
    _queue_lock,
    _shadow_index_after_uid,
)
from .routes.queue import _queue_locked

logger = logging.getLogger(__name__)
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def fingerprint(item: dict) -> str:
    return hashlib.sha256(
        json.dumps(
            [item["friendly_token"], item["manifest_url"], item["duration_sec"]]
        ).encode()
    ).hexdigest()


def public_item(item: dict) -> dict:
    return {
        "item_token": item["friendly_token"],
        "title": str(item["title"])[:120],
        "duration_sec": item.get("duration_sec"),
    }


def public_quote(quote: dict | None) -> dict:
    if quote is None:
        return {"status": "not_found"}
    data = quote["data"]
    status = quote["state"]
    if status == "quoted" and quote["expires_at"] <= int(time.time()):
        status = "expired"
    result = {
        "status": status,
        "request_id": quote["request_id"],
        "title": data["title"],
        "cost_z": data["cost_z"],
        "code": quote["code"],
        "expires_at": quote["expires_at"],
    }
    for key in ("uid", "error_code"):
        if key in data:
            result[key] = data[key]
    return result


class CheckoutService:
    def __init__(self, *, db, api_gate, shadow, config):
        self.db = db
        self.api_gate = api_gate
        self.shadow = shadow
        self.config = config
        self.tasks: set[asyncio.Task] = set()
        self.active_ids: set[str] = set()

    async def handle(self, operation: str, arguments: dict, ticket: str) -> dict:
        args = validate_arguments(operation, arguments)
        cfg = self.config.checkout
        actor = verify_context(
            cfg.signing_secret,
            ticket,
            operation,
            args,
            domain=cfg.domain,
            channel=self.config.channel,
            bot=cfg.bot,
        )
        # Registration and presence are refreshed at the owner boundary too.
        user = await self.api_gate.get_live_user(actor.username)
        if (
            user.status != "online"
            or user.rank < 1
            or user.username.casefold() != actor.username.casefold()
        ):
            return {
                "status": "unavailable",
                "error_code": "registered_live_user_required",
            }
        owner = owner_key(actor)
        if operation == "search_library":
            items = await self.db.search(
                args["query"].strip(),
                per_page=6,
                show_hidden=False,
                min_duration_sec=0,
                recently_played_days=self.config.catalog_recently_played_hide_days,
            )
            return {
                "status": "ok",
                "items": [public_item(item) for item in items],
                "has_more": len(items) == 6,
            }
        if operation == "quote_queue_item":
            return await self.quote(actor, owner, args["item_token"])
        quote = await self.db.checkout_get(owner, args.get("code"))
        if operation == "get_queue_request_status":
            return public_quote(quote)
        if quote is None:
            return public_quote(None)
        if quote["state"] == "quoted" and quote["expires_at"] <= int(time.time()):
            await self.db.checkout_transition(quote, "expired")
        if operation == "cancel_queue_quote":
            if quote["state"] == "quoted":
                await self.db.checkout_transition(quote, "cancelled")
            return public_quote(await self.db.checkout_get(owner, quote["code"]))
        if quote["state"] == "quoted":
            if await self.db.checkout_transition(quote, "processing"):
                self._start(quote)
        return public_quote(await self.db.checkout_get(owner, quote["code"]))

    async def visible_item(self, token: str) -> dict | None:
        item = await self.db.get_item(token)  # Includes reserved and blackout rules.
        if not item or not item.get("duration_sec") or not item.get("manifest_url"):
            return None
        facets = await self.db.get_item_facets(token)
        if set(facets.get("tags", [])) & set(HIDDEN_TAG_NAMES):
            return None
        if {c["name"] for c in facets.get("categories", [])} & set(
            HIDDEN_CATEGORY_NAMES
        ):
            return None
        # Apply the same recent-play window as the public catalog.
        if self.config.catalog_recently_played_hide_days > 0:
            stamp = await self.db.checkout_last_played(token, item["manifest_url"])
            if stamp:
                from datetime import datetime, timezone

                dt = (
                    stamp
                    if isinstance(stamp, datetime)
                    else datetime.fromisoformat(str(stamp))
                )
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (
                    time.time() - dt.timestamp()
                    < self.config.catalog_recently_played_hide_days * 86400
                ):
                    return None
        return item

    async def already_present(self, item: dict) -> dict | None:
        # Always use fresh state, never stale shadow evidence for charging.
        playlist = await self.api_gate.get_playlist()
        for entry in playlist:
            media = entry.get("media", entry)
            if media.get("type", media.get("media_type")) == "cm" and media.get(
                "id", media.get("media_id")
            ) in (item["manifest_url"], item["friendly_token"]):
                return {
                    "status": "already_queued",
                    "title": str(item["title"])[:120],
                    "uid": entry.get("uid"),
                    "charged": False,
                }
        now = await self.api_gate.get_now_playing()
        media = now.get("media", now)
        if media.get("type") == "cm" and media.get("id") in (
            item["manifest_url"],
            item["friendly_token"],
        ):
            return {
                "status": "already_playing",
                "title": str(item["title"])[:120],
                "charged": False,
            }
        return None

    async def quote(self, actor, owner: str, token: str) -> dict:
        existing = await self.db.checkout_by_event(owner, actor.event_id)
        if existing:
            return public_quote(existing)
        item = await self.visible_item(token)
        if not item:
            return {"status": "unavailable", "error_code": "item_unavailable"}
        present = await self.already_present(item)
        if present:
            return present
        if await _queue_locked(self.db):
            return {"status": "unavailable", "error_code": "queue_locked"}
        preview = await self.api_gate.queue_preview(
            username=actor.username, duration_sec=item["duration_sec"], tier="queue"
        )
        if (
            not preview.get("available", False)
            or type(preview.get("cost_z")) is not int
        ):
            return {
                "status": "unavailable",
                "error_code": preview.get("error_code", "pricing_unavailable"),
            }
        quote = {
            "request_id": str(uuid4()),
            "owner_key": owner,
            "source_event": actor.event_id,
            "expires_at": int(time.time()) + 120,
            "data": {
                **public_item(item),
                "username": actor.username,
                "manifest_url": item["manifest_url"],
                "fingerprint": fingerprint(item),
                "cost_z": preview["cost_z"],
            },
        }
        # Collisions are harmless: the database owns code and active-owner uniqueness.
        for _ in range(5):
            quote["code"] = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
            while not any(c.isdigit() for c in quote["code"]):
                quote["code"] = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
            if await self.db.checkout_create(quote):
                return public_quote(await self.db.checkout_get(owner, quote["code"]))
            active = await self.db.checkout_get(owner)
            if active and public_quote(active)["status"] not in (
                "cancelled",
                "expired",
                "failed",
                "queued",
                "refunded",
            ):
                return {**public_quote(active), "existing_request": True}
        return {"status": "unavailable", "error_code": "quote_busy"}

    def _start(self, quote: dict) -> None:
        if quote["request_id"] in self.active_ids:
            return
        self.active_ids.add(quote["request_id"])
        task = asyncio.create_task(self.fulfil(quote))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        task.add_done_callback(lambda _: self.active_ids.discard(quote["request_id"]))

    async def fulfil(self, quote: dict) -> None:
        """Record each boundary before dispatch; never blindly repeat playlist.add."""
        try:
            async with _queue_lock:
                data = quote["data"]
                if quote["state"] == "processing":
                    payment = await self.api_gate.queue_spend_status(
                        data["username"], quote["request_id"]
                    )
                    if payment.get("success") is not True:
                        raise ValueError("payment status is unavailable")
                    if payment["status"] == "refunded":
                        await self.db.checkout_transition(quote, "refunded")
                        return
                    charged = payment["status"] == "charged"
                    item = await self.visible_item(data["item_token"])
                    error = None
                    if (
                        not item
                        or fingerprint(item) != data["fingerprint"]
                        or await _queue_locked(self.db)
                    ):
                        error = "item_or_policy_changed"
                    elif await self.already_present(item):
                        error = "already_queued_no_charge"
                    anchor = _last_pay_uid(self.shadow) or await _now_playing_uid(
                        self.api_gate, self.shadow
                    )
                    if anchor is None:
                        error = error or "queue_position_unavailable"
                    if error:
                        data = {**data, "error_code": error}
                        if charged:
                            await self.refund(quote, data)
                        else:
                            await self.db.checkout_transition(quote, "failed", data)
                        return
                    data = {**data, "anchor_uid": anchor}
                    if not charged:
                        result = await self.api_gate.queue_spend(
                            username=data["username"],
                            duration_sec=data["duration_sec"],
                            tier="queue",
                            request_id=quote["request_id"],
                            expected_cost_z=data["cost_z"],
                        )
                        if not result.get("success", True):
                            await self.db.checkout_transition(
                                quote,
                                "failed",
                                {
                                    **data,
                                    "error_code": result.get(
                                        "error_code", "spend_rejected"
                                    ),
                                },
                            )
                            return
                        if result.get("cost_z") != data["cost_z"]:
                            raise ValueError(
                                "economy did not acknowledge the quoted price"
                            )
                    elif payment.get("cost_z") != data["cost_z"]:
                        raise ValueError("stored payment does not match quote")
                    if not await self.db.checkout_transition(quote, "charged", data):
                        return
                if quote["state"] == "refund_pending":
                    await self.refund(quote, data)
                    return
                if quote["state"] == "charged":
                    item = await self.visible_item(data["item_token"])
                    if (
                        not item
                        or fingerprint(item) != data["fingerprint"]
                        or await _queue_locked(self.db)
                        or await self.already_present(item)
                    ):
                        await self.refund(
                            quote, {**data, "error_code": "availability_changed"}
                        )
                        return
                    # A restart after this write is ambiguous unless an observed UID
                    # was persisted. Keep the payment pending for owner reconciliation.
                    if not await self.db.checkout_transition(quote, "enqueue_pending"):
                        return
                    result = await self.api_gate.playlist_add(
                        "cm", data["manifest_url"], position="end"
                    )
                    uid = result.get("uid")
                    if not result.get("success", False) or type(uid) is not int:
                        raise ValueError("queue insertion has no observed UID")
                    data = {**data, "uid": uid}
                    await self.db.checkout_transition(quote, "position_pending", data)
                if quote["state"] == "position_pending":
                    uid = data["uid"]
                    moved = await self.api_gate.playlist_move(uid, data["anchor_uid"])
                    if moved.get("success") is False:
                        raise ValueError("queue positioning not acknowledged")
                    observed = False
                    for _ in range(10):
                        playlist = await self.api_gate.get_playlist()
                        uids = [entry.get("uid") for entry in playlist]
                        if (
                            uid in uids
                            and data["anchor_uid"] in uids
                            and uids.index(uid) == uids.index(data["anchor_uid"]) + 1
                        ):
                            observed = True
                            break
                        await asyncio.sleep(0.3)
                    if not observed:
                        raise ValueError("queue position not observed")
                    await self.db.save_spend_request(
                        quote["request_id"],
                        username=data["username"],
                        uid=uid,
                        friendly_token=data["item_token"],
                        tier="queue",
                        z_cost=data["cost_z"],
                    )
                    shadow_item = {
                        "uid": uid,
                        "title": data["title"],
                        "media_type": "cm",
                        "media_id": data["manifest_url"],
                        "duration_sec": data["duration_sec"],
                        "is_pay": True,
                        "paid_by": data["username"],
                        "tier": "queue",
                        "z_cost": data["cost_z"],
                        "schedule_id": None,
                    }
                    if not any(i.get("uid") == uid for i in self.shadow.items):
                        await self.shadow.insert_at(
                            shadow_item,
                            _shadow_index_after_uid(self.shadow, data["anchor_uid"]),
                        )
                    await self.db.checkout_record_history(quote)
                    await self.db.checkout_transition(quote, "queued", data)
        except Exception:
            # Unknown payment outcome is safe to replay by the stable request ID.
            # Unknown queue outcome is deliberately NOT retried or auto-refunded.
            logger.exception(
                "Checkout requires reconciliation: request=%s stage=%s",
                quote["request_id"],
                quote["state"],
            )

    async def refund(self, quote: dict, data: dict) -> None:
        if quote["state"] != "refund_pending":
            if not await self.db.checkout_transition(quote, "refund_pending", data):
                return
        result = await self.api_gate.queue_refund(
            data["username"], quote["request_id"], "checkout_cancelled_before_enqueue"
        )
        if (
            result.get("success") is not True
            or result.get("refunded") != data["cost_z"]
        ):
            raise ValueError("refund not acknowledged")
        await self.db.checkout_transition(quote, "refunded", data)

    async def recover(self) -> None:
        for quote in await self.db.checkout_unfinished():
            if quote["request_id"] in self.active_ids:
                continue
            if quote["state"] == "enqueue_pending":
                await self.db.checkout_transition(quote, "review_required")
            elif (
                time.time_ns() - quote["updated_at"] < 300_000_000_000
                or quote["state"] == "position_pending"
            ):
                self._start(quote)
            else:
                await self.db.checkout_transition(quote, "review_required")

    async def close(self) -> None:
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)
