"""Conversation and agent-tool responses exposed to workspace clients."""

from typing import Literal

from pydantic import BaseModel, JsonValue

from backend.http.contracts import StoredResponse, SurfaceMessages
from backend.http.conversations.commands import DatasetRef, DatasetSelection, RecipeRef
from backend.settings import ModelRef

ConversationState = Literal["awaiting_input", "awaiting_answer", "ready"]


class ConversationSummary(StoredResponse):
    conversation_id: str
    state: ConversationState
    title: str


class ComparisonLink(StoredResponse):
    comparison_id: str
    comparison_request_id: str | None = None
    state: str
    updated_at: str | None = None


class ChatMessage(StoredResponse):
    role: Literal["user", "assistant", "agent"]
    text: str | None = None
    created_at: str | None = None
    model_ref: ModelRef | None = None
    attachments: list[RecipeRef] | None = None
    comparison_id: str | None = None
    comparison_request_id: str | None = None
    reference_a2ui_messages: SurfaceMessages | None = None


class Question(StoredResponse):
    field: str | None = None
    target: float | None = None
    tolerance: float | None = None


class ConversationResponse(ConversationSummary):
    revision: int
    messages: list[ChatMessage]
    comparisons: list[ComparisonLink] | None = None
    reference_scope: DatasetRef | None = None
    dataset_selection: DatasetSelection | None = None
    question_id: str | None = None
    question: Question | None = None
    message: str | None = None
    comparison_request_id: str | None = None
    a2ui_messages: SurfaceMessages | None = None


class CancellationResponse(BaseModel):
    cancelled: bool
    conversation: ConversationResponse


class AgentTool(BaseModel):
    type: Literal["function"]
    name: str
    description: str
    parameters: dict[str, JsonValue]
    strict: bool


class AgentToolsResponse(BaseModel):
    tools: list[AgentTool]
