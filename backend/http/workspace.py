"""Read saved reports for the dashboard and validation pages."""

from fastapi import APIRouter

from backend.adapters.storage import Store
from backend.http.contracts import Items
from backend.http.errors import error_responses
from backend.http.workspace_responses import RecommendationReport, ValidationSummary
from backend.workspace.reports import report, saved_reports, validation_summary


def routes(store: Store) -> APIRouter:
    router = APIRouter(prefix="/api/workspace", tags=["Reports"])

    @router.get(
        "/recommendations/{cid}", response_model=RecommendationReport, response_model_exclude_unset=True,
        responses=error_responses(404, 422), summary="Read the recommendation report for a comparison ID",
    )
    def recommendation(cid: str) -> dict:
        with store.transaction() as records:
            return report(records.require("comparison", cid))

    @router.get(
        "/recommendations", response_model=Items[RecommendationReport], response_model_exclude_unset=True,
        summary="List saved recommendation reports",
    )
    def recommendations() -> dict:
        with store.transaction() as records:
            return {"items": saved_reports(records.list("comparison"))}

    @router.get(
        "/validation-summary", response_model=ValidationSummary, response_model_exclude_unset=True,
        summary="Read validation totals and recent recommendation reports",
    )
    def summary() -> dict:
        return validation_summary(recommendations()["items"])

    return router
