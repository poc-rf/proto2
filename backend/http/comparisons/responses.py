"""Comparison tables, ranking and source evidence returned by FastAPI."""

from typing import Literal

from pydantic import BaseModel

from backend.http.contracts import LotScore, StoredResponse, SurfaceMessages
from backend.http.conversations.commands import DatasetSelection, RecipeRef
from backend.http.workspace_responses import Validation


class RankedRecipe(RecipeRef):
    representative_cd_nm: str
    distance_nm: str
    rank: int


class Provenance(StoredResponse):
    source_ref: str | None = None


class CdReading(StoredResponse):
    value: str | float | None = None
    unit: Literal["normalized", "nm"] | None = None
    source: str
    source_ref: str | None = None


class Prediction(StoredResponse):
    recipe_id: str | None = None
    recipe_version: str | None = None
    kind: str | None = None
    cd_nm: CdReading | None = None
    provenance: Provenance | None = None


class TableColumn(Prediction):
    role: str
    method: str | None = None
    seed_recipe: RecipeRef | None = None
    lot: int | None = None
    source_lot: int | None = None


class TableCell(StoredResponse):
    raw_value: str
    source_record: int | None = None


class TableRow(StoredResponse):
    parameter_key: str
    cells: list[TableCell | None]


class RecipeTable(StoredResponse):
    columns: list[TableColumn]
    rows: list[TableRow]
    matches: list[list[Literal["within", "outside", "unavailable"]]] | None = None
    scores: list[LotScore] | None = None
    lot4_passed: bool | None = None


class ReplyBlock(StoredResponse):
    text: str
    type: str | None = None


class ComparisonResponse(StoredResponse):
    comparison_id: str
    comparison_request_id: str
    conversation_id: str
    revision: int
    state: Literal["manual", "ranked", "proposed", "fixed", "evaluated"]
    updated_at: str
    cv_unit: Literal["normalized", "nm"]
    table: RecipeTable
    comparison_reply: list[ReplyBlock]
    agent_tool: str | None = None
    candidate_a2ui_messages: SurfaceMessages | None = None
    dataset_selection: DatasetSelection | None = None
    eligible: list[RecipeRef] | None = None
    scores: list[RankedRecipe] | None = None
    candidate: RecipeRef | None = None
    test_recipe: RecipeRef | None = None
    evaluation_targets: list[RecipeRef] | None = None
    evaluation: RecipeTable | None = None
    prediction_snapshot: Prediction | None = None
    validation: Validation | None = None
    target: float | None = None
    tolerance: float | None = None


class SourceDetails(BaseModel):
    table: RecipeTable
    a2ui_messages: SurfaceMessages


class SourceRecord(BaseModel):
    recipe_version: str
    source: str
    source_attribution: str
    source_sha256: str
    source_a2ui_messages: SurfaceMessages
