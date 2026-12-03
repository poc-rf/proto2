import type { RecommendationReport } from "./types";
import { byId } from "../../shared/dom";

const validationPanels = byId("dashboard-validation-panels");
const resultPanels = byId("dashboard-result-panels");
const search = byId("dashboard-panel-search");
const sections = [...byId("dashboard-charts").querySelectorAll<HTMLElement>(".chart-section")];
const tabs = [...document.querySelectorAll<HTMLElement>(".run-tabs [role=tab]")];
const time = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "short" });

function selectTab(tab: HTMLElement) {
  for (const item of tabs) {
    const selected = item === tab;
    item.setAttribute("aria-selected", String(selected));
    item.tabIndex = selected ? 0 : -1;
    byId(item.getAttribute("aria-controls")!).hidden = !selected;
  }
}
for (const [index, tab] of tabs.entries()) {
  tab.onclick = () => selectTab(tab);
  tab.onkeydown = (event) => {
    const positions: Record<string, number> = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    const target = positions[event.key];
    if (target === undefined) return;
    event.preventDefault();
    selectTab(tabs[target]);
    tabs[target].focus();
  };
}

function filterPanels() {
  const normalize = (text: string) => text.trim().toLocaleLowerCase().replaceAll("_", " ");
  const query = normalize(search.value);
  let total = 0;
  for (const section of sections) {
    let count = 0;
    for (const panel of section.querySelectorAll("article")) {
      const label = panel.querySelector("h3")!.textContent + " " + panel.dataset.searchTerms;
      panel.hidden = !normalize(label).includes(query);
      if (!panel.hidden) count++;
    }
    section.querySelector(".chart-section-count")!.textContent = String(count);
    section.hidden = count === 0;
    total += count;
  }
  byId("dashboard-no-matches").hidden = total !== 0;
}
search.oninput = filterPanels;
for (const section of sections) {
  const toggle = section.querySelector<HTMLButtonElement>(".chart-section-toggle")!;
  toggle.onclick = () => {
    const collapse = toggle.getAttribute("aria-expanded") === "true";
    toggle.setAttribute("aria-expanded", String(!collapse));
    byId(toggle.getAttribute("aria-controls")!).hidden = collapse;
  };
}

function overview(recipe: RecommendationReport | null, target: string) {
  byId("dashboard-overview-empty").hidden = Boolean(recipe);
  byId("dashboard-run-details").hidden = !recipe;
  const list = byId("dashboard-analysis-context");
  list.replaceChildren();
  const question = recipe?.question_text || "";
  byId("dashboard-analysis-question").textContent = question;
  byId("dashboard-question-section").hidden = !question;
  if (!recipe) return;
  const groups = Object.entries(recipe.group_conditions || {}).map(([key, value]) => key + "=" + value);
  const rows = [
    ["Train 시작 레시피", recipe.recipe_id],
    ["그룹 조건", groups.join(" · ")],
    ["목표 CD", target],
    [(recipe.cv_unit === "normalized" ? "추천 합성 CV" : "추천 합성 CD"), recipe.predicted_cd_nm == null ? "" : recipe.predicted_cd_nm + (recipe.cv_unit === "normalized" ? "" : " nm")],
    ["갱신 시각", time.format(new Date(recipe.updated_at))],
    ["추천 지문", recipe.prediction_source_ref],
    ["비교 ID", recipe.comparison_id],
  ];
  for (const [label, value] of rows) {
    if (!value) continue;
    const term = document.createElement("dt"),
      description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    list.append(term, description);
  }
}

function render(recipe: RecommendationReport | null, placeholder: string, busy: boolean, target: string) {
  overview(recipe, target);
  validationPanels.setAttribute("aria-busy", String(busy));
  validationPanels.replaceChildren(window.recipeforgeValidationSummary.panels(recipe, placeholder));
  resultPanels.setAttribute("aria-busy", String(busy));
  resultPanels.replaceChildren(window.recipeforgeResultAnalysis.panels(recipe, placeholder));
  filterPanels();
}

window.recipeforgeRecommendationWorkspace = { render };

declare global {
  interface Window {
    recipeforgeRecommendationWorkspace: { render: typeof render };
  }
}
