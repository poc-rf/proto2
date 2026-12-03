"""Project saved comparisons into dashboard and validation reports."""

from backend.agent.comparisons import number
from backend.errors import WorkspaceError


def report(comparison: dict) -> dict:
    if comparison["state"] not in {"fixed", "evaluated"}:
        raise WorkspaceError(404, "report_not_found", "추천을 확정한 뒤 보고서를 볼 수 있습니다.")
    predicted = comparison["snapshot"]["cv_linewidth"]
    target, tolerance = comparison["target"], comparison["tolerance"]
    provenance = comparison["prediction_snapshot"]["provenance"]["source_ref"]
    grounding = {"status": "pass", "checks": [{
        "check_id": "train_snapshot", "status": "pass", "message": "Train 최종 LOT 출처를 고정했습니다.",
        "observed": provenance,
    }]}
    unvalidated = {"status": "not_evaluated", "checks": []}
    evaluation = comparison.get("evaluation")
    lot4 = {"status": "not_evaluated", "reason": "확정한 추천을 Test 이력과 비교하면 표시됩니다."}
    if evaluation:
        retained = evaluation["scores"][-1]
        lot4 = {
            "status": "evaluated", "retained": retained,
            "changed": {"matched": 0, "total": 0, "percent": None, "unavailable": 0},
            "excluded": retained["unavailable"],
        }
    return {
        **{key: comparison[key] for key in (
            "comparison_id", "conversation_id", "comparison_request_id", "updated_at", "cv_unit"
        )},
        "recipe_id": comparison["candidate"]["recipe_id"], "question_text": comparison["question"],
        "prediction_source_ref": provenance, "group_conditions": {}, "changes": [],
        "predicted_cd_nm": number(predicted), "target_cd_nm": number(target), "tolerance_nm": number(tolerance),
        "validation": {"rule_version": "proto2-synthetic-v1", "modules": {
            "grounding": grounding, "physics_round_trip": unvalidated, "conformal": unvalidated,
        }},
        "result_analysis": {
            "target": {
                "absolute_error_nm": number(abs(predicted - target)), "target_nm": number(target),
                "predicted_nm": number(predicted), "tolerance_nm": number(tolerance),
                "lower_nm": number(max(0, target - tolerance)), "upper_nm": number(min(1, target + tolerance)),
                "in_spec": abs(predicted - target) <= tolerance,
            },
            "lot4_matches": lot4,
            "unavailable_reason": "합성 CV에는 물리 모델·보정 데이터가 없습니다.",
        },
    }
