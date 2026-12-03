"""Optimize the synthetic exposure model and validate a frozen recommendation."""

from hashlib import sha256
from math import erfc, exp, fsum, isfinite, pi, sqrt

from backend.errors import WorkspaceError
from src.pipelines.synthetic_cd import CD_COLUMN, CD_MAX_NM, CD_MIN_NM, cd_change_nm, exposure_groups, linewidth_nm

RULE = "gp-bo-exposure-nm-v2"
MODEL = "synthetic-cd-nm-v2"
CONFORMAL_POLICY = "train-lot4-conformal-v2"
COVERAGE_PERCENT = 90
MAX_EVIDENCE_RECIPES = 64
STEPS = (-0.08, -0.04, -0.02, -0.01, 0.0, 0.01, 0.02, 0.04, 0.08)
BUDGET = 20
Point = tuple[float, float]


def split_train(recipe_ids: list[str]) -> tuple[set[str], set[str], set[str]]:
    ordered = sorted(set(recipe_ids), key=lambda recipe: sha256(recipe.encode()).digest())
    reserved = min(len(ordered) // 2, MAX_EVIDENCE_RECIPES)
    holdout_count = max(1, reserved // 4) if reserved >= 2 else 0
    calibration_end = reserved - holdout_count
    return set(ordered[reserved:]), set(ordered[:calibration_end]), set(ordered[calibration_end:reserved])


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
        groups = exposure_groups(seed)
        start = linewidth_nm(seed, groups)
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
    trace = [{"trial": 0, "offsets": list(origin), "cv": start, "error": best_loss, "best_error": best_loss, "changed_keys": 0}]
    for trial in range(1, BUDGET + 1):
        if not candidates or best_loss <= tolerance:
            break
        point = gp.propose(candidates)
        candidates.remove(point)
        cv = start + cd_change_nm(point)
        error = abs(cv - target)
        gp.observe(point, error)
        if (error, sum(abs(offset) for offset in point)) < (best_loss, sum(abs(offset) for offset in best_point)):
            best_point, best_cv, best_loss, best_trial = point, cv, error, trial
        changed_keys = sum(len(group) for offset, group in zip(point, groups, strict=True) if offset)
        trace.append({
            "trial": trial, "offsets": list(point), "cv": cv, "error": error,
            "best_error": best_loss, "changed_keys": changed_keys,
        })

    snapshot = {name: value for name, value in seed.items() if name != CD_COLUMN}
    changes = []
    for offset, group in zip(best_point, groups, strict=True):
        if offset:
            for name in group:
                value = seed[name] + offset
                snapshot[name] = value
                changes.append({"parameter_key": name, "before": str(seed[name]), "after": str(value)})
    snapshot[CD_COLUMN] = best_cv
    return snapshot, {"rule": RULE, "model": MODEL, "trace": trace, "changes": changes, "best_trial": best_trial}


def check(key: str, passed: bool | None, message: str, **metadata) -> dict:
    status = "not_evaluated" if passed is None else "pass" if passed else "fail"
    return {"check_id": key, "status": status, "message": message, **metadata}


def verdict(statuses) -> str:
    values = set(statuses)
    return "fail" if "fail" in values else "not_evaluated" if "not_evaluated" in values else "pass"


def stage(*checks: dict, **details) -> dict:
    return {"status": verdict(item["status"] for item in checks), "checks": list(checks), **details}


def residual(lot: dict) -> float | None:
    observed = lot.get(CD_COLUMN)
    if type(observed) not in (int, float) or not isfinite(observed) or not CD_MIN_NM <= observed <= CD_MAX_NM:
        return None
    try:
        return abs(observed - linewidth_nm(lot, exposure_groups(lot)))
    except ValueError:
        return None


def conformal(
    snapshot: dict, calibration: dict[str, dict], holdout: dict[str, dict], target: float, tolerance: float,
) -> dict:
    calibration_errors = {recipe: error for recipe, lot in calibration.items() if (error := residual(lot)) is not None}
    holdout_errors = {recipe: error for recipe, lot in holdout.items() if (error := residual(lot)) is not None}
    count = len(calibration_errors)
    rank = (COVERAGE_PERCENT * (count + 1) + 99) // 100
    details = {
        "rule_version": CONFORMAL_POLICY, "model_version": MODEL, "policy_version": RULE,
        "calibration_count": count, "calibration_recipe_ids": list(calibration_errors),
        "holdout_count": len(holdout_errors), "holdout_recipe_ids": list(holdout_errors),
        "nominal_coverage": COVERAGE_PERCENT / 100, "observation_source": "synthetic",
        "quantile_rank": rank,
    }
    if calibration.keys() & holdout.keys():
        return stage(check("conformal_cohorts", None, "보정과 독립 시험의 레시피가 겹칩니다."), **details)
    if rank > count:
        return stage(check("conformal_sample", None, "유한한 90% 예측구간에 필요한 보정 레시피가 부족합니다.",
                           observed=str(count), criterion="최소 9개"), **details)

    radius = sorted(calibration_errors.values())[rank - 1]
    center = snapshot[CD_COLUMN]
    lower, upper = center - radius, center + radius
    target_low, target_high = target - tolerance, target + tolerance
    relation = (
        "contained" if target_low <= lower and upper <= target_high
        else "disjoint" if upper < target_low or target_high < lower
        else "overlap"
    )
    details.update(radius_nm=str(radius), interval_nm=[str(lower), str(upper)], target_relation=relation)
    if not holdout_errors:
        return stage(check("conformal_holdout", None, "독립 Train 시험에 사용할 관측 CD가 없습니다."), **details)

    total = len(holdout_errors)
    covered = sum(error <= radius for error in holdout_errors.values())
    details["coverage"] = {"covered": covered, "total": total, "fraction": covered / total}
    return stage(
        check(
            "conformal_holdout", covered * 100 >= COVERAGE_PERCENT * total,
            "독립 Train 시험 레시피의 실제 포함률을 확인했습니다.",
            observed=f"{covered} / {total}개", criterion=f"{COVERAGE_PERCENT}% 이상",
        ),
        **details,
    )


def validate(
    snapshot: dict, seed: dict, evidence: dict, calibration: dict[str, dict], holdout: dict[str, dict],
    target: float, tolerance: float,
) -> dict:
    try:
        groups = exposure_groups(snapshot)
        replay = linewidth_nm(snapshot, groups)
    except ValueError:
        groups = ()
        replay = None
    round_trip = replay is not None and evidence["model"] == MODEL and abs(replay - snapshot[CD_COLUMN]) <= 1e-9
    expected = {name: value for name, value in seed.items() if name != CD_COLUMN}
    declared = {change["parameter_key"]: change for change in evidence["changes"]}
    actual = {name for name in expected if snapshot.get(name) != expected[name]}
    adjustable = {name for group in groups for name in group}
    grounded = (
        snapshot.keys() - {CD_COLUMN} == expected.keys()
        and actual == declared.keys()
        and actual <= adjustable
        and all(str(expected[name]) == declared[name]["before"] and str(snapshot[name]) == declared[name]["after"]
                for name in actual)
    )
    error = abs(replay - target) if replay is not None else None
    modules = {
        "grounding": stage(check("train_seed", grounded, "고정한 변경 목록을 Train 최종 LOT와 추천 설정에 대조했습니다.")),
        "physics_round_trip": stage(
            check("forward_replay", round_trip, "고정 MV에서 합성 노광 응답을 다시 계산해 추천 CD와 대조했습니다.",
                  observed=str(replay) if replay is not None else None, criterion=str(snapshot[CD_COLUMN])),
            check("target_tolerance", error <= tolerance if error is not None else None, "재계산 CD의 목표 오차를 확인했습니다.",
                  observed=f"{error:.8g} nm" if error is not None else None, criterion=f"{tolerance:g} nm 이하"),
            recomputed_cd_nm=str(replay) if replay is not None else None, observation_source="synthetic",
        ),
        "conformal": conformal(snapshot, calibration, holdout, target, tolerance) if round_trip else stage(
            check("forward_replay_required", None, "노광 응답 재계산이 일치해야 컨포멀 구간을 검증할 수 있습니다.")
        ),
    }
    return {"rule_version": RULE, "status": verdict(item["status"] for item in modules.values()), "modules": modules}
