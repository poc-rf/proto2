import { byId } from "../../shared/dom";
import { requestFailure } from "../../shared/request-error";
import type { ChatSession, DatasetSelection, ScenarioRef } from "./contracts";

interface DatasetVersion extends ScenarioRef {
  example_query?: string;
  reference_count: number;
  test_count: number;
}

declare global {
  interface Window {
    recipeforgeDatasetPicker(
      active: () => ChatSession | null,
      changed: (chat: ChatSession) => void,
    ): {
      close(focus?: boolean): void;
      render(): void;
      load(): Promise<void>;
      defaultScope(): ScenarioRef | null;
    };
  }
}

const roles = ["train", "test"] as const;
const defaultId = "processed";
const key = (ref: ScenarioRef) => JSON.stringify([ref.scenario_id, ref.scenario_version]);
const reference = ({ scenario_id, scenario_version }: ScenarioRef): ScenarioRef => ({
  scenario_id,
  scenario_version,
});

window.recipeforgeDatasetPicker = (active, changed) => {
  const button = byId("datasets-button");
  const menu = byId("datasets-menu");
  const status = byId("datasets-status");
  const controls = { train: byId("dataset-train"), test: byId("dataset-test") };
  let catalog: DatasetVersion[] = [];
  let loading: Promise<void> | null = null;
  let error = "";
  button.hidden = false;

  function render() {
    const chat = active();
    button.disabled = !chat;
    if (menu.hidden) return;
    const named = catalog.filter((row) => row.scenario_id !== defaultId);
    for (const role of roles) {
      const select = controls[role];
      const selected = chat?.datasets?.[role];
      const options = [new Option("선택 안 함", "")];
      for (const row of named) {
        if (!(role === "train" ? row.reference_count : row.test_count)) continue;
        options.push(new Option(row.scenario_id + "-" + role, key(row)));
      }
      if (selected && selected.scenario_id !== defaultId && !options.some((option) => option.value === key(selected))) {
        const stale = new Option(selected.scenario_id + "-" + role + " (이전 버전)", key(selected));
        stale.disabled = true;
        options.push(stale);
      }
      select.replaceChildren(...options);
      select.value = selected && selected.scenario_id !== defaultId ? key(selected) : "";
      select.disabled = !chat || Boolean(chat.turn || chat.record?.question_id) || options.length === 1;
    }
    status.textContent = error || (loading ? "불러오는 중…" : "");
    status.hidden = !status.textContent;
  }

  function load() {
    if (loading) return loading;
    error = "";
    loading = window.recipeforgeRuntime.request<{ items: DatasetVersion[] }>("/api/scenarios")
      .then(({ items }) => {
        catalog = items;
        const query = catalog.find((row) => row.scenario_id === defaultId)?.example_query;
        if (query) byId("example-description").textContent = query;
      })
      .catch((cause: unknown) => {
        error = requestFailure(cause).message;
      })
      .finally(() => {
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

  button.onclick = () => {
    if (!menu.hidden) return close(true);
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    void load();
    if (!controls.train.disabled) controls.train.focus({ preventScroll: true });
  };

  for (const role of roles) {
    controls[role].onchange = () => {
      const chat = active();
      if (!chat || chat.turn || chat.record?.question_id) return;
      const row = catalog.find((item) => key(item) === controls[role].value);
      const selection: DatasetSelection = { ...chat.datasets, [role]: row ? reference(row) : null };
      chat.datasets = selection.train || selection.test ? selection : null;
      changed(chat);
      render();
    };
  }
  for (const type of ["pointerdown", "focusin"]) {
    document.addEventListener(type, (event) => {
      if (!menu.hidden && event.target instanceof Node && !menu.contains(event.target) && !button.contains(event.target))
        close();
    });
  }
  document.addEventListener("keydown", (event) => {
    if (menu.hidden || event.key !== "Escape") return;
    event.preventDefault();
    close(true);
  });
  return {
    close, render, load,
    defaultScope() {
      const row = catalog.find((item) => item.scenario_id === defaultId);
      return row ? reference(row) : null;
    },
  };
};
