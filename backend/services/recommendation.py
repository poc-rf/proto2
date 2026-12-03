"""Optimize the synthetic exposure model and validate a frozen recommendation."""

from hashlib import sha256
from math import erfc, exp, fsum, isfinite, pi, sqrt
from statistics import mean

from backend.errors import WorkspaceError

RULE = "gp-bo-exposure-v1"
MODEL = "normalized-exposure-v1"
COVERAGE = 0.80
STEPS = (-0.08, -0.04, -0.02, -0.01, 0.0, 0.01, 0.02, 0.04, 0.08)
BUDGET = 20
Point = tuple[float, float]


def split_train(recipe_ids: list[str]) -> tuple[set[str], set[str]]:
    ordered = sorted(set(recipe_ids), key=lambda recipe: sha256(recipe.encode()).digest())
    count = max(0, min(len(ordered) - 1, max(4, len(ordered) // 2)))
    return set(ordered[count:]), set(ordered[:count])


def exposure_groups(values: dict) -> tuple[list[str], list[str]]:
    groups = tuple(
        sorted(name for name in values if name.startswith("mv_expose_field_") and name.endswith(suffix))
        for suffix in ("_exposure_dose", "_focus_offset")
    )
    if not all(groups):
        raise ValueError("노광량과 초점 오프셋에 해당하는 포토공정 MV가 필요합니다.")
    return groups


def linewidth(values: dict) -> float:
    dose, focus = exposure_groups(values)
    if any(
        type(values[name]) not in (int, float) or not isfinite(values[name]) or not 0 <= values[name] <= 1
        for name in dose + focus
    ):
        raise ValueError("정규화된 노광량과 초점 오프셋은 0~1 범위여야 합니다.")
    # The forward model corresponds to the noise-free response of the generated dataset.
    return fsum((0.7 * mean(values[name] for name in dose), 0.3 * mean(values[name] for name in focus)))


def kernel(left: Point, right: Point) -> float:
    return exp(-0.5 * fsum(((a - b) / 0.035) ** 2 for a, b in zip(left, right)))


def forward_solve(factor: list[list[float]], values: list[float]) -> list[float]:
    solved = []
    for row, value in zip(factor, values, strict=True):
        solved.append((value - fsum(a * b for a, b in zip(row, solved))) / row[-1])
    return solved


class GaussianProcess:
    def __init__(self):
        self.points: list[Point] = []
        self.losses: list[float] = []
        self.factor: list[list[float]] = []

    def observe(self, point: Point, loss: float) -> None:
        projected = self.project(point)
        self.factor.append([*projected, sqrt(max(1e-12, 1.000000001 - fsum(x * x for x in projected)))])
        self.points.append(point)
        self.losses.append(loss)

    def project(self, point: Point) -> list[float]:
        return forward_solve(self.factor, [kernel(point, seen) for seen in self.points])

    def propose(self, candidates: set[Point]) -> Point:
        scale = max(self.losses) or 1.0
        center = self.losses[0] / scale
        standardized = [loss / scale - center for loss in self.losses]
        coefficients = forward_solve(self.factor, standardized)
        best = min(standardized)

        def expected_improvement(candidate: Point) -> float:
            projected = self.project(candidate)
            deviation = sqrt(max(1e-12, 1 - fsum(x * x for x in projected)))
            improvement = best - fsum(a * b for a, b in zip(projected, coefficients, strict=True))
            z = improvement / deviation
            return improvement * erfc(-z / sqrt(2)) / 2 + deviation * exp(-z * z / 2) / sqrt(2 * pi)

        return max(sorted(candidates), key=expected_improvement)


def proposal(seed: dict, target: float, tolerance: float) -> tuple[dict, dict]:
    try:
        start = linewidth(seed)
        groups = exposure_groups(seed)
    except ValueError as error:
        raise WorkspaceError(422, "unsupported_process_model", str(error)) from error
    offsets = [
        [offset for offset in STEPS if all(0 <= seed[name] + offset <= 1 for name in group)]
        for group in groups
    ]
    origin = (0.0, 0.0)
    candidates = {(a, b) for a in offsets[0] for b in offsets[1]} - {origin}
    gp = GaussianProcess()
    best_point, best_cv, best_loss = origin, start, abs(start - target)
    best_trial = 0
    gp.observe(origin, best_loss)
    trace = [{"trial": 0, "offsets": list(origin), "cv": start, "error": best_loss, "best_error": best_loss}]
    for trial in range(1, BUDGET + 1):
        if not candidates or best_loss <= tolerance:
            break
        point = gp.propose(candidates)
        candidates.remove(point)
        cv = fsum((start, 0.7 * point[0], 0.3 * point[1]))
        error = abs(cv - target)
        gp.observe(point, error)
        if (error, sum(abs(offset) for offset in point)) < (best_loss, sum(abs(offset) for offset in best_point)):
            best_point, best_cv, best_loss, best_trial = point, cv, error, trial
        trace.append({"trial": trial, "offsets": list(point), "cv": cv, "error": error, "best_error": best_loss})

    snapshot = {name: value for name, value in seed.items() if not name.startswith("cv_")}
    changes = []
    for offset, group in zip(best_point, groups, strict=True):
        if offset:
            for name in group:
                value = seed[name] + offset
                snapshot[name] = value
                changes.append({"parameter_key": name, "before": str(seed[name]), "after": str(value)})
    snapshot["cv_linewidth"] = best_cv
    return snapshot, {"rule": RULE, "model": MODEL, "trace": trace, "changes": changes, "best_trial": best_trial}


def check(key: str, passed: bool | None, message: str, **metadata) -> dict:
    status = "not_evaluated" if passed is None else "pass" if passed else "fail"
    return {"check_id": key, "status": status, "message": message, **metadata}


def stage(item: dict, **details) -> dict:
    return {"status": item["status"], "checks": [item], **details}


def residual(lot: dict) -> float | None:
    observed = lot.get("cv_linewidth")
    if type(observed) not in (int, float) or not isfinite(observed) or not 0 <= observed <= 1:
        return None
    try:
        return abs(observed - linewidth(lot))
    except ValueError:
        return None


def holdout_coverage(stage_result: dict, history: list[dict]) -> dict:
    if stage_result.get("radius_nm") is None:
        return stage_result
    radius = float(stage_result["radius_nm"])
    errors = [error for lot in history if (error := residual(lot)) is not None]
    return {**stage_result, "coverage": {
        "covered": sum(error <= radius for error in errors), "total": len(errors),
    }}


def conformal(snapshot: dict, calibration: list[tuple[str, dict]], target: float, tolerance: float) -> dict:
    residuals = [
        (recipe, error) for recipe, lot in calibration if (error := residual(lot)) is not None
    ]
    count = len(residuals)
    rank = (4 * (count + 1) + 4) // 5
    details = {
        "calibration_count": count, "nominal_coverage": COVERAGE,
        "observation_source": "synthetic", "calibration_recipe_ids": [recipe for recipe, _ in residuals],
    }
    if rank > count:
        return stage(check("conformal_sample", None, "유한한 80% 구간에 필요한 Train 보정 레시피가 부족합니다."), **details)
    radius = sorted(residual for _, residual in residuals)[rank - 1]
    center = snapshot["cv_linewidth"]
    lower, upper = max(0, center - radius), min(1, center + radius)
    contained = max(0, target - tolerance) <= lower <= upper <= min(1, target + tolerance)
    return stage(
        check("interval_within_target", contained, "80% 합성 CV 예측구간이 목표 허용 범위에 포함되는지 확인했습니다."),
        radius_nm=str(radius), interval_nm=[str(lower), str(upper)], **details,
    )


def validate(
    snapshot: dict, seed: dict, evidence: dict, calibration: list[tuple[str, dict]],
    target: float, tolerance: float,
) -> dict:
    try:
        replay = linewidth(snapshot)
    except ValueError:
        replay = None
    round_trip = replay is not None and evidence["model"] == MODEL and abs(replay - snapshot["cv_linewidth"]) <= 1e-9
    expected = {name: value for name, value in seed.items() if not name.startswith("cv_")}
    declared = {change["parameter_key"]: change for change in evidence["changes"]}
    actual = {name for name in expected if snapshot.get(name) != expected[name]}
    grounded = (
        snapshot.keys() - {"cv_linewidth"} == expected.keys()
        and actual == declared.keys()
        and all(str(expected[name]) == declared[name]["before"] and str(snapshot[name]) == declared[name]["after"]
                and name.startswith("mv_expose_field_") for name in actual)
    )
    return {
        "rule_version": RULE,
        "modules": {
            "grounding": stage(check("train_seed", grounded, "고정한 변경 목록을 Train 최종 LOT와 추천 설정에 대조했습니다.")),
            "physics_round_trip": stage(
                check("forward_replay", round_trip, "고정 MV에서 합성 노광 응답을 다시 계산해 추천 CV와 대조했습니다."),
                recomputed_cd_nm=str(replay) if replay is not None else None, observation_source="synthetic",
            ),
            "conformal": conformal(snapshot, calibration, target, tolerance) if round_trip else stage(
                check("forward_replay_required", None, "노광 응답 재계산이 일치해야 컨포멀 구간을 검증할 수 있습니다.")
            ),
        },
    }
