// Column sorting and filtering preserve the raw values used for selection and copying.
import { node as element } from "../../shared/dom";
import type { MatchStatus, SheetRow, SheetValue } from "./types";

type CellKind = "number" | "text" | "blank" | "missing";
interface GridFilter {
  op: string;
  first: string;
  second: string;
  selected: Set<SheetValue> | null;
}

const collator = new Intl.Collator("ko", { sensitivity: "variant" });
const previousViews = new WeakMap<HTMLTableElement, () => void>();
const { kind, compareNumbers } = window.recipeforgeParameterValues;
const labelFor = (name: string, control: HTMLInputElement) => {
  const label = element("label");
  control.setAttribute("aria-label", name);
  label.append(control, document.createTextNode(name));
  return label;
};
const rawLabel = (raw: SheetValue) => {
  if (raw === null) return "항목 없음";
  if (raw === "") return "값 없음";
  return ["값 없음", "항목 없음"].includes(raw) ? "“" + raw + "” (문자열)" : raw;
};
const kindOf = (raw: SheetValue, column: number): CellKind => (column === 0 ? "text" : kind(raw));
const order = { number: 0, text: 1, blank: 2, missing: 3 };

function compare(a: SheetValue, b: SheetValue, column: number, direction = 1) {
  const aKind = kindOf(a, column),
    bKind = kindOf(b, column);
  // Blank CSV records and absent parameters stay at the bottom in either direction.
  if (aKind !== bKind)
    return (order[aKind] - order[bKind]) * (order[aKind] < 2 && order[bKind] < 2 ? direction : 1);
  if (a === null || b === null) return 0;
  if (aKind === "number") return direction * compareNumbers(a, b);
  return aKind === "text" ? direction * collator.compare(a, b) : 0;
}

const numericConditions = [
  ["num-eq", "숫자 같음 (=)"],
  ["gt", "초과 (>)"],
  ["gte", "이상 (≥)"],
  ["lt", "미만 (<)"],
  ["lte", "이하 (≤)"],
  ["between", "범위 안 (양 끝 포함)"],
];
const textConditions = [
  ["contains", "텍스트 포함"],
  ["text-eq", "텍스트 같음"],
  ["starts", "텍스트로 시작"],
];

function matches(raw: SheetValue, column: number, filter: GridFilter) {
  if (filter.selected && !filter.selected.has(raw)) return false;
  const op = filter.op;
  if (op === "all") return true;
  const kind = kindOf(raw, column);
  if (op === "blank" || op === "missing") return kind === op;
  if (raw === null) return false;
  if (kind === "text") {
    const text = raw.toLocaleLowerCase(),
      operand = filter.first.toLocaleLowerCase();
    if (op === "contains") return text.includes(operand);
    if (op === "starts") return text.startsWith(operand);
    return op === "text-eq" && text === operand;
  }
  if (kind !== "number" || !numericConditions.some(([id]) => id === op)) return false;
  const cmp = compareNumbers(raw, filter.first);
  switch (op) {
    case "num-eq":
      return cmp === 0;
    case "gt":
      return cmp > 0;
    case "gte":
      return cmp >= 0;
    case "lt":
      return cmp < 0;
    case "lte":
      return cmp <= 0;
    default:
      return cmp >= 0 && compareNumbers(raw, filter.second) <= 0;
  }
}

function positionMenu(menu: HTMLElement, trigger: HTMLElement) {
  const rect = trigger.getBoundingClientRect();
  const below = innerHeight - rect.bottom - 8,
    above = rect.top - 8;
  const upwards = below < Math.min(330, above);
  menu.style.maxHeight = Math.max(100, upwards ? above : below) + "px";
  menu.style.left = Math.max(8, Math.min(rect.left, innerWidth - menu.offsetWidth - 8)) + "px";
  menu.style.top = (upwards ? Math.max(8, rect.top - menu.offsetHeight - 2) : rect.bottom + 2) + "px";
}

