"""Rank Train recipes, freeze a recipe snapshot and evaluate against held-out LOTs."""

import json
from datetime import datetime, timezone
from hashlib import sha256
import re
from uuid import uuid4

from backend.errors import WorkspaceError
from backend.ports import RecipeReader
from backend.workspace import recommendation
from pipelines.synthetic_cd import CD_COLUMN, exposure_groups


EXAMPLE_TARGET = 42.4
EXAMPLE_TOLERANCE_NM = 0.2
EXAMPLE_QUERY = f"목표 합성 CD {EXAMPLE_TARGET:g} nm, 허용오차 ±{EXAMPLE_TOLERANCE_NM:g} nm로 Train 레시피를 추천해줘."


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def number(value: float) -> str:
    return f"{value:.8g}"


def reference(recipe: dict) -> dict:
    return {name: recipe[name] for name in ("recipe_id", "recipe_version")}


def display_value(value) -> str | None:
    return str(value) if value is not None else None


def matches_value(value: str, baseline: str) -> bool:
    try:
        expected = float(baseline)
        return abs(float(value) - expected) <= abs(expected) * 0.1
    except ValueError:
        return value == baseline


def table(columns: list[dict], readings: list[dict]) -> dict:
    parameters = dict.fromkeys(key for row in readings for key in row if key.startswith("mv_"))
    return {
        "columns": columns,
        "rows": [
            {
                "parameter_key": name,
                "cells": [
                    {"raw_value": display_value(row[name]), "source_record": i}
                    if row.get(name) is not None else None
                    for row in readings
                ],
            }
            for i, name in enumerate(parameters, start=1)
        ],
    }


def source_ref(split: str, recipe: dict, lot: str) -> str:
    return f"{split}:{recipe['recipe_version']}:{recipe['recipe_id']}:{lot}"


def column(split: str, recipe: dict, lot: dict, index: int, role: str) -> dict:
    return {
        **reference(recipe), "role": role, "lot": index,
        "provenance": {"source_ref": source_ref(split, recipe, lot["lot_id"])},
        "cd_nm": {
            "value": display_value(lot.get(CD_COLUMN)), "source": "synthetic",
            "source_ref": CD_COLUMN, "unit": "nm",
        },
    }


