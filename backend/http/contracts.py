"""Shared JSON response types for the workspace HTTP interface."""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, JsonValue


class StoredResponse(BaseModel):
    # Saved conversations and comparisons can contain fields from earlier releases.
    model_config = ConfigDict(extra="allow")


Item = TypeVar("Item")


class Items(BaseModel, Generic[Item]):
    items: list[Item]


SurfaceMessages = list[dict[str, JsonValue]]


class LotScore(BaseModel):
    matched: int
    total: int
    unavailable: int
    percent: float | None
