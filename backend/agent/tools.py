"""Read-only Open Responses tool definitions and their dataset implementations."""

from dataclasses import dataclass
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DatasetArguments(ToolArguments):
    split: Literal["train", "test"]


class ParameterArguments(DatasetArguments):
    query: str = Field(min_length=1, max_length=120)


class HistoryArguments(ToolArguments):
    split: Literal["train"]
    recipe_id: str = Field(min_length=1, max_length=200)
    parameters: list[str] = Field(min_length=1, max_length=12)


class RecommendationArguments(ToolArguments):
    target: float = Field(ge=0, le=1)
    tolerance: float = Field(ge=0, le=1)
    test_recipe_id: str | None


@dataclass(frozen=True)
class FunctionTool:
    name: str
    description: str
    arguments: type[ToolArguments]
    run: Callable[[ToolArguments], dict]

    def definition(self) -> dict:
        parameters = self.arguments.model_json_schema()
        parameters.pop("title", None)
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": parameters,
            "strict": True,
        }

    def execute(self, arguments: str) -> dict:
        try:
            return self.run(self.arguments.model_validate_json(arguments))
        except (ValidationError, ValueError, FileNotFoundError) as error:
            return {"error": str(error)[:500]}


class CompareArguments(ToolArguments):
    recipe_ids: list[str] = Field(min_length=1, max_length=8)



class GoalArguments(ToolArguments):
    prompt: str = Field(min_length=1, max_length=240)
