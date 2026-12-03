import { byId } from "../../shared/dom";
import type { SheetRow, SheetValue } from "./types";

const splits = { train: "Train", test: "Test" } as const;
type Split = keyof typeof splits;
interface Catalog {
  parameters: string[];
  recipes: string[];
}
interface Recipe {
  split: Split;
  id: string;
}
interface Columns {
  recipe: Recipe;
  lots: { lot_id: string }[];
  values: Map<string, SheetValue[]>;
}
interface DatasetSheet {
  lots: { lot_id: string }[];
  rows: SheetRow[];
}

const search = byId("dataset-recipe-search");
const results = byId("dataset-recipe-results");
const added = byId("dataset-added-recipes");
const status = byId("dataset-status");
const retry = byId("dataset-retry");
const table = byId("dataset-table");
const sheet = window.recipeforgeSheet.create(table);
const catalogs = new Map<Split, Catalog>();
const columns = new Map<string, Columns>();
let catalogRequest: AbortController | undefined;
let addRequest: AbortController | undefined;
const key = ({ split, id }: Recipe) => JSON.stringify([split, id]);

function renderSheet() {
  const groups = [...columns.values()];
  const parameters = new Set([...catalogs.values()].flatMap((catalog) => catalog.parameters));
  for (const group of groups) for (const name of group.values.keys()) parameters.add(name);
  const labels = groups.flatMap((group) => group.lots.map(({ lot_id }) =>
    lot_id.startsWith(group.recipe.id + "_") ? lot_id : group.recipe.id + " · " + lot_id,
  ));
  const sources = groups.flatMap((group) => group.lots.map(({ lot_id }) =>
    splits[group.recipe.split] + " · " + group.recipe.id + " · " + lot_id,
  ));
  const rows = [...parameters].map<SheetRow>((name) => [
    name, ...groups.flatMap(({ values, lots }) => values.get(name) ?? lots.map(() => null)),
  ]);
  sheet.mount(rows, {
    labels, sources, emptyColumns: Math.max(0, 4 - labels.length), evaluation: false, showCD: false,
  });
}

function renderAdded() {
  const items = [...columns].map(([id, { recipe }]) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "×";
    button.setAttribute("aria-label", splits[recipe.split] + " " + recipe.id + " 컬럼 제거");
    button.onclick = () => {
      columns.delete(id);
      renderSheet();
      renderAdded();
      renderResults();
      status.textContent = recipe.id + " 컬럼을 제거했습니다.";
      search.focus();
    };
    item.append(splits[recipe.split] + " · " + recipe.id, button);
    return item;
  });
  added.replaceChildren(...items);
  byId("dataset-added-row").hidden = items.length === 0;
}

function renderResults() {
  const query = search.value.trim().toLocaleLowerCase();
  results.replaceChildren();
  results.hidden = !query || !catalogs.size;
  if (results.hidden) return;
  const matches = [...catalogs].flatMap(([split, catalog]) => catalog.recipes
    .filter((id) => id.toLocaleLowerCase().includes(query))
    .map((id): Recipe => ({ split, id }))
  );
  if (!matches.length) {
    const empty = document.createElement("li");
    empty.textContent = "일치하는 레시피가 없습니다.";
    results.append(empty);
    return;
  }
  for (const recipe of matches) {
    const item = document.createElement("li");
    const tag = document.createElement("span");
    tag.className = "dataset-split-tag";
    tag.textContent = splits[recipe.split];
    const name = document.createElement("span");
    name.textContent = recipe.id;
    const button = document.createElement("button");
    button.type = "button";
    button.disabled = !!addRequest || columns.has(key(recipe));
    button.append(tag, name, columns.has(key(recipe)) ? "추가됨" : "+ 추가");
    button.onclick = () => void addRecipe(recipe);
    item.append(button);
    results.append(item);
  }
}

async function addRecipe(recipe: Recipe) {
  const id = key(recipe);
  if (addRequest || columns.has(id)) return;
  const request = new AbortController();
  addRequest = request;
  renderResults();
  status.textContent = recipe.id + " LOT 불러오는 중";
  try {
    const data = await window.recipeforgeRuntime.request<DatasetSheet>(
      "/api/datasets/" + recipe.split + "?" + new URLSearchParams({ recipe_id: recipe.id }),
      { signal: request.signal, errorMessage: "레시피 LOT를 불러올 수 없습니다." },
    );
    if (request.signal.aborted) return;
    columns.set(id, {
      recipe, lots: data.lots,
      values: new Map(data.rows.map(([name, ...values]) => [name, values])),
    });
    status.textContent = `${recipe.id} · LOT ${data.lots.length}개 추가`;
    renderSheet();
    renderAdded();
    search.value = "";
    search.focus();
  } catch (error) {
    if (!request.signal.aborted)
      status.textContent = error instanceof Error ? error.message : "레시피를 불러올 수 없습니다.";
  } finally {
    if (addRequest === request) {
      addRequest = undefined;
      renderResults();
    }
  }
}

async function loadCatalogs() {
  catalogRequest?.abort();
  const request = new AbortController();
  catalogRequest = request;
  const sources = Object.keys(splits) as Split[];
  status.textContent = "파라미터와 레시피 목록을 불러오는 중";
  retry.hidden = true;
  const entries = await Promise.allSettled(sources.map((split) =>
    window.recipeforgeRuntime.request<Catalog>("/api/datasets/" + split + "/catalog", {
      signal: request.signal,
    }),
  ));
  if (request.signal.aborted) return;
  const missing: string[] = [];
  catalogs.clear();
  sources.forEach((split, index) => {
    const entry = entries[index];
    if (entry.status === "fulfilled") catalogs.set(split, entry.value);
    else missing.push(splits[split]);
  });
  search.disabled = !catalogs.size;
  retry.hidden = missing.length === 0;
  status.textContent = missing.length
    ? missing.join("·") + " 목록을 불러올 수 없습니다."
    : "이름으로 검색하고 레시피를 추가하세요.";
  renderSheet();
  renderResults();
}

search.oninput = renderResults;
search.onkeydown = (event) => {
  if (event.key === "Escape" && !results.hidden) {
    event.preventDefault();
    results.hidden = true;
  }
  if (event.key === "Enter" && !event.isComposing && !results.hidden) {
    const first = results.querySelector<HTMLButtonElement>("button:not(:disabled)");
    if (first) {
      event.preventDefault();
      first.click();
    }
  }
  if (event.key === "ArrowDown" && !results.hidden) {
    const first = results.querySelector<HTMLButtonElement>("button:not(:disabled)");
    if (first) {
      event.preventDefault();
      first.focus();
    }
  }
};
search.onfocus = renderResults;
results.onkeydown = (event) => {
  if (event.key === "Escape") {
    event.preventDefault();
    search.focus();
    results.hidden = true;
  }
};
renderSheet();
retry.onclick = () => void loadCatalogs();
window.recipeforgeDatasets = {
  open: () => void loadCatalogs(),
  close() {
    catalogRequest?.abort();
    addRequest?.abort();
    addRequest = undefined;
  },
};

declare global {
  interface Window {
    recipeforgeDatasets: { open(): void; close(): void };
  }
}
