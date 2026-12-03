"""FastAPI routes for comparison state changes and source evidence."""

from typing import Literal

from fastapi import APIRouter

from backend.a2ui import surfaces
from backend.adapters.dataset_catalog import DatasetCatalog
from backend.adapters.storage import Store
from backend.agent.comparison_commands import apply_command, verify_revision
from backend.agent.comparisons import ComparisonWorkflow
from backend.errors import missing_recipe
from backend.http.comparisons.commands import ComparisonCommand
from backend.http.comparisons.presentation import present, sources
from backend.reporting.recommendations import report


def routes(store: Store, catalog: DatasetCatalog) -> APIRouter:
    router = APIRouter(prefix="/api")

    def selected_workflow(comparison: dict) -> ComparisonWorkflow:
        data, _ = catalog.resolve(comparison.get("dataset_selection"))
        return ComparisonWorkflow(data)

    @router.get("/comparisons/{cid}")
    def get_comparison(cid: str) -> dict:
        with store.transaction() as records:
            return present(records.require("comparison", cid))

    @router.get("/comparisons/{cid}/details/{view}")
    def details(cid: str, view: Literal["sources", "ranking"], revision: int, reference_index: int | None = None) -> dict:
        with store.transaction() as records:
            comparison = records.require("comparison", cid)
        verify_revision(comparison, revision)
        if view == "ranking":
            return {"items": comparison.get("scores", [])}
        return sources(selected_workflow(comparison), comparison, reference_index)

    @router.get("/comparisons/{cid}/source-record")
    def source_record(cid: str, source_ref: str, source_record: int, reference_index: int | None = None) -> dict:
        with store.transaction() as records:
            comparison = records.require("comparison", cid)
        if reference_index is not None:
            table = sources(selected_workflow(comparison), comparison, reference_index)["table"]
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

    @router.post("/comparisons/{cid}/{action}")
    def change(cid: str, action: Literal["candidate", "confirmation", "evaluation"], payload: ComparisonCommand) -> dict:
        return present(apply_command(store, selected_workflow, cid, action, payload.model_dump()))

    @router.get("/comparisons/{cid}/validation")
    def validation(cid: str) -> dict:
        with store.transaction() as records:
            result = report(records.require("comparison", cid))
        return {"comparison_id": cid, "validation": result["validation"]}

    return router
