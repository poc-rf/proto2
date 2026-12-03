// Project a saved comparison revision onto the evaluation sheet.
import type { SheetComparison, RecipeTable, SheetOptions, SheetRow, PredictionRef } from "./types";
import { byId } from "../../shared/dom";

function displaySheet(
  data: RecipeTable,
  { evaluation = true, predictionOnly = false, testRecipeId }: SheetOptions = {},
) {
  const indices = evaluation
    ? [
        ...[1, 2, 3, 4].map((lot) =>
          data.columns.findIndex((col) => col.role === "history" && col.lot === lot),
        ),
        data.columns.findIndex((col) => col.role === "prediction" || col.role === "candidate"),
      ]
    : data.columns.map((_, i) => i);
  const columns = indices.map((i) => data.columns[i]);
  const matrix = data.rows.map<SheetRow>((row) => [
    row.parameter_key,
    ...indices.map((i) => row.cells[i]?.raw_value ?? null),
  ]);
  const sources = columns.map((col) => {
    if (!col) return "";
    if (col.method === "gp_bo")
      return col.seed_recipe
        ? "GP-BO 추천 · 시작점 " + col.seed_recipe.recipe_id + " · Train lot4"
        : "GP-BO 추천";
    const origin = col.role === "history" ? "Test 셋 · " : evaluation ? "Train 셋 · " : "";
    return origin + col.recipe_id + " · " + col.recipe_version + " · lot" + (col.lot || col.source_lot || 4);
  });
  const labels = evaluation ? undefined : columns.map((col) => col.recipe_id + " · lot4");
  window.recipeforgeSheet.mount(matrix, {
    sources,
    labels,
    cds: columns.map((col) => col?.cd_nm),
    evaluation,
    predictionOnly,
    testRecipeId,
    matches: data.matches,
    scores: data.scores,
  });
}

function predictionTable(result: SheetComparison) {
  const snapshot: PredictionRef | null | undefined = result.prediction_snapshot || result.candidate;
  if (!snapshot || !result.table) return null;
  const idx = result.table.columns.findIndex((c) =>
    snapshot.kind === "gp_bo"
      ? c.method === "gp_bo"
      : c.recipe_id === snapshot.recipe_id && c.recipe_version === snapshot.recipe_version,
  );
  if (idx < 0) return null;
  const column = { ...result.table.columns[idx], role: "prediction" };
  if (snapshot.cd_nm) column.cd_nm = snapshot.cd_nm;
  const rows = result.table.rows
    .filter((row) => row.cells[idx] != null)
    .map((row) => ({
      parameter_key: row.parameter_key,
      cells: [row.cells[idx]],
    }));
  return { columns: [column], rows };
}

function render(result: SheetComparison | null) {
  const testRecipeId = result?.test_recipe?.recipe_id;
  byId("sheet-status").textContent = result?.state === "evaluated" ? "Test LOT 비교 · 합성 CV" : "";
  if (result?.state === "evaluated" && result.evaluation) displaySheet(result.evaluation, { testRecipeId });
  else if (
    result?.table &&
    (result.state === "manual" || (result.agent_tool === "search" && result.table.columns.length))
  ) {
    displaySheet(result.table, { evaluation: false });
  } else {
    const prediction = result && ["proposed", "fixed"].includes(result.state) && predictionTable(result);
    if (prediction) displaySheet(prediction, { predictionOnly: true, testRecipeId });
    else window.recipeforgeSheet.mount([], { testRecipeId });
  }
}

if (window.recipeforgeRuntime.connected) window.recipeforgeComparisonSheet = { render };

declare global {
  interface Window {
    recipeforgeComparisonSheet: { render: typeof render };
  }
}
