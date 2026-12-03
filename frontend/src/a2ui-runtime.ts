import { A2uiLitElement, A2uiSurface, type LitComponentApi } from "@a2ui/lit";
import { MessageProcessor, STRICT_VALIDATION, type ActionPayload } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import type {
  CreateSurfaceMessage,
  UpdateComponentsMessage,
  UpdateDataModelMessage,
} from "@a2ui/web_core/v1_0";
import { html, nothing, render } from "lit";
import { attachSurfaceNavigation } from "./surface-navigation";

export type SurfaceMessage = CreateSurfaceMessage | UpdateComponentsMessage | UpdateDataModelMessage;
export type AnswerContext = ActionPayload["context"] & { question_id: string; command?: string };
type Component = { id: string; component: string; [property: string]: unknown };
declare global {
  interface Window {
    recipeforgeA2ui: { mountSurface: typeof mountSurface };
  }
}

const tableRoles = new Map([
  ["table", "table"],
  ["table-header", "row"],
  ["table-row", "row"],
  ["table-heading", "columnheader"],
  ["table-cell", "cell"],
]);

function object(value: unknown): Record<string, unknown> | undefined {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;
}

// The SDK accepts catalog-specific properties on each node. Read only the fields
// needed to restore saved RecipeForge questions; the Basic Catalog validates the rest.
function isComponent(value: unknown): value is Component {
  const node = object(value);
  return typeof node?.id === "string" && typeof node.component === "string";
}

function restoreComponents(
  message: UpdateComponentsMessage,
  answers: unknown,
  roles: Map<string, string>,
): UpdateComponentsMessage {
  const update = message.updateComponents;
  const nodes: unknown[] = update.components;
  if (!nodes.every(isComponent)) throw new Error("질문 구성요소를 읽을 수 없습니다.");
  const reserved = new Set(nodes.map((node) => node.id));
  const ids = new Map<string, string>();
  let next = 0;
  for (const node of nodes) {
    if (!node.id.includes("-")) continue;
    let id: string;
    do {
      id = "restored_" + next++;
    } while (reserved.has(id));
    ids.set(node.id, id);
  }
  const rewrite = (id: string) => ids.get(id) || id;
  const components = nodes.map((node) => {
    const id = rewrite(node.id);
    const extensions = object(object(node["@metadata"])?.extensions);
    const role = object(extensions?.recipeforge)?.role;
    if (typeof role === "string") roles.set(id, role);
    const event = object(object(node.action)?.event);
    const context = object(event?.context);
    let variant: string | undefined;
    if (node.component === "Button" && event?.name === "answer" && !context?.command) {
      const path = object(context?.value)?.["@path"];
      if (path === "/value" || path === "/selected") variant = "primary";
      else if (typeof path === "string" && path.startsWith("/answers/"))
        variant = object(answers)?.[path.slice("/answers/".length)] === "confirm" ? "primary" : "default";
    }
    return {
      ...node,
      id,
      ...(typeof node.child === "string" && { child: rewrite(node.child) }),
      ...(Array.isArray(node.children) && {
        children: node.children.map((child: unknown) => (typeof child === "string" ? rewrite(child) : child)),
      }),
      ...(variant && { variant }),
    };
  });
  return { ...message, updateComponents: { ...update, components } };
}

