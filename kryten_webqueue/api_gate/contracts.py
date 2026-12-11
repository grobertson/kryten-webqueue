"""Strict response contracts consumed from kryten-api-gate."""

from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class _LiveUserContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LiveUserOnline(_LiveUserContractModel):
    status: Literal["online"]
    username: str = Field(min_length=1)
    rank: int = Field(ge=0)


class LiveUserOffline(_LiveUserContractModel):
    status: Literal["offline"]


LiveUserResponse: TypeAlias = Annotated[
    LiveUserOnline | LiveUserOffline, Field(discriminator="status")
]

_LIVE_USER_RESPONSE_ADAPTER: TypeAdapter[LiveUserResponse] = TypeAdapter(
    LiveUserResponse
)


def parse_live_user_response(payload: object) -> LiveUserResponse:
    """Validate the v1 response; malformed data never implies privilege."""

    return _LIVE_USER_RESPONSE_ADAPTER.validate_python(payload)


__all__ = [
    "LiveUserOffline",
    "LiveUserOnline",
    "LiveUserResponse",
    "parse_live_user_response",
]