class ComparisonWorkflow:
    def __init__(self, data: RecipeReader):
        self.data = data

    def common(self, conversation: str, request: str, state: str) -> dict:
        return {
            "comparison_id": "cmp-" + uuid4().hex,
            "comparison_request_id": request,
            "conversation_id": conversation,
            "revision": 1,
            "state": state,
            "updated_at": timestamp(),
            "cv_unit": "nm",
        }

    def rank(
        self, conversation: str, request: str, target: float, tolerance: float,
        question: str,
    ) -> dict:
        train = self.data.targets("train")
        if not train:
            raise WorkspaceError(422, "empty_train", "Train에 합성 CD가 있는 레시피가 없습니다.")
        test_refs = self.data.recipe_refs("test")
        if {recipe["recipe_id"] for recipe in test_refs} & {recipe["recipe_id"] for recipe in self.data.recipe_refs("train")}:
            raise WorkspaceError(422, "split_overlap", "Train과 Test의 레시피 ID가 겹칩니다.")
        # Pin a reference using IDs alone. Test LOT values are read after the recommendation is fixed.
        test = min(test_refs, key=lambda recipe: recipe["recipe_id"], default=None)
        eligible, calibration, holdout = recommendation.split_train([recipe["recipe_id"] for recipe in train])
        ranked = sorted(
            (recipe for recipe in train if recipe["recipe_id"] in eligible),
            key=lambda recipe: (abs(recipe["value"] - target), recipe["recipe_id"]),
        )
        scores = [
            {
                **reference(recipe), "representative_cd_nm": number(recipe["value"]),
                "distance_nm": number(abs(recipe["value"] - target)), "rank": index,
            }
            for index, recipe in enumerate(ranked, start=1)
        ]
        return {
            **self.common(conversation, request, "ranked"),
            "agent_tool": "recommend", "scores": scores, "eligible": [reference(row) for row in scores],
            "table": {"columns": [], "rows": []}, "test_recipe": test, "test_refs": test_refs,
            "target": target, "tolerance": tolerance, "question": question,
            "calibration_ids": sorted(calibration), "holdout_ids": sorted(holdout),
            "comparison_reply": [{
                "text": f"목표 합성 CD {number(target)} nm에 가장 가까운 Train 시작 후보는 {ranked[0]['recipe_id']}입니다."
            }],
        }

    def start_recommendation(
        self, conversation: str, request: str, target: float, tolerance: float,
        question: str,
    ) -> dict:
        ranked = self.rank(conversation, request, target, tolerance, question)
        if not ranked["test_recipe"]:
            raise WorkspaceError(422, "empty_test", "평가에 사용할 Test 레시피가 없습니다.")
        proposed = self.propose(ranked, ranked["eligible"][0])
        result = self.confirm(proposed)
        predicted = result["prediction_snapshot"]["cd_nm"]["value"]
        test_recipe = result["test_recipe"]["recipe_id"]
        summary = f"추천 합성 CD {number(predicted)} nm를 Test 레시피 {test_recipe}의 네 LOT와 비교했습니다."
        evaluation = result["evaluation"]
        if evaluation["scores"]:
            match_percent = evaluation["scores"][-1]["percent"]
            verdict = "통과" if evaluation["lot4_passed"] else "미달"
            summary += f" LOT4 MV 일치율은 {number(match_percent)}%로 90% 기준 {verdict}입니다."
        return {**result, "comparison_reply": [{"text": summary}]}

    def example(self, conversation: str, request: str) -> dict:
        return self.start_recommendation(
            conversation, request, EXAMPLE_TARGET, EXAMPLE_TOLERANCE_NM, EXAMPLE_QUERY,
        )

    def train_lot(self, recipe: dict) -> tuple[dict, dict]:
        if self.data.version("train") != recipe["recipe_version"]:
            raise WorkspaceError(409, "dataset_changed", "Train 데이터가 바뀌었습니다. 새 비교를 실행하세요.")
        history = self.data.history("train", recipe["recipe_id"])
        if self.data.version("train") != recipe["recipe_version"]:
            raise WorkspaceError(409, "dataset_changed", "Train 데이터가 조회 중 바뀌었습니다.")
        return column("train", recipe, history[-1], len(history), "reference"), history[-1]

    def manual(self, conversation: str, request: str, refs: list[dict]) -> dict:
        sources = [self.train_lot(ref) for ref in refs]
        return {
            **self.common(conversation, request, "manual"),
            "references": refs,
            "table": table([col for col, _ in sources], [row for _, row in sources]),
            "comparison_reply": [{"text": f"Train 레시피 {len(refs)}개의 최종 LOT를 나란히 표시했습니다."}],
        }

    def propose(self, comparison: dict, recipe: dict) -> dict:
        if recipe not in comparison.get("eligible", []):
            raise WorkspaceError(422, "candidate_invalid", "현재 비교의 Train 후보를 선택하세요.")
        col, lot = self.train_lot(recipe)
        snapshot, evidence = recommendation.proposal(lot, comparison["target"], comparison["tolerance"])
        digest = sha256(json.dumps(
            {"seed": col["provenance"]["source_ref"], "snapshot": snapshot, "rule": evidence["rule"]},
            sort_keys=True, allow_nan=False,
        ).encode()).hexdigest()
        prediction_source = {"source_ref": f"gp_bo:{digest}"}
        cd = {"value": snapshot[CD_COLUMN], "source": "synthetic", "unit": "nm",
              "source_ref": evidence["model"]}
        col.update(role="prediction", method="gp_bo", seed_recipe=recipe, cd_nm=cd, provenance=prediction_source)
        return {
            **comparison, "state": "proposed", "candidate": recipe,
            "table": table([col], [snapshot]), "snapshot": snapshot, "search": evidence,
            "prediction_snapshot": {
                **recipe, "kind": "gp_bo", "cd_nm": cd, "provenance": prediction_source,
            },
            "comparison_reply": [{
                "text": f"{recipe['recipe_id']}의 최종 LOT에서 GP-BO로 합성 CD {number(snapshot[CD_COLUMN])} nm를 제안했습니다."
            }],
        }

    def confirm(self, comparison: dict) -> dict:
        updated = {**comparison, "state": "fixed"}
        if "search" in updated:
            version = updated["candidate"]["recipe_version"]
            if self.data.version("train") != version:
                raise WorkspaceError(409, "dataset_changed", "Train 데이터가 바뀌었습니다. 새 비교를 실행하세요.")
            _, seed = self.train_lot(updated["candidate"])
            calibration_ids = updated.get("calibration_ids", [])
            holdout_ids = updated.get("holdout_ids", [])
            fields = [CD_COLUMN, *(name for group in exposure_groups(seed) for name in group)]
            samples = self.data.final_lots("train", sorted(set(calibration_ids + holdout_ids)), fields)
            calibration = {recipe: samples[recipe] for recipe in calibration_ids if recipe in samples}
            holdout = {recipe: samples[recipe] for recipe in holdout_ids if recipe in samples}
            if self.data.version("train") != version:
                raise WorkspaceError(409, "dataset_changed", "Train 데이터가 검증 중 바뀌었습니다.")
            updated["validation"] = recommendation.validate(
                updated["snapshot"], seed, updated["search"], calibration, holdout, updated["target"], updated["tolerance"]
            )
        if updated["test_recipe"]:
            updated = self.evaluate(updated)
        return updated

    def evaluate(self, comparison: dict) -> dict:
        recipe = comparison["test_recipe"]
        if not recipe:
            raise WorkspaceError(409, "test_required", "추천을 준비할 때 Test 레시피를 지정하세요.")
        if self.data.version("test") != recipe["recipe_version"]:
            raise WorkspaceError(409, "dataset_changed", "Test 데이터가 바뀌었습니다. 새 비교를 실행하세요.")
        rows = self.data.history("test", recipe["recipe_id"])
        lots = {}
        for row in rows:
            lot_id = row["lot_id"]
            suffix = re.search(r"[0-9]+$", lot_id) if isinstance(lot_id, str) else None
            lot_number = suffix[0].lstrip("0") if suffix else ""
            lots[lot_number] = row
        lot_numbers = ("1", "2", "3", "4")
        if len(rows) != len(lot_numbers) or lots.keys() != set(lot_numbers):
            raise WorkspaceError(422, "invalid_history", "Test 레시피에는 LOT 1부터 4까지 각각 하나씩 필요합니다.")
        if self.data.version("test") != recipe["recipe_version"]:
            raise WorkspaceError(409, "dataset_changed", "Test 데이터가 조회 중 바뀌었습니다.")
        history = [lots[number] for number in lot_numbers]
        evaluation = table(
            [column("test", recipe, row, i, "history") for i, row in enumerate(history, start=1)]
            + comparison["table"]["columns"],
            [*history, comparison["snapshot"]],
        )
        rows = evaluation["rows"]
        matches = [
            [
                "unavailable" if not cell or not row["cells"][-1]
                else "within" if matches_value(cell["raw_value"], row["cells"][-1]["raw_value"]) else "outside"
                for cell in row["cells"][:-1]
            ]
            for row in rows
        ]
        evaluation["matches"] = matches
        evaluation["scores"] = [
            {
                "matched": states.count("within"),
                "total": len(states),
                "unavailable": states.count("unavailable"),
                "percent": 100 * states.count("within") / len(states),
            }
            for states in zip(*matches)
        ]
        final = evaluation["scores"][-1] if evaluation["scores"] else None
        evaluation["lot4_passed"] = final["matched"] * 10 >= final["total"] * 9 if final else None
        return {
            **comparison, "state": "evaluated", "evaluation": evaluation,
            "comparison_reply": [{"text": "고정한 추천과 Test의 네 LOT를 비교했습니다. 수치형 MV는 예측값의 ±10% 범위로 비교했습니다."}],
        }
