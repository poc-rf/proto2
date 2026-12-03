"""Expose the fixed recipe catalog and bundled frontend gallery."""

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter

from backend.agent.comparisons import ComparisonWorkflow
from backend.agent.dialogue import fixed_selection
from backend.errors import WorkspaceError


def routes(workflow: ComparisonWorkflow, frontend: Path) -> APIRouter:
    router = APIRouter(prefix="/api")
    data = workflow.data

    @router.get("/ui-library")
    def ui_library() -> dict:
        path = frontend / "components/catalog.json"
        return json.loads(path.read_text(encoding="utf-8"))

    @router.get("/scenarios")
    def scenarios() -> dict:
        return {"items": [{
            **fixed_selection(workflow), "label": "포토공정", "layer": "photolithography",
            "cv": "cv_linewidth", "unit": "normalized",
            "reference_count": len(data.recipe_refs("train")), "test_count": len(data.recipe_refs("test")),
            "example_query": "목표 합성 CV 0.5, 허용오차 0.05로 Train 레시피를 추천해줘.",
        }]}

    @router.get("/recipes")
    def recipes(scenario_id: str, scenario_version: str, set: Literal["reference", "test"] = "reference") -> dict:
        if fixed_selection(workflow) != {"scenario_id": scenario_id, "scenario_version": scenario_version}:
            raise WorkspaceError(404, "scenario_not_found", "현재 데이터셋 버전과 일치하지 않습니다.")
        return {"items": data.recipe_refs("train" if set == "reference" else "test")}

    return router
