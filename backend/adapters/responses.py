"""Call a configured Open Responses endpoint and retain the tool-call context locally."""

import json
import os
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


from backend.errors import ProviderError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class ResponsesProvider:
    base_url: str
    token: str = ""

    def request(self, path: str, payload: dict | None = None) -> dict:
        request = Request(
            self.base_url.rstrip("/") + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.token}"} if self.token else {}),
            },
        )
        try:
            with build_opener(NoRedirect()).open(request, timeout=30) as stream:
                result = json.load(stream)
        except HTTPError as error:
            raise ProviderError(error.code) from error
        except (URLError, TimeoutError, ValueError, OSError) as error:
            raise ProviderError() from error
        if not isinstance(result, dict):
            raise ProviderError()
        return result

    def create_response(self, payload: dict) -> dict:
        return self.request("/responses", payload)


def configured_provider(base_url: str, auth_ref: str | None) -> ResponsesProvider:
    url = urlsplit(base_url)
    configured_url = os.getenv("PROTO2_RESPONSES_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
    if (url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password
            or url.query or url.fragment or (not loopback and base_url.rstrip("/") != configured_url)):
        raise ValueError("이 주소는 서버에 등록된 모델 서버나 로컬 주소여야 합니다.")
    if auth_ref and auth_ref != "responses":
        raise ValueError("서버에 등록된 인증 별칭은 responses입니다.")
    configured_token = os.getenv("PROTO2_RESPONSES_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    token = configured_token if base_url.rstrip("/") == configured_url else ""
    if auth_ref and not token:
        raise ValueError("모델 서버에 연결할 인증 키를 설정하세요.")
    return ResponsesProvider(base_url, token)
