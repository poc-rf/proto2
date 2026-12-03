"""Read saved reports for the dashboard and validation pages."""

from fastapi import APIRouter

from backend.adapters.storage import Store
from backend.reporting.recommendations import report, saved_reports, validation_summary


def routes(store: Store) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/workspace/recommendations/{cid}")
    def recommendation(cid: str) -> dict:
        with store.transaction() as records:
            return report(records.require("comparison", cid))

    @router.get("/workspace/recommendations")
    def recommendations() -> dict:
        with store.transaction() as records:
            return {"items": saved_reports(records.list("comparison"))}

    @router.get("/workspace/validation-summary")
    def summary() -> dict:
        return validation_summary(recommendations()["items"])

    return router
