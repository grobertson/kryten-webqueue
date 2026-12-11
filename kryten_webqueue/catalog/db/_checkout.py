"""Durable owner-scoped chat quotes and guarded purchase transitions."""

import hashlib
import json
import time
from typing import TYPE_CHECKING, Any

CHECKOUT_SCHEMA = """
CREATE TABLE IF NOT EXISTS checkout_quotes (
    request_id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    owner_key TEXT NOT NULL,
    source_event TEXT NOT NULL,
    state TEXT NOT NULL,
    expires_at BIGINT NOT NULL,
    updated_at BIGINT NOT NULL,
    data TEXT NOT NULL,
    UNIQUE(owner_key, source_event)
);
CREATE UNIQUE INDEX IF NOT EXISTS checkout_one_active_owner ON checkout_quotes(owner_key)
WHERE state IN ('quoted', 'processing', 'charged', 'enqueue_pending', 'position_pending', 'refund_pending', 'review_required');
CREATE INDEX IF NOT EXISTS checkout_owner_history ON checkout_quotes(owner_key, updated_at);
ALTER TABLE queue_history ADD COLUMN checkout_request_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS checkout_history_request ON queue_history(checkout_request_id);
"""


def owner_key(actor) -> str:
    return hashlib.sha256(json.dumps(actor.owner_key).encode()).hexdigest()


def unpack(row: dict | None) -> dict | None:
    if not row:
        return None
    return {**row, "data": json.loads(row["data"])}


class _CheckoutMixin:
    if TYPE_CHECKING:

        async def _fetch_one(
            self, sql: str, params: list | None = None
        ) -> dict | None: ...
        async def _fetch_all(
            self, sql: str, params: list | None = None
        ) -> list[dict]: ...
        async def _execute(self, sql: str, params: list | None = None) -> Any: ...

    async def checkout_get(self, owner: str, code: str | None = None) -> dict | None:
        row = await self._fetch_one(
            "SELECT * FROM checkout_quotes WHERE owner_key = ?"
            + (" AND code = ?" if code else "")
            + " ORDER BY updated_at DESC, request_id DESC LIMIT 1",
            [owner, code] if code else [owner],
        )
        return unpack(row)

    async def checkout_by_event(self, owner: str, event_id: str) -> dict | None:
        return unpack(
            await self._fetch_one(
                "SELECT * FROM checkout_quotes WHERE owner_key = ? AND source_event = ?",
                [owner, event_id],
            )
        )

    async def checkout_create(self, quote: dict) -> bool:
        now = time.time_ns()
        # A confirmed purchase is never replaced by a new quote. The partial
        # unique index is the cross-process guard, including when requests race.
        await self._execute(
            "UPDATE checkout_quotes SET state = 'expired', updated_at = ? "
            "WHERE owner_key = ? AND state = 'quoted' AND expires_at <= ?",
            [now, quote["owner_key"], int(time.time())],
        )
        result = await self._execute(
            "INSERT INTO checkout_quotes "
            "(request_id, code, owner_key, source_event, state, expires_at, updated_at, data) "
            "VALUES (?, ?, ?, ?, 'quoted', ?, ?, ?) ON CONFLICT DO NOTHING",
            [
                quote["request_id"],
                quote["code"],
                quote["owner_key"],
                quote["source_event"],
                quote["expires_at"],
                now,
                json.dumps(quote["data"]),
            ],
        )
        return result.rowcount == 1

    async def checkout_transition(
        self, quote: dict, state: str, data: dict | None = None
    ) -> bool:
        now = time.time_ns()
        # The confirmation claim is the only transition with a time condition.
        expiry_guard = (
            " AND expires_at > ?"
            if quote["state"] == "quoted" and state == "processing"
            else ""
        )
        params = [
            state,
            now,
            json.dumps(quote["data"] if data is None else data),
            quote["request_id"],
            quote["owner_key"],
            quote["state"],
        ]
        if expiry_guard:
            params.append(int(time.time()))
        result = await self._execute(
            "UPDATE checkout_quotes SET state = ?, updated_at = ?, data = ? "
            "WHERE request_id = ? AND owner_key = ? AND state = ?" + expiry_guard,
            params,
        )
        if result.rowcount == 1:
            quote.update(state=state, updated_at=now)
            if data is not None:
                quote["data"] = data
            return True
        return False

    async def checkout_unfinished(self) -> list[dict]:
        rows = await self._fetch_all(
            "SELECT * FROM checkout_quotes WHERE state IN "
            "('processing', 'charged', 'enqueue_pending', 'position_pending', 'refund_pending') ORDER BY updated_at LIMIT 100"
        )
        return [value for row in rows if (value := unpack(row)) is not None]

    async def checkout_last_played(self, token: str, manifest: str) -> str | None:
        row = await self._fetch_one(
            "SELECT completed_at FROM play_completions WHERE media_type = 'cm' "
            "AND media_id IN (?, ?) ORDER BY completed_at DESC LIMIT 1",
            [token, manifest],
        )
        return str(row["completed_at"]) if row else None

    async def checkout_record_history(self, quote: dict) -> None:
        data = quote["data"]
        await self._execute(
            "INSERT INTO queue_history (username, friendly_token, title, tier, z_cost, checkout_request_id) "
            "VALUES (?, ?, ?, 'queue', ?, ?) ON CONFLICT DO NOTHING",
            [
                data["username"],
                data["item_token"],
                data["title"],
                data["cost_z"],
                quote["request_id"],
            ],
        )

    async def checkout_by_request(self, request_id: str) -> dict | None:
        return unpack(
            await self._fetch_one(
                "SELECT * FROM checkout_quotes WHERE request_id = ?", [request_id]
            )
        )