function populateMenu(
  menu: HTMLFormElement,
  trigger: HTMLButtonElement,
  columnValues: SheetValue[],
  kinds: Set<CellKind>,
  applied: GridFilter | undefined,
  commit: (filter: GridFilter | null) => void,
) {
  menu.replaceChildren();
  const condition = element("select");
  condition.setAttribute("aria-label", "조건");
  const options = [["all", "조건 없음"]];
  if (kinds.has("text")) options.push(...textConditions);
  if (kinds.has("number")) options.push(...numericConditions);
  if (kinds.has("blank")) options.push(["blank", "값 없음"]);
  if (kinds.has("missing")) options.push(["missing", "항목 없음"]);
  for (const [key, label] of options) condition.add(new Option(label, key));
  condition.value = applied?.op || "all";
  const range = element("div");
  range.className = "grid-filter-range";
  const first = element("input"),
    second = element("input");
  first.value = applied?.first || "";
  second.value = applied?.second || "";
  const updateCondition = () => {
    const op = condition.value,
      between = op === "between";
    const numeric = numericConditions.some(([key]) => op === key);
    range.hidden = ["all", "blank", "missing"].includes(op);
    first.required = !range.hidden;
    second.required = between;
    second.hidden = !between;
    first.inputMode = second.inputMode = numeric ? "decimal" : "text";
    first.placeholder = between ? "최솟값" : "조건값";
    second.placeholder = "최댓값";
    first.setAttribute("aria-label", first.placeholder);
    second.setAttribute("aria-label", second.placeholder);
    first.setCustomValidity("");
    second.setCustomValidity("");
  };
  condition.onchange = updateCondition;
  first.oninput = second.oninput = () => {
    first.setCustomValidity("");
    second.setCustomValidity("");
  };
  range.append(first, second);
  updateCondition();

  const search = element("input");
  search.type = "search";
  search.placeholder = "값 검색";
  search.setAttribute("aria-label", "값 검색");
  const selected = new Set(applied?.selected || columnValues);
  const all = element("input");
  all.type = "checkbox";
  const selectAll = labelFor("전체 선택", all);
  selectAll.className = "grid-filter-all";
  const list = element("div");
  list.className = "grid-filter-options";
  list.setAttribute("role", "group");
  list.setAttribute("aria-label", "값 선택");
  const more = element("button", "더 보기");
  more.type = "button";
  more.className = "grid-filter-more";
  let results = columnValues,
    limit = 100;
  function updateAll() {
    const count = results.reduce<number>((n, raw) => n + Number(selected.has(raw)), 0);
    all.checked = results.length > 0 && count === results.length;
    all.indeterminate = count > 0 && count < results.length;
    all.disabled = !results.length;
  }
  function showOptions() {
    list.replaceChildren();
    for (const raw of results.slice(0, limit)) {
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.checked = selected.has(raw);
      checkbox.onchange = () => {
        if (checkbox.checked) selected.add(raw);
        else selected.delete(raw);
        updateAll();
      };
      list.append(labelFor(rawLabel(raw), checkbox));
    }
    if (!results.length) list.append(element("span", "검색 결과 없음"));
    more.hidden = results.length <= limit;
    updateAll();
  }
  search.oninput = () => {
    const term = search.value.toLocaleLowerCase();
    results = columnValues.filter((raw) => rawLabel(raw).toLocaleLowerCase().includes(term));
    limit = 100;
    showOptions();
  };
  all.onchange = () => {
    for (const raw of results) {
      if (all.checked) selected.add(raw);
      else selected.delete(raw);
    }
    showOptions();
  };
  more.onclick = () => {
    limit += 100;
    showOptions();
  };
  showOptions();

  const actions = element("div");
  actions.className = "grid-filter-actions";
  const clear = element("button", "초기화");
  clear.type = "button";
  clear.className = "plain";
  const apply = element("button", "적용");
  apply.type = "submit";
  apply.className = "action";
  function finish(filter: GridFilter | null) {
    commit(filter);
    menu.hidePopover();
    trigger.focus({ preventScroll: true });
  }
  clear.onclick = () => finish(null);
  menu.onsubmit = (event) => {
    event.preventDefault();
    const op = condition.value;
    if (numericConditions.some(([key]) => key === op)) {
      for (const input of op === "between" ? [first, second] : [first]) {
        if (kind(input.value) === "number") continue;
        input.setCustomValidity("비교할 숫자를 입력하세요.");
        input.reportValidity();
        return;
      }
      if (op === "between" && compareNumbers(first.value, second.value) > 0) {
        second.setCustomValidity("최댓값은 최솟값 이상이어야 합니다.");
        second.reportValidity();
        return;
      }
    }
    const subset = selected.size === columnValues.length ? null : selected;
    finish(
      op === "all" && !subset ? null : { op, first: first.value, second: second.value, selected: subset },
    );
  };
  actions.append(clear, apply);
  menu.append(condition, range, search, selectAll, list, more, actions);
}

