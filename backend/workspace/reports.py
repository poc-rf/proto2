"""Project saved comparisons into dashboard and validation reports."""

from backend.workspace.comparisons import number
from backend.errors import WorkspaceError
from pipelines.synthetic_cd import CD_COLUMN


def lot4_report(evaluation: dict | None, changes: list[dict]) -> dict:
    if not evaluation:
        return {"status": "not_evaluated", "reason": "확정한 추천을 Test 이력과 비교하면 표시됩니다."}
    keys = {change["parameter_key"] for change in changes}
    rows = list(zip(evaluation["rows"], evaluation["matches"], strict=True))
    scores = []
    for changed in (True, False):
        values = [match[-1] for row, match in rows if (row["parameter_key"] in keys) == changed]
        total = len(values) if "lot4_passed" in evaluation else len(values) - values.count("unavailable")
        matched = values.count("within")
        scores.append({"matched": matched, "total": total, "unavailable": values.count("unavailable"),
                       "percent": 100 * matched / total if total else None})
    return {"status": "evaluated", "changed": scores[0], "retained": scores[1],
            "excluded": sum(score["unavailable"] for score in scores), "passed": evaluation.get("lot4_passed")}


def search_report(search: dict, tolerance: float) -> dict:
    trace = search["trace"]
    start, best = trace[0]["error"], trace[-1]["best_error"]
    result = {"progress": {
        "status": "evaluated", "start_error_nm": number(start), "recommended_error_nm": number(best),
        "tolerance_nm": number(tolerance), "improvement_percent": 100 * (start - best) / start if start else 0,
        "first_in_spec_trial": next((item["trial"] for item in trace if item["error"] <= tolerance), None),
        "points": [{"trial": item["trial"], "best_error_nm": number(item["best_error"])} for item in trace],
    }}
    if all("changed_keys" in item for item in trace):
        feasible = [item["changed_keys"] for item in trace if item["error"] <= tolerance]
        minimum = min(feasible, default=None)
        result["adjustments"] = {
            "status": "evaluated", "scope": "full_trace", "recommended_changes": len(search["changes"]),
            "candidate_count": len(trace), "feasible_count": len(feasible),
            "minimum_changes": minimum, "optimal_count": feasible.count(minimum),
        }
    return result


def report(comparison: dict) -> dict:
    if comparison["state"] not in {"fixed", "evaluated"}:
        raise WorkspaceError(404, "report_not_found", "추천을 확정한 뒤 보고서를 볼 수 있습니다.")
    legacy = comparison["cv_unit"] == "normalized"
    predicted = comparison["snapshot"]["cv_linewidth" if legacy else CD_COLUMN]
    target, tolerance = comparison["target"], comparison["tolerance"]
    provenance = comparison["prediction_snapshot"]["provenance"]["source_ref"]
    search = comparison.get("search")
    changes = search["changes"] if search else []
    unvalidated = {"status": "not_evaluated", "checks": []}
    validation = comparison.get("validation") or {
        "rule_version": "proto2-synthetic-v1",
        "modules": {"grounding": {"status": "pass", "checks": []},
                    "physics_round_trip": unvalidated, "conformal": unvalidated},
    }
    return {
        **{key: comparison[key] for key in (
            "comparison_id", "conversation_id", "comparison_request_id", "updated_at", "cv_unit"
        )},
        "recipe_id": comparison["candidate"]["recipe_id"], "question_text": comparison["question"],
        "prediction_source_ref": provenance, "group_conditions": {}, "changes": changes,
        "predicted_cd_nm": number(predicted), "target_cd_nm": number(target), "tolerance_nm": number(tolerance),
        "validation": validation,
        "result_analysis": {
            "target": {
                "absolute_error_nm": number(abs(predicted - target)), "target_nm": number(target),
                "predicted_nm": number(predicted), "tolerance_nm": number(tolerance),
                "lower_nm": number(max(0, target - tolerance) if legacy else target - tolerance), "upper_nm": number(min(1, target + tolerance) if legacy else target + tolerance),
                "in_spec": abs(predicted - target) <= tolerance,
            },
            "lot4_matches": lot4_report(comparison.get("evaluation"), changes),
            **(search_report(search, tolerance) if search else {}),
        },
    }


def saved_reports(comparisons: list[dict]) -> list[dict]:
    return [report(comparison) for comparison in comparisons if comparison["state"] in {"fixed", "evaluated"}]


def validation_summary(reports: list[dict]) -> dict:
    statuses = ("pass", "fail", "not_evaluated")
    modules = {
        name: {
            status: sum(entry["validation"]["modules"][name]["status"] == status for entry in reports)
            for status in statuses
        }
        for name in ("grounding", "physics_round_trip", "conformal")
    }
    counts = dict.fromkeys(statuses, 0)
    for entry in reports:
        verdicts = {stage["status"] for stage in entry["validation"]["modules"].values()}
        combined = "fail" if "fail" in verdicts else "not_evaluated" if "not_evaluated" in verdicts else "pass"
        counts[combined] += 1
    return {"total": len(reports), "status_counts": counts, "modules": modules, "recent": reports[:10], "batch": None}
