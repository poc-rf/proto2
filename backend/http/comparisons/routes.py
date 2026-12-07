"""FastAPI routes for comparison state changes and source evidence."""

from fastapi import APIRouter

from backend.a2ui import surfaces
from backend.adapters.dataset_catalog import DatasetCatalog
from backend.adapters.storage import Store
from backend.workspace.commands import apply_command, verify_revision
from backend.workspace.comparisons import ComparisonWorkflow
from backend.errors import missing_recipe
from backend.http.comparisons.commands import ConfirmRecommendation, SelectComparisonRecipe
from backend.http.comparisons.responses import ComparisonResponse, RankedRecipe, SourceDetails, SourceRecord
from backend.http.contracts import Items
from backend.http.errors import error_responses
from backend.http.workspace_responses import ComparisonValidation
from backend.http.comparisons.presentation import present, sources
from backend.workspace.reports import report


def routes(store: Store, catalog: DatasetCatalog) -> APIRouter:
    router = APIRouter(prefix="/api/comparisons", tags=["Comparisons"], responses=error_responses(404, 422))

    def saved_sources(comparison: dict, reference_index: int | None) -> dict:
        def read_lot(recipe: dict) -> tuple[dict, dict]:
            selection = (comparison.get("dataset_selection") or {}).get("train")
            data = catalog.original_train(selection, recipe["recipe_version"])
            return ComparisonWorkflow(data).train_lot(recipe)

        return sources(comparison, reference_index, read_lot)

    @router.get(
        "/{cid}", response_model=ComparisonResponse, response_model_exclude_unset=True,
        summary="Read a comparison at its current workflow state",
    )
    def get_comparison(cid: str) -> dict:
        with store.transaction() as records:
            return present(records.require("comparison", cid))

    def comparison_at_revision(cid: str, revision: int) -> dict:
        with store.transaction() as records:
            comparison = records.require("comparison", cid)
        verify_revision(comparison, revision)
        return comparison

    @router.get(
        "/{cid}/details/ranking", response_model=Items[RankedRecipe], responses=error_responses(409, 422),
        summary="Read the ranked Train candidates at a known revision",
    )
    def ranking(cid: str, revision: int) -> dict:
        return {"items": comparison_at_revision(cid, revision).get("scores", [])}

    @router.get(
        "/{cid}/details/sources", response_model=SourceDetails, response_model_exclude_unset=True,
        responses=error_responses(409, 422), summary="Browse or inspect a Train source at a known revision",
    )
    def source_details(cid: str, revision: int, reference_index: int | None = None) -> dict:
        comparison = comparison_at_revision(cid, revision)
        return saved_sources(comparison, reference_index)

    @router.get(
        "/{cid}/source-record", response_model=SourceRecord, responses=error_responses(409, 422),
        summary="Read provenance and value for an original source cell",
    )
    def source_record(cid: str, source_ref: str, source_record: int, reference_index: int | None = None) -> dict:
        with store.transaction() as records:
            comparison = records.require("comparison", cid)
        if reference_index is not None:
            table = saved_sources(comparison, reference_index)["table"]
        else:
            table = comparison.get("evaluation", comparison["table"])
        for index, column in enumerate(table["columns"]):
            if (column.get("provenance") or {}).get("source_ref") != source_ref:
                continue
            for row in table["rows"]:
                cell = row["cells"][index]
                if cell and cell["source_record"] == source_record:
                    version = column["recipe_version"]
                    return {
                        "recipe_version": version, "source": source_ref.split(":", 1)[0],
                        "source_attribution": source_ref, "source_sha256": version,
                        "source_a2ui_messages": surfaces.surface(
                            f"source_{cid}_{source_record}",
                            [surfaces.text("parameter", row["parameter_key"]), surfaces.text("value", cell["raw_value"])],
                        ),
                    }
        raise missing_recipe()

    @router.post(
        "/{cid}/candidate", response_model=ComparisonResponse, response_model_exclude_unset=True,
        responses=error_responses(409, 422), summary="Generate a recommendation for a previously saved ranked comparison",
    )
    def select_candidate(cid: str, payload: SelectComparisonRecipe) -> dict:
        return present(apply_command(store, catalog.resolve, cid, "candidate", payload.model_dump()))

    @router.post(
        "/{cid}/confirmation", response_model=ComparisonResponse, response_model_exclude_unset=True,
        responses=error_responses(409, 422), summary="Continue a previously saved recommendation through validation and Test evaluation",
    )
    def confirm(cid: str, payload: ConfirmRecommendation) -> dict:
        # Keep the stored request shape so existing request IDs still replay.
        body = {**payload.model_dump(), "recipe_id": None, "recipe_version": None}
        return present(apply_command(store, catalog.resolve, cid, "confirmation", body))

    @router.post(
        "/{cid}/evaluation", response_model=ComparisonResponse, response_model_exclude_unset=True,
        responses=error_responses(409, 422), summary="Evaluate a confirmed recommendation against a selected Test recipe",
    )
    def evaluate(cid: str, payload: SelectComparisonRecipe) -> dict:
        return present(apply_command(store, catalog.resolve, cid, "evaluation", payload.model_dump()))

    @router.get(
        "/{cid}/validation", response_model=ComparisonValidation, response_model_exclude_unset=True,
        summary="Read validation evidence for a confirmed recommendation",
    )
    def validation(cid: str) -> dict:
        with store.transaction() as records:
            result = report(records.require("comparison", cid))
        return {"comparison_id": cid, "validation": result["validation"]}

    return router
