"""Optional Webqueue NATS command consumer, using the ecosystem client."""

import asyncio
import logging

from kryten import KrytenClient  # type: ignore[import-untyped]

from .checkout import CheckoutService

logger = logging.getLogger(__name__)


class CheckoutCommands:
    def __init__(self, service: CheckoutService):
        self.service = service
        self.recovery_task = None
        cfg = service.config
        if len(cfg.checkout.signing_secret.encode()) < 32:
            raise ValueError("checkout signing secret is missing or too short")
        self.client = KrytenClient(
            {
                "nats": {"servers": cfg.checkout.nats_servers},
                "channels": [{"domain": cfg.checkout.domain, "channel": cfg.channel}],
                "service": {
                    "name": "webqueue",
                    "enable_lifecycle": True,
                    "enable_heartbeat": True,
                    "enable_discovery": True,
                },
            }
        )

    async def start(self):
        await self.client.connect()
        await self.client.subscribe_request_reply(
            "kryten.webqueue.command", self.handle
        )
        await self.service.recover()
        self.recovery_task = asyncio.create_task(self.recovery_loop())

    async def handle(self, request: dict) -> dict:
        command = request.get("command", "")
        result = {"service": "webqueue", "command": command, "success": False}
        try:
            if set(request) != {"command", "arguments", "actor_context"}:
                raise ValueError("invalid checkout command")
            data = await self.service.handle(
                command, request["arguments"], request["actor_context"]
            )
            return {**result, "success": True, "data": data}
        except ValueError:
            return {**result, "error": "invalid_checkout_request"}
        except Exception:
            logger.exception("Webqueue checkout command failed: %s", command)
            return {**result, "error": "checkout_unavailable"}

    async def recovery_loop(self):
        while True:
            await asyncio.sleep(10)
            try:
                await self.service.recover()
            except Exception:
                logger.exception("Checkout recovery pass failed")

    async def close(self):
        if self.recovery_task is not None:
            self.recovery_task.cancel()
            await asyncio.gather(self.recovery_task, return_exceptions=True)
        await self.client.disconnect()
        await self.service.close()
