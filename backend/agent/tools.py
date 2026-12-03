"""The model-visible Open Responses tool registry and its server-side handlers."""

from dataclasses import dataclass, field
from typing import Callable, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.agent.comparisons import ComparisonWorkflow
from backend.errors import missing_recipe
from backend.ports import WorkspaceStore
from backend.reporting.recommendations import report, saved_reports, validation_summary
from src.pipelines.synthetic_cd import CD_COLUMN, CD_MAX_NM, CD_MIN_NM, CD_SPAN_NM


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
    target: float = Field(ge=CD_MIN_NM, le=CD_MAX_NM, description="Target CD in nm")
    tolerance: float = Field(ge=0, le=CD_SPAN_NM, description="CD tolerance in nm")


class CompareArguments(ToolArguments):
    recipe_ids: list[str] = Field(min_length=1, max_length=8)


class GoalArguments(ToolArguments):
    prompt: str = Field(min_length=1, max_length=240)


@dataclass
class ToolContext:
    workflow: ComparisonWorkflow
    conversation_id: str
    request_id: str
    question: str
    store: WorkspaceStore
    displayed_report: dict | None = None
    comparisons: list[dict] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)


Arguments = TypeVar("Arguments", bound=ToolArguments)


@dataclass(frozen=True)
class FunctionTool(Generic[Arguments]):
    name: str
    description: str
    arguments: type[Arguments]
    run: Callable[[ToolContext, Arguments], dict]

    def definition(self) -> dict:
        parameters = self.arguments.model_json_schema()
        parameters.pop("title", None)
        parameters.setdefault("required", [])
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": parameters,
            "strict": True,
        }

    def execute(self, context: ToolContext, arguments: str) -> dict:
        try:
            return self.run(context, self.arguments.model_validate_json(arguments))
        except (ValidationError, ValueError, FileNotFoundError) as error:
            return {"error": str(error)[:500]}


def ask_recipe_goal(context: ToolContext, args: GoalArguments) -> dict:
    context.questions.append(args.prompt)
    return {"status": "awaiting_user", "prompt": args.prompt}


def dataset_summary(context: ToolContext, args: DatasetArguments) -> dict:
    refs = context.workflow.data.recipe_refs(args.split)
    return {"split": args.split, "recipe_count": len(refs), "recipes": refs[:50]}


def search_parameters(context: ToolContext, args: ParameterArguments) -> dict:
    query = args.query.casefold().strip()
    if not query:
        raise ValueError("검색할 파라미터 이름을 입력하세요.")
    matches = [
        name for name in context.workflow.data.names(args.split)
        if (name.startswith("mv_") or name == CD_COLUMN) and query in name.casefold()
    ]
    return {"matches": matches[:40], "total": len(matches)}


def recipe_history(context: ToolContext, args: HistoryArguments) -> dict:
    names = list(dict.fromkeys(args.parameters))
    if any(not name.startswith("mv_") and name != CD_COLUMN for name in names):
        raise ValueError("파라미터는 mv_ 이름 또는 cd_nm이어야 합니다.")
    lots = context.workflow.data.history(args.split, args.recipe_id, names)
    return {"split": args.split, "recipe_id": args.recipe_id, "lots": lots}


def rank_recipes(context: ToolContext, args: RecommendationArguments) -> dict:
    result = context.workflow.rank(
        context.conversation_id, context.request_id, args.target, args.tolerance, context.question,
    )
    context.comparisons.append(result)
    return {"comparison_id": result["comparison_id"], "scores": result["scores"][:8], "unit": "nm"}


def compare_train_recipes(context: ToolContext, args: CompareArguments) -> dict:
    train = {ref["recipe_id"]: ref for ref in context.workflow.data.recipe_refs("train")}
    if not set(args.recipe_ids) <= train.keys():
        raise missing_recipe()
    recipes = [train[recipe_id] for recipe_id in dict.fromkeys(args.recipe_ids)]
    result = context.workflow.manual(context.conversation_id, context.request_id, recipes)
    context.comparisons.append(result)
    return {"comparison_id": result["comparison_id"], "recipes": recipes}


def read_recommendation_report(context: ToolContext, _args: ToolArguments) -> dict:
    with context.store.transaction() as records:
        conversation = records.require("conversation", context.conversation_id)
        saved = [
            item for item in conversation["comparisons"] if item["state"] in {"fixed", "evaluated"}
        ]
        if not saved:
            return {"status": "not_available", "message": "이 대화에서 확정한 추천이 없습니다."}
        latest = max(saved, key=lambda item: item["updated_at"])
        detail = report(records.require("comparison", latest["comparison_id"]))
    context.displayed_report = latest
    return {
        "status": "available",
        "comparison_id": detail["comparison_id"],
        "recipe_id": detail["recipe_id"],
        "unit": detail["cv_unit"],
        "changed_parameter_count": len(detail["changes"]),
        "validation": detail["validation"],
        "result_analysis": detail["result_analysis"],
    }


def read_validation_summary(context: ToolContext, _args: ToolArguments) -> dict:
    with context.store.transaction() as records:
        summary = validation_summary(saved_reports(records.list("comparison")))
    return {name: summary[name] for name in ("total", "status_counts", "modules")}


TOOLS = (
    FunctionTool(
        "ask_recipe_goal", "Ask the user for a CD target in nm when missing.",
        GoalArguments, ask_recipe_goal,
    ),
    FunctionTool(
        "dataset_summary", "List IDs and count recipes in Train or Test.", DatasetArguments, dataset_summary,
    ),
    FunctionTool(
        "search_parameters", "Find recorded MV or synthetic CD field names by substring.",
        ParameterArguments, search_parameters,
    ),
    FunctionTool(
        "recipe_history", "Read selected parameters for the four LOTs of a Train recipe.",
        HistoryArguments, recipe_history,
    ),
    FunctionTool(
        "rank_recipes",
        "Rank Train lot4 seeds for a CD target and tolerance in nm. The app resolves the holdout dataset.",
        RecommendationArguments, rank_recipes,
    ),
    FunctionTool(
        "compare_train_recipes", "Open the evaluation grid with up to eight Train recipe lot4 records.",
        CompareArguments, compare_train_recipes,
    ),
    FunctionTool(
        "read_recommendation_report",
        "Open and read the latest confirmed recommendation dashboard for the current conversation. "
        "Returns target CD, GP-BO progress, changed parameter count, validation and Test LOT4 match results.",
        ToolArguments, read_recommendation_report,
    ),
    FunctionTool(
        "read_validation_summary", "Read the aggregated validation pass and fail counts across saved recommendations.",
        ToolArguments, read_validation_summary,
    ),
)


def tool_definitions() -> list[dict]:
    return [tool.definition() for tool in TOOLS]
