// Selection follows visible row order. Copy reads the original, unformatted values.
import type { SheetRow, SheetValue } from "./types";

interface CellRange {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

const mounts = new WeakMap<HTMLTableElement, () => void>();
const steps: Record<string, [number, number]> = {
  ArrowLeft: [0, -1],
  ArrowRight: [0, 1],
  ArrowUp: [-1, 0],
  ArrowDown: [1, 0],
};
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));
function tsvField(value: SheetValue) {
  const raw = value ?? "";
  return /["\r\n\t]/.test(raw) ? '"' + raw.replaceAll('"', '""') + '"' : raw;
}

function mount(table: HTMLTableElement, matrix: SheetRow[]) {
  mounts.get(table)?.();
  const body = table.querySelector<HTMLTableSectionElement>("[data-sheet-rows]")!;
  const viewport = table.parentElement!;
  const rawRows = new Map(Array.from(body.rows, (row, index) => [row, matrix[index]]));
  const listeners = new AbortController();
  const options = { signal: listeners.signal };
  let rows: HTMLTableRowElement[] = [];
  let rowIndices = new Map<Element, number>();
  let anchor: HTMLTableCellElement | null = null,
    cursor: HTMLTableCellElement | null = null,
    tabStop: HTMLTableCellElement | null = null;
  let range: CellRange | null = null;
  let pointer: { id: number; x: number; y: number } | null = null;
  let frame = 0;

  function cellFor(target: EventTarget | null) {
    const cell = target instanceof Element ? target.closest<HTMLTableCellElement>("td,th") : null;
    return cell?.parentElement?.parentElement === body ? cell : null;
  }
  function setTabStop(cell: HTMLTableCellElement | null | undefined) {
    if (tabStop) tabStop.tabIndex = -1;
    tabStop = cell ?? null;
    if (cell) cell.tabIndex = 0;
  }
  // Keep the interior of an expanding or shrinking rectangle untouched.
  function paintDifference(area: CellRange | null, keep: CellRange | null, selected: boolean) {
    if (!area) return;
    for (let r = area.top; r <= area.bottom; r++) {
      const overlaps = keep && r >= keep.top && r <= keep.bottom;
      if (overlaps && area.left >= keep.left && area.right <= keep.right) continue;
      for (let c = area.left; c <= area.right; c++) {
        if (!overlaps || c < keep.left || c > keep.right) {
          rows[r].cells[c].classList.toggle("sheet-range", selected);
        }
      }
    }
  }
  function clear() {
    paintDifference(range, null, false);
    cursor?.classList.remove("sheet-cursor");
    anchor = cursor = range = null;
  }
  function select(from: HTMLTableCellElement, to: HTMLTableCellElement) {
    if (from === anchor && to === cursor) return;
    if (!from.parentElement || !to.parentElement) return;
    const a = rowIndices.get(from.parentElement),
      b = rowIndices.get(to.parentElement);
    if (a === undefined || b === undefined) return;
    const next = {
      top: Math.min(a, b),
      bottom: Math.max(a, b),
      left: Math.min(from.cellIndex, to.cellIndex),
      right: Math.max(from.cellIndex, to.cellIndex),
    };
    paintDifference(range, next, false);
    paintDifference(next, range, true);
    cursor?.classList.remove("sheet-cursor");
    anchor = from;
    cursor = to;
    range = next;
    cursor.classList.add("sheet-cursor");
    setTabStop(cursor);
  }
  function endDrag() {
    if (!pointer) return;
    const id = pointer.id;
    pointer = null;
    cancelAnimationFrame(frame);
    frame = 0;
    if (table.hasPointerCapture(id)) table.releasePointerCapture(id);
  }
  function resetView() {
    endDrag();
    clear();
    rows = Array.from(body.rows).filter((row) => !row.hidden);
    rowIndices = new Map(rows.map((row, index) => [row, index]));
    setTabStop(rows[0]?.cells[0]);
  }
  function extendAtPointer() {
    const box = viewport.getBoundingClientRect();
    const top = Math.max(box.top, table.tHead!.getBoundingClientRect().bottom);
    const viewBottom = box.top + viewport.clientHeight;
    const bottom = table.tFoot!.hidden
      ? viewBottom
      : Math.min(viewBottom, table.tFoot!.getBoundingClientRect().top);
    if (top >= bottom) return;
    if (!pointer || !anchor) return;
    const { x, y } = pointer;
    const data = body.getBoundingClientRect();
    const firstY = Math.max(top, data.top),
      lastY = Math.min(bottom, data.bottom);
    if (firstY >= lastY) return;
    const cell = cellFor(
      document.elementFromPoint(
        clamp(x, box.left + 1, box.left + viewport.clientWidth - 1),
        clamp(y, firstY + 1, lastY - 1),
      ),
    );
    if (cell && cell !== cursor) {
      select(anchor, cell);
      cell.focus({ preventScroll: true });
    }
    // Continue extending when the pointer is held at a scrollable edge.
    const edgeStep = (pos: number, start: number, end: number) =>
      pos < start + 12 ? -16 : pos > end - 12 ? 16 : 0;
    const dx = edgeStep(x, box.left, box.left + viewport.clientWidth);
    const dy = edgeStep(y, top, bottom);
    const oldX = viewport.scrollLeft,
      oldY = viewport.scrollTop;
    if (dx || dy) viewport.scrollBy(dx, dy);
    if (oldX !== viewport.scrollLeft || oldY !== viewport.scrollTop) scheduleExtension();
  }
  function scheduleExtension() {
    if (!frame)
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (pointer) extendAtPointer();
      });
  }

  function focusVisibleCell(cell: HTMLTableCellElement) {
    cell.focus({ preventScroll: true });
    const box = viewport.getBoundingClientRect();
    const top = Math.max(box.top, table.tHead!.getBoundingClientRect().bottom);
    const viewportBottom = box.top + viewport.clientHeight;
    const bottom = table.tFoot!.hidden
      ? viewportBottom
      : Math.min(viewportBottom, table.tFoot!.getBoundingClientRect().top);
    const bounds = cell.getBoundingClientRect();
    const right = box.left + viewport.clientWidth;
    const left = cell.parentElement!.firstElementChild!.getBoundingClientRect().right;
    const dy = bounds.top < top ? bounds.top - top : Math.max(0, bounds.bottom - bottom);
    const dx =
      cell.cellIndex === 0 ? 0 : bounds.left < left ? bounds.left - left : Math.max(0, bounds.right - right);
    if (dx || dy) viewport.scrollBy(dx, dy);
  }

  for (const row of body.rows) for (const cell of row.cells) cell.tabIndex = -1;
  resetView();
  table.addEventListener("recipeforge:grid-view", resetView, options);
  table.addEventListener(
    "focusin",
    (event) => {
      const cell = cellFor(event.target);
      if (cell && cell !== cursor) select(cell, cell);
    },
    options,
  );
  table.addEventListener(
    "pointerdown",
    (event) => {
      const cell = cellFor(event.target);
      if (!cell || !event.isPrimary || event.button !== 0 || event.pointerType === "touch") return;
      event.preventDefault();
      endDrag();
      select(event.shiftKey ? anchor || cell : cell, cell);
      cell.focus({ preventScroll: true });
      pointer = { id: event.pointerId, x: event.clientX, y: event.clientY };
      table.setPointerCapture(event.pointerId);
    },
    options,
  );
  table.addEventListener(
    "pointermove",
    (event) => {
      if (pointer?.id !== event.pointerId) return;
      pointer.x = event.clientX;
      pointer.y = event.clientY;
      scheduleExtension();
    },
    options,
  );
  table.addEventListener(
    "pointerup",
    (event) => {
      if (pointer?.id !== event.pointerId) return;
      const cell = cellFor(document.elementFromPoint(event.clientX, event.clientY));
      if (cell && anchor) {
        select(anchor, cell);
        cell.focus({ preventScroll: true });
      }
      endDrag();
    },
    options,
  );
  for (const type of ["pointercancel", "lostpointercapture"] as const) {
    table.addEventListener(
      type,
      (event) => {
        if (pointer?.id === event.pointerId) endDrag();
      },
      options,
    );
  }
  table.addEventListener(
    "click",
    (event) => {
      if (event.detail !== 0 && (!("pointerType" in event) || event.pointerType !== "touch")) return;
      const cell = cellFor(event.target);
      if (cell) {
        select(cell, cell);
        cell.focus({ preventScroll: true });
      }
    },
    options,
  );
  table.addEventListener(
    "keydown",
    (event) => {
      const cell = cellFor(event.target);
      if (!cell || event.isComposing || event.altKey || !rows.length) return;
      if ((event.ctrlKey || event.metaKey) && !event.shiftKey && event.key.toLowerCase() === "a") {
        event.preventDefault();
        const lastRow = rows[rows.length - 1];
        const lastCell = lastRow.cells[lastRow.cells.length - 1];
        select(rows[0].cells[0], lastCell);
        lastCell.focus({ preventScroll: true });
        return;
      }
      if (event.ctrlKey || event.metaKey || !Object.hasOwn(steps, event.key)) return;
      event.preventDefault();
      const [dy, dx] = steps[event.key];
      const rowIndex = cell.parentElement && rowIndices.get(cell.parentElement);
      if (rowIndex == null) return;
      const row = rows[clamp(rowIndex + dy, 0, rows.length - 1)];
      const next = row.cells[clamp(cell.cellIndex + dx, 0, row.cells.length - 1)];
      select(event.shiftKey ? anchor || cell : next, next);
      focusVisibleCell(next);
    },
    options,
  );
  document.addEventListener(
    "copy",
    (event) => {
      if (!cellFor(document.activeElement) || !range || !event.clipboardData) return;
      const { left, right } = range;
      const text = rows
        .slice(range.top, range.bottom + 1)
        .map((row) =>
          rawRows
            .get(row)!
            .slice(left, right + 1)
            .map(tsvField)
            .join("\t"),
        )
        .join("\r\n");
      event.clipboardData.setData("text/plain", text);
      event.preventDefault();
    },
    options,
  );
  mounts.set(table, () => {
    listeners.abort();
    endDrag();
    clear();
  });
}
window.recipeforgeSelection = { mount };

declare global {
  interface Window {
    recipeforgeSelection: { mount: typeof mount };
  }
}
