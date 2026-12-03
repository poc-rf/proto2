"""Expose the fixed recipe catalog and bundled frontend gallery."""

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter

from backend.adapters.dataset_catalog import DEFAULT_ID, DatasetCatalog
from backend.agent.comparisons import EXAMPLE_QUERY
from src.pipelines.synthetic_cd import CD_COLUMN


def routes(catalog: DatasetCatalog, frontend: Path) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/ui-library")
    def ui_library() -> dict:
        path = frontend / "components/catalog.json"
        return json.loads(path.read_text(encoding="utf-8"))

    @router.get("/scenarios")
    def scenarios() -> dict:
        return {"items": [{
            **scope, "label": "포토공정" if scope["scenario_id"] == DEFAULT_ID else scope["scenario_id"],
            "layer": "photolithography",
            "cv": CD_COLUMN, "unit": "nm",
            "reference_count": len(data.recipe_refs("train")), "test_count": len(data.recipe_refs("test")),
            "example_query": EXAMPLE_QUERY,
        } for scope, data in catalog.published()]}

    @router.get("/recipes")
    def recipes(scenario_id: str, scenario_version: str, set: Literal["reference", "test"] = "reference") -> dict:
        ref = {"scenario_id": scenario_id, "scenario_version": scenario_version}
        split = "train" if set == "reference" else "test"
        data, _ = catalog.resolve({split: ref})
        return {"items": data.recipe_refs(split)}

    return router
