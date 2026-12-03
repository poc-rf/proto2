"""Validate conversation requests from the workspace client."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.settings import ModelRef


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=160)


class RecipeRef(BaseModel):
    recipe_id: str = Field(min_length=1, max_length=200)
    recipe_version: str = Field(min_length=1, max_length=100)


class Message(Command):
    expected_revision: int = Field(ge=0)


class DatasetRef(BaseModel):
    scenario_id: str = Field(min_length=1, max_length=255)
    scenario_version: str = Field(min_length=1, max_length=100)


class DatasetSelection(BaseModel):
    train: DatasetRef | None = None
    test: DatasetRef | None = None


class TextMessage(Message):
    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=10000)
    attachments: list[RecipeRef] = Field(default_factory=list, max_length=8)
    model_ref: ModelRef | None = None
    dataset_selection: DatasetSelection | None = None


class ExampleMessage(Message):
    kind: Literal["example"]
    dataset_selection: DatasetSelection | None = None


class AnswerMessage(Message):
    kind: Literal["answer"]
    question_id: str
    value: str | list[str] | float | bool | dict | None


MessageCommand = Annotated[TextMessage | AnswerMessage | ExampleMessage, Field(discriminator="kind")]
