"""Expose published recipe datasets."""

from typing import Literal

from fastapi import APIRouter

from backend.adapters.dataset_catalog import DEFAULT_ID, DatasetCatalog
from backend.http.contracts import Items
from backend.http.conversations.commands import DatasetRef, RecipeRef
from backend.http.errors import error_responses
from backend.workspace.comparisons import EXAMPLE_QUERY
from pipelines.synthetic_cd import CD_COLUMN


class PublishedDataset(DatasetRef):
    label: str
    layer: Literal["photolithography"]
    cv: str
    unit: Literal["nm"]
    reference_count: int
    test_count: int
    example_query: str


def routes(catalog: DatasetCatalog) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Datasets"])

    @router.get(
        "/scenarios", response_model=Items[PublishedDataset], responses=error_responses(404, 422),
        summary="List published dataset versions for conversation and recommendation",
    )
    def scenarios() -> dict:
        return {"items": [{
            **scope, "label": "포토공정" if scope["scenario_id"] == DEFAULT_ID else scope["scenario_id"],
            "layer": "photolithography",
            "cv": CD_COLUMN, "unit": "nm",
            "reference_count": len(data.recipe_refs("train")), "test_count": len(data.recipe_refs("test")),
            "example_query": EXAMPLE_QUERY,
        } for scope, data in catalog.published()]}

    @router.get(
        "/recipes", response_model=Items[RecipeRef], responses=error_responses(404, 409, 422),
        summary="List recipes in a selected dataset version",
        description="Use scenario_id and scenario_version from /api/scenarios. The reference set is Train.",
    )
    def recipes(scenario_id: str, scenario_version: str, set: Literal["reference", "test"] = "reference") -> dict:
        ref = {"scenario_id": scenario_id, "scenario_version": scenario_version}
        split = "train" if set == "reference" else "test"
        data = catalog.selected_snapshot(ref)
        return {"items": data.recipe_refs(split)}

    return router
