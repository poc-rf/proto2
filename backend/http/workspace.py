"""Read saved reports for the dashboard and validation pages."""

from fastapi import APIRouter

from backend.adapters.storage import Store
from backend.reporting.recommendations import report


def routes(store: Store) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/workspace/recommendations/{cid}")
    def recommendation(cid: str) -> dict:
        with store.transaction() as records:
            return report(records.require("comparison", cid))

    @router.get("/workspace/recommendations")
    def recommendations() -> dict:
        with store.transaction() as records:
            return {"items": [
                report(comparison) for comparison in records.list("comparison")
                if comparison["state"] in {"fixed", "evaluated"}
            ]}

    @router.get("/workspace/validation-summary")
    def validation_summary() -> dict:
        reports = recommendations()["items"]
        statuses = ("pass", "fail", "not_evaluated")
        modules = {
            name: {
                status: sum(entry["validation"]["modules"][name]["status"] == status for entry in reports)
                for status in statuses
            }
            for name in ("grounding", "physics_round_trip", "conformal")
        }
        return {
            "total": len(reports), "status_counts": {
                "pass": 0, "fail": 0, "not_evaluated": len(reports),
            }, "modules": modules, "recent": reports[:10], "batch": None,
        }

    return router
