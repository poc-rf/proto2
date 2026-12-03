import { byId } from "../../shared/dom";
import { requestFailure } from "../../shared/request-error";
import type { ChatSession, DatasetSelection, ScenarioRef } from "./contracts";
interface DatasetVersion extends ScenarioRef {
  label?: string;
  example_query?: string;
  reference_count: number;
  test_count: number;
}
interface ListedVersion extends DatasetVersion {
  displayName: string;
  shortVersion: string;
}
interface DatasetPicker {
  close(focus?: boolean): void;
  open(): void;
  render(): void;
  load(): Promise<void>;
  selection(chat: ChatSession | null): DatasetSelection | null;
}
declare global {
  interface Window {
    recipeforgeDatasetPicker(
      active: () => ChatSession | null,
      changed: (chat: ChatSession) => void,
    ): DatasetPicker;
  }
}

// Published train and test versions for the currently open conversation draft.
window.recipeforgeDatasetPicker = (active, changed) => {
  const button = byId("datasets-button");
  const menu = byId("datasets-menu");
  const status = byId("datasets-status");
  const example = byId("example-description");
  const genericQuery = example.textContent;
  const controls = { train: byId("dataset-train"), test: byId("dataset-test") };
  const key = (ref: ScenarioRef) => JSON.stringify([ref.scenario_id, ref.scenario_version]);
  const ref = (row: ScenarioRef) => ({
    scenario_id: row.scenario_id,
    scenario_version: row.scenario_version,
  });
  let catalog: ListedVersion[] = [];
  let catalogReady = false;
  let error = "";
  let loading: Promise<void> | null;
  button.hidden = false;

  function versionLabels(rows: DatasetVersion[]): ListedVersion[] {
    const versions = [...new Set(rows.map((row) => row.scenario_version))].sort();
    const prefixes = new Map(
      versions.map((version, index) => {
        const neighbors = [versions[index - 1], versions[index + 1]];
        let length = 8;
        while (length < version.length && neighbors.some((v) => v?.startsWith(version.slice(0, length))))
          length++;
        return [version, version.slice(0, length)];
      }),
    );
    const counts = new Map<string, number>();
    const identity = (row: DatasetVersion) =>
      JSON.stringify([row.label || row.scenario_id, row.scenario_version]);
    for (const row of rows) counts.set(identity(row), (counts.get(identity(row)) || 0) + 1);
    return rows.map((row) => ({
      ...row,
      shortVersion: prefixes.get(row.scenario_version)!,
      displayName: (counts.get(identity(row)) ?? 0) > 1 ? row.scenario_id : row.label || row.scenario_id,
    }));
  }

  function selection(chat: ChatSession | null): DatasetSelection | null {
    if (chat?.datasets) return chat.datasets;
    if (catalog.length === 1) return { train: ref(catalog[0]), test: ref(catalog[0]) };
    return null;
  }
  function render() {
    const chat = active();
    button.disabled = !chat;
    const selected = selection(chat);
    const sameDataset = selected?.train && selected.test && key(selected.train) === key(selected.test);
    const train = selected?.train;
    const query = sameDataset && train && catalog.find((row) => key(row) === key(train))?.example_query;
    example.textContent = query || genericQuery;
    byId("start-example").disabled = !catalogReady;
    if (menu.hidden) return;
    for (const role of ["train", "test"] as const) {
      const select = controls[role];
      const placeholder = new Option("데이터셋 선택", "");
      placeholder.disabled = catalog.length <= 1 || Boolean(chat?.record?.dataset_selection);
      const options = [placeholder];
      const count = role === "train" ? "reference_count" : "test_count";
      for (const row of catalog) {
        if (row[count] === 0) continue;
        const option = new Option(`${row.displayName} · ${row[count]}개 · ${row.shortVersion}`, key(row));
        option.title = `${row.scenario_id} · ${row.scenario_version}`;
        options.push(option);
      }
      select.replaceChildren(...options);
      select.value = selected?.[role] ? key(selected[role]) : "";
      select.title = select.selectedOptions[0]?.title || "";
      select.disabled = !chat || Boolean(chat.turn) || options.length === 1;
    }
    status.textContent =
      error || (catalog.length ? "" : loading ? "불러오는 중…" : "게시된 데이터셋이 없습니다.");
    status.hidden = !status.textContent;
  }
  function load() {
    if (loading) {
      render();
      return loading;
    }
    error = "";
    loading = window.recipeforgeRuntime
      .request<{ items: DatasetVersion[] }>("/api/scenarios")
      .then(({ items }) => {
        catalog = versionLabels(items);
      })
      .catch((cause: unknown) => {
        error = requestFailure(cause).message;
      })
      .finally(() => {
        catalogReady = true;
        loading = null;
        render();
      });
    render();
    return loading;
  }
  function close(focus = false) {
    menu.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (focus) button.focus({ preventScroll: true });
  }
  function open() {
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    void load();
    if (!controls.train.disabled) controls.train.focus({ preventScroll: true });
  }
  button.onclick = () => (menu.hidden ? open() : close(true));
  for (const role of ["train", "test"] as const) {
    const select = controls[role];
    select.onchange = () => {
      const row = catalog.find((item) => key(item) === select.value);
      const chat = active();
      if (!chat || chat.turn) return;
      chat.datasets = { ...selection(chat), [role]: row ? ref(row) : null };
      if (!chat.datasets.train && !chat.datasets.test) chat.datasets = null;
      chat.datasetsEdited = true;
      changed(chat);
      render();
    };
  }
  for (const type of ["pointerdown", "focusin"]) {
    document.addEventListener(type, (event) => {
      if (
        !menu.hidden &&
        event.target instanceof Node &&
        !menu.contains(event.target) &&
        !button.contains(event.target)
      )
        close();
    });
  }
  document.addEventListener("keydown", (event) => {
    if (!menu.hidden && event.key === "Escape") {
      event.preventDefault();
      close(true);
    }
  });
  return { close, open, selection, render, load };
};
