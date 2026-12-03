"""FastAPI routes for conversation history, message commands and agent tools."""

from uuid import uuid4

from fastapi import APIRouter

from backend.agent.comparisons import ComparisonWorkflow
from backend.agent.dialogue import fixed_selection, run_tools, send
from backend.adapters.storage import Store
from backend.http.conversations.presentation import present
from backend.settings import select_provider
from backend.http.conversations.commands import Command, MessageCommand


def routes(store: Store, workflow: ComparisonWorkflow) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/agent/tools")
    def tool_definitions() -> dict:
        tools, _, _ = run_tools(workflow, "", "", "")
        return {"tools": [tool.definition() for tool in tools]}

    @router.get("/conversations")
    def list_conversations(history_only: bool = False) -> dict:
        with store.transaction() as records:
            return {"items": [
                {key: conversation[key] for key in ("conversation_id", "state", "title")}
                for conversation in records.list("conversation")
                if not history_only or conversation["messages"]
            ]}

    @router.post("/conversations")
    def create(command: Command) -> dict:
        body = command.model_dump()
        selection = fixed_selection(workflow)
        with store.transaction(write=True) as records:
            if replay := records.replay("create_conversation", body):
                return present(records.require("conversation", replay["id"]))
            cid = "conv-" + uuid4().hex
            conversation = {
                "conversation_id": cid, "state": "awaiting_input", "title": "새 대화",
                "revision": 0, "messages": [], "comparisons": [],
                "reference_scope": selection,
                "dataset_selection": {"train": selection, "test": selection},
            }
            records.put("conversation", cid, conversation)
            records.remember("create_conversation", body, id=cid)
            return conversation

    @router.get("/conversations/{cid}")
    def read(cid: str) -> dict:
        with store.transaction() as records:
            return present(records.require("conversation", cid))

    @router.post("/conversations/{cid}/messages/cancel")
    def cancel(cid: str, command: MessageCommand) -> dict:
        body = command.model_dump()
        scope = "message:" + cid
        with store.transaction(write=True) as records:
            conversation = records.require("conversation", cid)
            previous = records.replay(scope, body)
            if previous is None:
                records.remember(scope, body, cancelled=True)
            return {"cancelled": previous is None or previous["cancelled"], "conversation": present(conversation)}

    @router.post("/conversations/{cid}/messages")
    def send_message(cid: str, command: MessageCommand) -> dict:
        def response_for(settings: dict, model_ref: dict | None):
            provider, model = select_provider(settings, model_ref)
            return provider.create_response, model
        return present(send(store, workflow, response_for, cid, command.model_dump()))

    return router
