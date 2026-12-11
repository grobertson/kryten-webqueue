from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
import logging
from time import monotonic

import jwt
from fastapi import HTTPException, Request

from ..api_gate.contracts import LiveUserOnline, parse_live_user_response

logger = logging.getLogger(__name__)

LIVE_ADMIN_CACHE_SECONDS = 30.0


def create_session_token(
    username: str, rank: int, secret_key: str, ttl_hours: int = 720
) -> str:
    issued_at = datetime.now(UTC)
    payload = {
        "sub": username,
        "rank": rank,
        "iat": issued_at,
        "exp": issued_at + timedelta(hours=ttl_hours),
    }
    return jwt.encode(payload, secret_key, algorithm="HS256")


def decode_session_token(
    token: str,
    secret_key: str,
    previous_secret_keys: Iterable[str] = (),
) -> dict:
    """Decode a session JWT, allowing bounded verification-only key rotation."""
    for key in (secret_key, *previous_secret_keys):
        try:
            return jwt.decode(token, key, algorithms=["HS256"])
        except jwt.InvalidSignatureError:
            continue
    raise jwt.InvalidSignatureError("Session token signature did not match any key")


async def get_current_user(request: Request) -> dict:
    """FastAPI dependency: extract user from session cookie."""
    token = request.cookies.get("session")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    config = request.app.state.config
    try:
        payload = decode_session_token(
            token, config.secret_key, config.session_previous_secret_keys
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid session")
    return {"username": payload["sub"], "rank": payload["rank"]}


async def has_live_admin_privilege(request: Request, user: dict) -> bool:
    """Check a session's rank against the current, scoped Gateway roster.

    Only successful grants are cached, for at most 30 seconds. Expired grants
    are never reused if a refresh fails or returns an ineligible identity.
    """

    rank = user.get("rank")
    username = user.get("username")
    if (
        not isinstance(username, str)
        or not username
        or not isinstance(rank, (int, float))
        or isinstance(rank, bool)
        or rank < 3
    ):
        return False

    cache = getattr(request.app.state, "live_admin_grants", None)
    if not isinstance(cache, dict):
        cache = {}
        request.app.state.live_admin_grants = cache

    cache_key = username.casefold()
    cached_until = cache.get(cache_key)
    if isinstance(cached_until, float) and cached_until > monotonic():
        return True
    cache.pop(cache_key, None)

    try:
        api_gate = request.app.state.api_gate
        live_user = parse_live_user_response(await api_gate.get_live_user(username))
    except Exception as exc:  # noqa: BLE001 - auth failures must fail closed
        logger.warning(
            "Live admin authorization lookup failed for %s (%s)",
            username,
            type(exc).__name__,
        )
        return False

    if (
        not isinstance(live_user, LiveUserOnline)
        or live_user.username.casefold() != cache_key
        or live_user.rank < 3
    ):
        return False

    cache[cache_key] = monotonic() + LIVE_ADMIN_CACHE_SECONDS
    return True


async def require_admin(request: Request) -> dict:
    """FastAPI dependency: require a current Gateway-confirmed rank >= 3."""

    user = await get_current_user(request)
    if not await has_live_admin_privilege(request, user):
        raise HTTPException(status_code=403, detail="Admin required")
    return user
