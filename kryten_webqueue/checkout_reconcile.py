"""Operator-only recovery for a confirmed payment with a lost playlist receipt.

Run inside Webqueue's container with its mounted configuration. The operator
supplies an observed UID; this command never charges or adds another item.
"""

import argparse
import asyncio
import json

from .api_gate.client import ApiGateClient
from .catalog.db import Database
from .checkout import CheckoutService, public_quote
from .config import Config
from .queue.ordering import _now_playing_uid


async def reconcile(service: CheckoutService, request_id: str, uid: int) -> dict:
    quote = await service.db.checkout_by_request(request_id)
    if quote is None or quote["state"] != "review_required":
        raise ValueError("request must await enqueue reconciliation")
    if request_id in service.active_ids:
        raise ValueError("request is still active")
    data = quote["data"]
    payment = await service.api_gate.queue_spend_status(data["username"], request_id)
    if payment.get("status") != "charged" or payment.get("cost_z") != data["cost_z"]:
        raise ValueError("original confirmed payment could not be verified")
    playlist = await service.api_gate.get_playlist()
    entry = next((item for item in playlist if item.get("uid") == uid), None)
    if entry is None:
        raise ValueError("supplied UID is absent from the fresh playlist")
    media = entry.get("media", entry)
    if media.get("type") != "cm" or media.get("id") != data["manifest_url"]:
        raise ValueError("supplied UID does not identify the purchased media")
    claimed = await service.db.get_request_id_for_uid(uid)
    if claimed is not None and claimed != request_id:
        raise ValueError("supplied UID belongs to another payment")
    anchor = data.get("anchor_uid")
    if anchor not in {item.get("uid") for item in playlist}:
        anchor = await _now_playing_uid(service.api_gate, service.shadow)
    if anchor is None or anchor == uid:
        raise ValueError("safe FIFO anchor is unavailable")
    if not await service.db.checkout_transition(
        quote, "position_pending", {**data, "uid": uid, "anchor_uid": anchor}
    ):
        raise ValueError("request changed while reconciling")
    await service.fulfil(quote)
    return public_quote(await service.db.checkout_by_request(request_id))


async def run(args):
    from types import SimpleNamespace

    config = Config.from_file(args.config)
    db = Database(config)
    await db.connect()
    api = ApiGateClient(config.api_gate_url, config.api_gate_token)
    items = await db.get_shadow_items()

    async def insert_at(item, position):
        items.insert(position, item)
        await db.upsert_shadow_item({**item, "position": position})

    shadow = SimpleNamespace(items=items, now_playing=None, insert_at=insert_at)
    service = CheckoutService(db=db, api_gate=api, shadow=shadow, config=config)
    try:
        print(json.dumps(await reconcile(service, args.request_id, args.uid)))
    finally:
        await api.close()
        await db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--uid", required=True, type=int)
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
