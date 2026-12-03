import { byId } from "../../shared/dom";
import type { SheetRow } from "./types";

interface DatasetSheet {
  filename: string;
  recipe_count: number;
  lots: { recipe_id: string; lot_id: string }[];
  rows: SheetRow[];
}

function startDatasetView() {
  const select = byId("evaluation-dataset");
  const status = byId("sheet-status");
  const sheet = window.recipeforgeSheet;
  byId("evaluation-dataset-controls").hidden = false;
  byId("dataset-preview-link").hidden = false;
  byId("runtime-label").textContent = "Parquet 데이터";
  byId("stage-heading").textContent = "레시피 평가표";

  let pending: AbortController | undefined;
  async function load() {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    const filename = select.selectedOptions[0].textContent;
    status.textContent = filename + " 불러오는 중";
    sheet.mount([], { labels: [], evaluation: false, showCD: false });
    try {
      const data = await window.recipeforgeRuntime.request<DatasetSheet>("/api/datasets/" + select.value, {
        signal: request.signal,
        errorMessage: filename + "을 불러올 수 없습니다. processed 폴더를 확인하세요.",
      });
      if (request.signal.aborted) return;
      const sources = data.lots.map(({ recipe_id, lot_id }) => recipe_id + " · " + lot_id);
      const labels = data.lots.map(({ recipe_id, lot_id }) =>
        lot_id.startsWith(recipe_id + "_") ? lot_id : recipe_id + " · " + lot_id,
      );
      sheet.mount(data.rows, { labels, sources, evaluation: false, showCD: false });
      status.textContent = data.lots.length
        ? `${data.filename} · ${data.recipe_count}개 레시피 · ${data.lots.length}개 LOT`
        : "데이터셋에 LOT가 없습니다.";
    } catch (error) {
      if (!request.signal.aborted)
        status.textContent = error instanceof Error ? error.message : "데이터셋을 불러올 수 없습니다.";
    }
  }

  select.onchange = () => void load();
  void load();
}

if (window.recipeforgeRuntime.datasetView) startDatasetView();