export function mountSurface(
  host: HTMLElement,
  messages: readonly SurfaceMessage[],
  onAnswer?: (answer: AnswerContext) => void,
): () => void {
  const processor = new MessageProcessor<LitComponentApi>(
    [basicCatalog],
    (action) => {
      const { question_id, command } = action.context;
      if (
        action.name === "answer" &&
        typeof question_id === "string" &&
        question_id === action.surfaceId &&
        (command === undefined || typeof command === "string")
      ) {
        onAnswer?.({ ...action.context, question_id, ...(command === undefined ? {} : { command }) });
      }
    },
    {
      version: "1.0",
      validationConfig: {
        ...STRICT_VALIDATION,
        targetVersion: "1.0",
        allowedMessages: ["createSurface", "updateDataModel", "updateComponents"],
      },
    },
  );
  const prefix = "field-" + window.recipeforgeRuntime.randomUUID();
  const targetPicker = host.dataset.questionField === "test";
  const reference = host.classList.contains("a2ui-reference");
  const styleRoles = new Map<string, string>();
  function styleElement(element: Node) {
    if (!(element instanceof A2uiLitElement)) return;
    const id = element.context?.componentModel?.id;
    if (!id) return;
    const role = styleRoles.get(id);
    const previous = element.dataset.rfStyle;
    if (role !== previous) {
      if (role) element.dataset.rfStyle = role;
      else delete element.dataset.rfStyle;
    }
    const tableRole = role && tableRoles.get(role);
    if (tableRole && element.getAttribute("role") !== tableRole) element.setAttribute("role", tableRole);
    else if (!tableRole && previous && tableRoles.has(previous)) element.removeAttribute("role");
  }
  let selectedTarget = "";
  function labelFields() {
    if (styleRoles.size) host.querySelectorAll("*").forEach(styleElement);
    if (reference) {
      for (const element of host.querySelectorAll<A2uiLitElement>("a2ui-basic-row, a2ui-basic-column")) {
        const id = element.context?.componentModel?.id;
        if (id) element.dataset.component = id;
      }
    }
    const fields = host.querySelectorAll("a2ui-basic-textfield, a2ui-choicepicker");
    fields.forEach((field, index) => {
      const label = field.querySelector("label");
      const control = field.querySelector<HTMLInputElement | HTMLTextAreaElement>(
        "input.a2ui-textfield, textarea.a2ui-textfield",
      );
      if (control && label) {
        control.id ||= prefix + "-" + index;
        label.htmlFor = control.id;
        if (control instanceof HTMLInputElement && control.type === "number") control.step = "any";
      }
      const group = field.querySelector(".a2ui-choice-picker");
      if (group && label) {
        label.id ||= prefix + "-label-" + index;
        group.setAttribute("role", "group");
        group.setAttribute("aria-labelledby", label.id);
      }
      const filter = field.querySelector<HTMLInputElement>(".a2ui-filter-input");
      if (filter) {
        const hint = targetPicker ? "레시피 ID 또는 목표 CD 검색" : "선택지 검색";
        filter.placeholder = hint;
        filter.setAttribute("aria-label", hint);
      }
      if (targetPicker && group && label) {
        let status = field.querySelector(".target-result-count");
        if (!status) {
          status = document.createElement("output");
          status.className = "target-result-count";
          label.after(status);
        }
        const count = group.childElementCount;
        const selected = group.querySelector("input:checked");
        if (selected?.parentElement)
          selectedTarget = selected.parentElement.textContent.trim().split("\n")[0];
        const summary = count ? count.toLocaleString("ko-KR") + "개" : "검색 결과 없음";
        const message = selectedTarget && !selected ? summary + " · " + selectedTarget + " 선택됨" : summary;
        if (status.textContent !== message) status.textContent = message;
      }
    });
  }
  const observer = new MutationObserver((records) => {
    if (records.some((record) => record.type === "childList")) labelFields();
    else for (const record of records) styleElement(record.target);
  });
  const disposeNavigation = attachSurfaceNavigation(host);
  function dispose() {
    disposeNavigation();
    host.removeEventListener("change", labelFields);
    observer.disconnect();
    render(nothing, host);
    processor.dispose();
  }
  try {
    const model = messages.find(
      (m): m is UpdateDataModelMessage => "updateDataModel" in m && m.updateDataModel.path === "/",
    );
    const answers = object(model?.updateDataModel.value)?.answers;
    const frames = messages.map((m) =>
      "updateComponents" in m ? restoreComponents(m, answers, styleRoles) : m,
    );
    const errors = processor.processMessagesWithErrors(frames);
    const surfaces = [...processor.getSurfaces().values()];
    if (errors.length || surfaces.length !== 1)
      throw new Error(errors[0]?.error?.message || "질문 구성요소를 읽을 수 없습니다.");
    // Basic Catalog renders controls in light DOM and updates their roles after each commit.
    observer.observe(host, {
      childList: true,
      subtree: true,
      ...(styleRoles.size && { attributeFilter: ["role"] }),
    });
    if (targetPicker) host.addEventListener("change", labelFields);
    const surface: A2uiSurface["surface"] = surfaces[0];
    render(html`<a2ui-surface .surface=${surface}></a2ui-surface>`, host);
    return dispose;
  } catch (error) {
    dispose();
    throw error;
  }
}