function mount(table: HTMLTableElement, matrix: SheetRow[], verdicts: MatchStatus[][]) {
  previousViews.get(table)?.();
  const body = table.querySelector<HTMLTableSectionElement>("[data-sheet-rows]") || table.tBodies[0];
  const headings = table.tHead!.querySelector<HTMLTableRowElement>("[data-sheet-headings]")!;
  const headers = Array.from(headings.cells);
  const entries = Array.from(body.rows, (row, index) => ({ row, data: matrix[index], index }));
  const filters = new Map<number, GridFilter>();
  const accuracyFilters = new Map<number, string>();
  const evaluation = table.hasAttribute("data-evaluation");
  const listeners = new AbortController();
  let sorted = -1,
    direction = 0,
    visible = entries.length;
  table.tHead!.querySelector(".grid-filters")?.remove();
  const filterRow = table.tHead!.insertRow();
  filterRow.className = "grid-filters";
  function notifyView() {
    table.dispatchEvent(
      new CustomEvent("recipeforge:grid-view", { bubbles: true, detail: { total: entries.length, visible } }),
    );
  }
  function apply() {
    visible = 0;
    for (const { row, data, index } of entries) {
      row.hidden = false;
      for (const [column, verdict] of accuracyFilters) {
        if (verdicts[index]?.[column - 1] !== verdict) {
          row.hidden = true;
          break;
        }
      }
      if (row.hidden) continue;
      for (const [column, filter] of filters) {
        if (!matches(data[column], column, filter)) {
          row.hidden = true;
          break;
        }
      }
      if (!row.hidden) visible++;
    }
    notifyView();
  }
  headers.forEach((th, column) => {
    const td = filterRow.insertCell();
    if (th.hasAttribute("data-sheet-placeholder")) {
      td.dataset.sheetPlaceholder = "";
      return;
    }
    const original = th.querySelector(".grid-sort-label")?.textContent ?? th.textContent;
    const sort = element("button");
    sort.type = "button";
    sort.className = "grid-sort";
    sort.setAttribute("aria-label", original + " 정렬");
    sort.disabled = !entries.length;
    const label = element("span", original);
    label.className = "grid-sort-label";
    const mark = element("span");
    mark.className = "grid-sort-mark";
    mark.setAttribute("aria-hidden", "true");
    if (th.dataset.testRecipe) {
      const recipe = "test-" + th.dataset.testRecipe;
      const prefix = element("span", recipe);
      prefix.className = "grid-test-recipe";
      sort.append(prefix, document.createTextNode(" · "));
      sort.setAttribute("aria-description", "비교 중인 Test 레시피 " + th.dataset.testRecipe);
      th.title = recipe + " · " + original;
    }
    sort.append(label, mark);
    th.replaceChildren(sort);
    th.removeAttribute("aria-sort");
    sort.onclick = () => {
      direction = sorted !== column ? 1 : direction === 1 ? -1 : direction === -1 ? 0 : 1;
      sorted = direction ? column : -1;
      for (const header of headers) {
        const active = header === th && direction;
        if (active) header.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
        else header.removeAttribute("aria-sort");
        const marker = header.querySelector(".grid-sort-mark");
        if (marker) marker.textContent = active ? (direction === 1 ? "↑" : "↓") : "";
      }
      const ordered = entries.slice();
      if (direction)
        ordered.sort(
          (a, b) => compare(a.data[column], b.data[column], column, direction) || a.index - b.index,
        );
      const fragment = document.createDocumentFragment();
      for (const { row } of ordered) fragment.append(row);
      body.append(fragment);
      notifyView();
    };
    if (evaluation && column === headers.length - 1) return;
    const trigger = element("button", "전체");
    trigger.type = "button";
    trigger.className = "grid-filter";
    trigger.disabled = !entries.length;
    trigger.setAttribute("aria-label", original + " 필터");
    trigger.setAttribute("aria-pressed", "false");
    if (evaluation && column > 0) {
      const controls = element("div");
      controls.className = "grid-lot-filters";
      const accuracy = element("select");
      accuracy.setAttribute("aria-label", original + " 예측 대비 오차");
      accuracy.title = original + " 예측 대비 오차 · 수치 ±10%, 코드는 원문 일치";
      accuracy.disabled = !verdicts.length;
      for (const [key, label] of [
        ["all", "전체"],
        ["within", "오차 이내"],
        ["outside", "오차 초과"],
      ]) {
        accuracy.add(new Option(label, key));
      }
      accuracy.onchange = () => {
        if (accuracy.value === "all") accuracyFilters.delete(column);
        else accuracyFilters.set(column, accuracy.value);
        accuracy.classList.toggle("active", accuracyFilters.has(column));
        apply();
      };
      trigger.classList.add("grid-value-filter");
      trigger.title = original + " 값 필터";
      trigger.textContent = "";
      controls.append(accuracy, trigger);
      td.append(controls);
    } else td.append(trigger);
    const menu = element("form");
    menu.popover = "auto";
    menu.className = "grid-filter-menu";
    menu.setAttribute("aria-label", original + " 필터");
    trigger.popoverTargetElement = menu;
    menu.onkeydown = (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      menu.hidePopover();
      trigger.focus({ preventScroll: true });
    };
    let distinct: SheetValue[] | undefined;
    let kinds: Set<CellKind> | undefined;
    menu.addEventListener("beforetoggle", (event) => {
      if (event.newState !== "open") return;
      distinct ??= Array.from(new Set(entries.map(({ data }) => data[column]))).sort((a, b) =>
        compare(a, b, column),
      );
      kinds ??= new Set(distinct.map((raw) => kindOf(raw, column)));
      populateMenu(menu, trigger, distinct, kinds, filters.get(column), (filter) => {
        if (filter) filters.set(column, filter);
        else filters.delete(column);
        if (!trigger.classList.contains("grid-value-filter"))
          trigger.textContent = filter ? "필터 적용" : "전체";
        trigger.setAttribute("aria-pressed", String(Boolean(filter)));
        apply();
      });
    });
    menu.addEventListener("toggle", (event) => {
      if (event.newState === "open") {
        positionMenu(menu, trigger);
        menu.querySelector("select")!.focus({ preventScroll: true });
      }
    });
    td.append(menu);
  });
  function alignOpenMenu() {
    const menu = filterRow.querySelector<HTMLElement>(":popover-open");
    if (menu) positionMenu(menu, menu.parentElement!.querySelector<HTMLButtonElement>(".grid-filter")!);
  }
  table.parentElement!.addEventListener("scroll", alignOpenMenu, { passive: true, signal: listeners.signal });
  window.addEventListener("resize", alignOpenMenu, { signal: listeners.signal });
  previousViews.set(table, () => {
    listeners.abort();
    filterRow.querySelector<HTMLElement>(":popover-open")?.hidePopover();
    if (!direction && !filters.size && !accuracyFilters.size) return;
    const fragment = document.createDocumentFragment();
    for (const { row } of entries) {
      if (row.parentElement !== body) continue;
      row.hidden = false;
      fragment.append(row);
    }
    body.append(fragment);
  });
  apply();
}
window.recipeforgeGrid = { mount };

declare global {
  interface Window {
    recipeforgeGrid: { mount: typeof mount };
  }
}
