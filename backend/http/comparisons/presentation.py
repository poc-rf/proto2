"""Render saved comparison states and source selections for the web client."""

from collections.abc import Callable

from backend.a2ui import surfaces
from backend.workspace.comparisons import reference, table
from backend.errors import missing_recipe


def present(comparison: dict) -> dict:
    result = {key: value for key, value in comparison.items() if key not in {"snapshot", "references", "test_refs", "calibration_ids", "holdout_ids", "search"}}
    surface = f"comparison_{comparison['comparison_id']}_{comparison['revision']}"
    if comparison["state"] == "ranked":
        unit = " nm" if comparison["cv_unit"] == "nm" else ""
        options = [f"{r['recipe_id']} · {r['representative_cd_nm']}{unit}" for r in comparison["scores"]]
        result["candidate_a2ui_messages"] = surfaces.surface(
            surface,
            [surfaces.picker("selection", "추천에 사용할 Train 레시피", options),
             *surfaces.button(surface, "candidate", "추천안 생성", value="selection"),
             *surfaces.button(surface, "sources", "Train 셋 원본 찾기")],
            {"selection": ["option:0"]},
        )
    elif comparison["state"] == "proposed":
        result["candidate_a2ui_messages"] = surfaces.surface(
            surface, surfaces.button(surface, "confirm_recommendation", "추천 확정")
        )
    elif comparison["state"] == "fixed" and comparison["test_refs"]:
        result["evaluation_targets"] = comparison["test_refs"]
        result["candidate_a2ui_messages"] = surfaces.surface(
            surface,
            [surfaces.picker("test", "홀드아웃 Test 레시피", [r["recipe_id"] for r in comparison["test_refs"]]),
             *surfaces.button(surface, "evaluate", "Test 셋 이력과 비교", value="test")],
            {"test": ["option:0"]},
        )
    return result

def sources(comparison: dict, index: int | None, read_lot: Callable[[dict], tuple[dict, dict]]) -> dict:
    refs = comparison.get("references") or [reference(score) for score in comparison.get("scores", [])]
    surface = f"sources_{comparison['comparison_id']}_{comparison['revision']}"
    if not refs:
        raise missing_recipe()
    if index is None:
        return {
            "a2ui_messages": surfaces.surface(
                surface, [surfaces.picker("recipes", "Train 원본", [r["recipe_id"] for r in refs]),
                          *surfaces.button(surface, "choose_source", "원본 열기", column="recipes"),
                          *surfaces.button(surface, "dismiss", "닫기")], {"recipes": ["option:0"]},
            ),
            "table": {"columns": [], "rows": []},
        }
    if not 0 <= index < len(refs):
        raise missing_recipe()
    col, lot = read_lot(refs[index])
    source = table([col], [lot])
    return {
        "table": source,
        "a2ui_messages": surfaces.surface(
            surface,
            [surfaces.picker("parameters", refs[index]["recipe_id"], [
                row["parameter_key"] for row in source["rows"]
            ]),
             *surfaces.button(surface, "source", "원본 값 확인", row="parameters", column="column"),
             *surfaces.button(surface, "dismiss", "닫기")],
            {"parameters": [], "column": ["option:0"]},
        ),
    }
