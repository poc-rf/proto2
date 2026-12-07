"""FastAPI routes for conversation history, message commands and agent tools."""

from uuid import uuid4

from fastapi import APIRouter, Response

from backend.adapters.dataset_catalog import DatasetCatalog
from backend.agent.dialogue import send
from backend.agent.tools import tool_definitions
from backend.adapters.storage import Store
from backend.http.conversations.presentation import present
from backend.settings import select_provider
from backend.http.contracts import Items
from backend.http.conversations.commands import Command, MessageCommand
from backend.http.conversations.responses import (
    AgentToolsResponse, CancellationResponse, ConversationResponse, ConversationSummary,
)
from backend.http.errors import error_responses


def routes(store: Store, catalog: DatasetCatalog) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/agent/tools", tags=["Agent"], response_model=AgentToolsResponse, summary="List model tool definitions")
    def list_tools() -> dict:
        return {"tools": tool_definitions()}

    @router.get(
        "/conversations", tags=["Conversations"], response_model=Items[ConversationSummary],
        response_model_exclude_unset=True, responses=error_responses(422),
        summary="List conversations",
    )
    def list_conversations(history_only: bool = False) -> dict:
        with store.transaction() as records:
            return {"items": [
                {key: conversation[key] for key in ("conversation_id", "state", "title")}
                for conversation in records.list("conversation")
                if not history_only or conversation["messages"]
            ]}

    @router.post(
        "/conversations", tags=["Conversations"], response_model=ConversationResponse,
        response_model_exclude_unset=True, responses=error_responses(404, 409, 422),
        summary="Create a conversation",
    )
    def create(command: Command) -> dict:
        body = command.model_dump()
        with store.transaction(write=True) as records:
            if replay := records.replay("create_conversation", body):
                return present(records.require("conversation", replay["id"]))
            cid = "conv-" + uuid4().hex
            conversation = {
                "conversation_id": cid, "state": "awaiting_input", "title": "새 대화",
                "revision": 0, "messages": [], "comparisons": [],
                "reference_scope": None,
                "dataset_selection": None,
            }
            records.put("conversation", cid, conversation)
            records.remember("create_conversation", body, id=cid)
            return conversation

    @router.get(
        "/conversations/{cid}", tags=["Conversations"], response_model=ConversationResponse,
        response_model_exclude_unset=True, responses=error_responses(404, 422),
        summary="Read a conversation and its message history",
    )
    def read(cid: str) -> dict:
        with store.transaction() as records:
            return present(records.require("conversation", cid))

    @router.delete(
        "/conversations/{cid}", tags=["Conversations"], status_code=204, response_class=Response,
        summary="Delete a conversation and its saved comparison results",
        description="Deleting an already deleted conversation also returns 204.",
        responses=error_responses(422),
    )
    def delete(cid: str) -> Response:
        with store.transaction(write=True) as records:
            records.delete_conversation(cid)
        return Response(status_code=204)

    @router.post(
        "/conversations/{cid}/messages/cancel", tags=["Conversations"], response_model=CancellationResponse,
        response_model_exclude_unset=True, responses=error_responses(404, 409, 422),
        summary="Cancel saving a pending message",
        description="Send the same command body and request_id. An upstream model request may continue running.",
    )
    def cancel(cid: str, command: MessageCommand) -> dict:
        body = command.model_dump()
        scope = "message:" + cid
        with store.transaction(write=True) as records:
            conversation = records.require("conversation", cid)
            previous = records.replay(scope, body)
            if previous is None:
                records.remember(scope, body, cancelled=True)
            return {"cancelled": previous is None or previous["cancelled"], "conversation": present(conversation)}

    @router.post(
        "/conversations/{cid}/messages", tags=["Conversations"], response_model=ConversationResponse,
        response_model_exclude_unset=True, responses=error_responses(404, 409, 422, 502, 503),
        summary="Send text, start the example, or answer a question",
    )
    def send_message(cid: str, command: MessageCommand) -> dict:
        def response_for(settings: dict, model_ref: dict | None):
            provider, model = select_provider(settings, model_ref)
            return provider.create_response, model
        with store.message_execution(cid, command.request_id):
            return present(send(store, catalog.resolve, response_for, cid, command.model_dump()))

    return router
