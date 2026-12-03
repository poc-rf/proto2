"""Validate and persist model settings exposed by the workspace."""

import os
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from backend.adapters.responses import configured_provider
from backend.errors import WorkspaceError

LLAMA_APP_URL = "http://127.0.0.1:9931/v1"


class Endpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["local", "inhouse"]
    protocol: Literal["openai_compatible"]
    base_url: str = Field(max_length=500)
    auth_ref: str | None = None


class Provider(Endpoint):
    provider_id: str
    enabled_models: list[str] = Field(max_length=100)


class ModelRef(BaseModel):
    provider_id: str
    model_id: str


class SettingsCommand(BaseModel):
    request_id: str
    expected_revision: int = Field(ge=0)
    providers: list[Provider] = Field(max_length=20)
    default_model: ModelRef | None


def get_settings(records) -> dict:
    saved = records.get("settings", "providers")
    if saved is not None:
        return saved
    model = os.getenv("PROTO2_AGENT_MODEL")
    configured_base = os.getenv("PROTO2_RESPONSES_BASE_URL")
    base = (configured_base or ("https://api.openai.com/v1" if model else LLAMA_APP_URL)).rstrip("/")
    provider_id = "llama-app" if base == LLAMA_APP_URL else "configured"
    provider_type = "local" if urlsplit(base).hostname in {"localhost", "127.0.0.1", "::1"} else "inhouse"
    return {
        "providers": [{
            "provider_id": provider_id, "type": provider_type, "base_url": base,
            "protocol": "openai_compatible", "auth_ref": None, "enabled_models": [model] if model else [],
        }],
        "default_model": {"provider_id": provider_id, "model_id": model} if model else None,
        "revision": 0,
    }


def select_provider(settings: dict, model: dict | None):
    selected = model or settings["default_model"]
    if selected:
        provider = next(
            (p for p in settings["providers"] if p["provider_id"] == selected["provider_id"]), None
        )
        if provider and selected["model_id"] in provider["enabled_models"]:
            try:
                return configured_provider(provider["base_url"], provider["auth_ref"]), selected["model_id"]
            except ValueError as error:
                raise WorkspaceError(422, "provider_invalid", str(error)) from error
    raise WorkspaceError(503, "model_required", "설정에서 사용할 모델을 선택하세요.")
