// The saved comparison supplies raw strings in source order. Sorting and filtering only change the view.
import type { CdReading, LotScore, MatchStatus, SheetOptions, SheetRow } from "./types";
import { byId } from "../../shared/dom";

const evaluationLabels = ["lot1", "lot2", "lot3", "lot4", "예측"];
const percent = new Intl.NumberFormat("ko", { maximumFractionDigits: 1 });
const cdSources = { synthetic: "합성 CD", assumed: "가정 CD", provided: "제공 CD", unavailable: "CD 미제공" };
const matchLabels = { within: "허용 범위 이내", outside: "허용 범위 밖", unavailable: "비교할 값 없음" };

function create(table: HTMLTableElement) {
  const body = table.querySelector<HTMLTableSectionElement>("[data-sheet-rows]")!;
  const filler = table.querySelector<HTMLTableSectionElement>("[data-sheet-filler]")!;
  const emptyResult = table.querySelector<HTMLTableSectionElement>("[data-sheet-filter-empty]")!;
  const scroll = table.parentElement!;
  const head = table.tHead!;
  const toolbars = Array.from(head.querySelectorAll<HTMLTableRowElement>("[data-sheet-toolbar]"));

  function renderRows(matrix: SheetRow[], matches: MatchStatus[][], predictionOnly: boolean, emptyColumns: number) {
    const rows = document.createDocumentFragment();
    for (const [index, [key, ...values]] of matrix.entries()) {
      const row = document.createElement("tr");
      const heading = document.createElement("th");
      heading.scope = "row";
      heading.textContent = key;
      row.append(heading);
      for (const [col, value] of values.entries()) {
        const cell = row.insertCell();
        if (col >= values.length - emptyColumns) {
          cell.dataset.sheetPlaceholder = "";
          continue;
        }
        if (predictionOnly && col < 4) continue;
        cell.textContent = value === null ? "항목 없음" : value === "" ? "값 없음" : value;
        if (value === "") cell.classList.add("empty");
        const status = matches[index]?.[col];
        if (status) {
          cell.dataset.match = status;
          cell.title = matchLabels[status];
          cell.setAttribute("aria-description", cell.title);
        }
      }
      rows.append(row);
    }
    body.replaceChildren(rows);
  }

  function sizeGrid() {
    if (!scroll.clientHeight) return;
    const remaining = Math.max(
      0,
      scroll.clientHeight -
        table.tHead!.offsetHeight -
        table.tFoot!.offsetHeight -
        body.offsetHeight -
        emptyResult.offsetHeight,
    );
    const count = Math.ceil(remaining / 32);
    const columns = Array.from(head.querySelector<HTMLTableRowElement>("[data-sheet-headings]")!.cells);
    const width = columns.length;
    if (filler.rows.length && filler.rows[0].cells.length !== width) filler.replaceChildren();
    while (filler.rows.length > count) filler.deleteRow(-1);
    while (filler.rows.length < count) {
      const row = filler.insertRow();
      for (let i = 0; i < width; i++) row.insertCell();
    }
    for (const row of filler.rows)
      columns.forEach((column, index) => {
        row.cells[index].toggleAttribute("data-sheet-placeholder", column.hasAttribute("data-sheet-placeholder"));
      });
    filler.style.setProperty("--last-grid-height", (remaining % 32 || 32) + "px");
  }

  function renderSummary(scores: LotScore[]) {
    const summary = table.tFoot!.insertRow();
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = "일치 / 전체";
    label.title =
      "수치는 예측값의 ±10% 이내, 문자와 코드는 원문 일치. 분모는 필터 적용 전 전체 파라미터입니다.";
    summary.append(label);
    for (const [index, lot] of evaluationLabels.slice(0, 4).entries()) {
      const cell = summary.insertCell();
      const score = scores[index];
      if (!score?.total) {
        cell.textContent = "—";
        cell.setAttribute("aria-label", lot + " · 평가 결과 없음");
        continue;
      }
      const rate = percent.format(score.percent ?? 0) + "%";
      cell.textContent = score.matched + "/" + score.total + " · " + rate;
      cell.title =
        lot +
        " · " +
        score.total +
        "개 중 " +
        score.matched +
        "개 일치 · " +
        rate +
        " · 비교할 값 없음 " +
        score.unavailable +
        "개";
      cell.setAttribute("aria-label", cell.title);
    }
    summary.insertCell().textContent = "기준";
  }

  function numericCD(cd: CdReading | null | undefined) {
    if (cd?.source === "unavailable" || (typeof cd?.value !== "number" && typeof cd?.value !== "string"))
      return null;
    // CD is a measurement, so a leading zero does not denote a recipe code.
    const value = String(cd.value)
      .trim()
      .replace(/^([+-]?)0+(?=\d)/, "$1");
    return window.recipeforgeParameterValues.kind(value) === "number" && Number.isFinite(Number(value))
      ? value
      : null;
  }

  function renderCD(labels: string[], sources: string[], values: (CdReading | undefined | null)[]) {
    const row = table.tHead!.insertRow();
    row.className = "grid-cd";
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = values.some((reading) => reading?.unit === "normalized") ? "합성 CV (0–1)" : "CD (nm)";
    row.append(label);
    labels.forEach((heading, i) => {
      const cd = values[i];
      const value = numericCD(cd);
      const cell = row.insertCell();
      cell.textContent = value !== null ? window.recipeforgeParameterValues.formatCD(value) : "—";
      const details = [
        sources[i],
        value !== null && cd ? cdSources[cd.source] || "CD" : "CD 미제공",
        value !== null && cd ? cd.value + (cd.unit === "normalized" ? "" : " nm") : cd?.reason,
        cd?.source_ref,
        cd?.generator_version,
      ];
      cell.title = details.filter(Boolean).join(" · ");
      cell.setAttribute("aria-label", heading + " · " + cell.title);
    });
  }

  function mount(
    matrix: SheetRow[],
    {
      labels = evaluationLabels,
      emptyColumns = 0,
      sources = [],
      cds = [],
      evaluation = true,
      showCD = true,
      predictionOnly = false,
      matches = [],
      scores = [],
      testRecipeId,
    }: SheetOptions = {},
  ) {
    table.toggleAttribute("data-evaluation", evaluation);
    table.style.minWidth = labels.length > 5 ? (labels.length + 1) * 112 + "px" : "";
    for (const row of Array.from(head.rows)) if (!toolbars.includes(row)) row.remove();
    const heading = head.insertRow();
    heading.dataset.sheetHeadings = "";
    const placeholders = Array.from({ length: emptyColumns }, () => "");
    for (const [index, text] of ["파라미터", ...labels, ...placeholders].entries()) {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = text;
      if (index > labels.length) {
        th.dataset.sheetPlaceholder = "";
        th.setAttribute("aria-label", "빈 LOT 컬럼 " + (index - labels.length));
      }
      if (index === 0) {
        th.className = "key-head";
        if (testRecipeId) th.dataset.testRecipe = testRecipeId;
      }
      if (evaluation && index === labels.length) th.className = "pred-head";
      if (sources[index - 1]) th.title = sources[index - 1];
      heading.append(th);
    }
    if (showCD) renderCD(labels, sources, cds);
    for (const toolbar of toolbars) toolbar.cells[0].colSpan = heading.cells.length;
    emptyResult.rows[0].cells[0].colSpan = heading.cells.length;
    table.tFoot!.replaceChildren();
    table.tFoot!.hidden = !evaluation;
    const padded = emptyColumns
      ? matrix.map<SheetRow>(([name, ...values]) => [name, ...values, ...placeholders])
      : matrix;
    renderRows(padded, matches, predictionOnly, emptyColumns);
    if (evaluation) renderSummary(scores);
    scroll.scrollTo(0, 0);
    window.recipeforgeSelection.mount(table, padded);
    window.recipeforgeGrid.mount(table, padded, matches);
  }

  table.addEventListener("recipeforge:grid-view", (event) => {
    const { total, visible } = event.detail;
    emptyResult.hidden = !total || visible > 0;
    sizeGrid();
  });
  const observer = new ResizeObserver(sizeGrid);
  observer.observe(scroll);
  observer.observe(table.tHead!);
  return { mount };
}

window.recipeforgeSheet = { ...create(byId("parameter-sheet")), create };

declare global {
  interface Window {
    recipeforgeSheet: ReturnType<typeof create> & { create: typeof create };
  }
}
