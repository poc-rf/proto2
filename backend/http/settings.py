"""Expose model discovery and revisioned provider settings."""

from fastapi import APIRouter

from backend.adapters.responses import configured_provider
from backend.adapters.storage import Store
from backend.errors import ProviderError, WorkspaceError
from backend.settings import Endpoint, SettingsCommand, get_settings, select_provider


def routes(store: Store) -> APIRouter:
    router = APIRouter(prefix="/api/settings/providers")

    @router.get("")
    def read_settings() -> dict:
        with store.transaction() as records:
            return get_settings(records)

    @router.post("/models")
    def discover(endpoint: Endpoint) -> dict:
        try:
            result = configured_provider(endpoint.base_url, endpoint.auth_ref).request("/models")
        except ValueError as error:
            raise WorkspaceError(422, "provider_invalid", str(error)) from error
        except ProviderError as error:
            if error.status in {404, 405, 501}:
                return {"status": "unsupported", "models": []}
            auth = error.status in {401, 403}
            raise WorkspaceError(
                502, "provider_auth_failed" if auth else "provider_unavailable", str(error)
            ) from error
        return {"status": "supported", "models": [
            {"id": item["id"], "label": item.get("name") or item["id"]} for item in (result.get("data") or [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]}

    @router.put("")
    def save_settings(payload: SettingsCommand) -> dict:
        command = payload.model_dump()
        with store.transaction(write=True) as records:
            if existing := records.replay("settings_requests", command):
                return existing["response"]
            previous = get_settings(records)
            if payload.expected_revision != previous["revision"]:
                raise WorkspaceError(409, "stale_revision", "설정이 변경됐습니다. 다시 조회하세요.")
            providers = command["providers"]
            if len({provider["provider_id"] for provider in providers}) != len(providers):
                raise WorkspaceError(422, "provider_invalid", "제공자 ID가 중복됩니다.")
            for provider in providers:
                try:
                    configured_provider(provider["base_url"], provider["auth_ref"])
                except ValueError as error:
                    raise WorkspaceError(422, "provider_invalid", str(error)) from error
            response = {
                "providers": providers, "default_model": command["default_model"],
                "revision": previous["revision"] + 1,
            }
            if payload.default_model:
                select_provider(response, command["default_model"])
            records.put("settings", "providers", response)
            records.remember("settings_requests", command, response=response)
            return response

    return router
