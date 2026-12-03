import type { Verdict, Check, ParameterChange, RecommendationReport } from "../dashboard/types";
import { byId, node } from "../../shared/dom";

const { badge, stagesFor, observationLabel } = window.recipeforgeValidationReport;
const names: Record<string, string> = {
  recipe_structure: "레시피 구조",
  change_grounding: "파라미터 변경 근거",
  explanation_grounding: "추천 설명의 근거",
  model_profile: "물리 모델 프로필",
  reported_profile_binding: "추천에 사용한 모델 일치 여부",
  allowed_levels: "파라미터 허용 수준",
  forward_round_trip: "합성 CD 재현",
  reported_error: "기록된 목표 오차 재현",
  target_tolerance: "목표 CD 허용오차",
  reported_tolerance: "허용오차 판정 재현",
  independent_physics: "독립 물리 검증",
  conformal: "컨포멀 예측구간",
  conformal_sample: "컨포멀 보정 표본",
  conformal_holdout: "독립 Train 시험 포함률",
  conformal_cohorts: "보정·시험 레시피 분리",
  expert_rules: "전문가 규칙",
  historical_distribution: "승인 이력 분포",
  real_lot: "실제 lot 계측",
};

function section(
  id: string,
  title: string,
  status?: Verdict | null,
  rule?: string,
  fallback?: string,
  observation?: string | null,
) {
  const area = node("section", null, "evidence-section");
  const header = node("header", null, "evidence-heading");
  const heading = node("h3", title);
  heading.id = "evidence-title-" + id;
  area.setAttribute("aria-labelledby", heading.id);
  header.append(heading);
  if (fallback) header.append(badge(status, fallback));
  if (observation) header.append(node("small", observation));
  if (rule) header.append(node("small", "규칙 " + rule, "evidence-rule"));
  area.append(header);
  return area;
}

function appendTable(
  area: HTMLElement,
  title: string,
  columns: string[],
  rows: HTMLTableRowElement[],
  className: string,
) {
  const table = node("table", null, className);
  table.setAttribute("aria-label", title);
  const heading = table.createTHead().insertRow();
  for (const label of columns) {
    const cell = node("th", label);
    cell.scope = "col";
    heading.append(cell);
  }
  const body = table.createTBody();
  body.append(...rows);
  const scroll = node("div", null, "evidence-table-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "group");
  scroll.setAttribute("aria-label", title + " 표 스크롤");
  scroll.append(table);
  area.append(scroll);
}

function checkRow(check: Check) {
  const row = node("tr");
  const item = node("th");
  item.scope = "row";
  const id = check.check_id;
  const label = Object.hasOwn(names, id) && names[id];
  if (label) item.append(node("strong", label));
  item.append(node("code", id ?? "검사 ID 미기록"));
  if (check.message) item.append(node("p", check.message));
  const status = node("td");
  status.append(badge(check.status));
  row.append(item, status, node("td", check.observed ?? "—"), node("td", check.criterion ?? "—"));
  return row;
}

function appendChecks(area: HTMLElement, title: string, checks: Check[]) {
  appendTable(
    area,
    title,
    ["검사 항목", "판정", "관측값", "판정 기준"],
    checks.map(checkRow),
    "evidence-checks",
  );
}

function appendChanges(area: HTMLElement, changes?: ParameterChange[] | null) {
  if (!Array.isArray(changes) || !changes.length) return;
  const title = "파라미터 변경 내역";
  area.append(node("h4", title));
  const rows = changes.map((change) => {
    const row = node("tr");
    const parameter = node("th", change?.parameter_key ?? "키 미기록");
    parameter.scope = "row";
    row.append(parameter, node("td", change?.before ?? "—"), node("td", change?.after ?? "—"));
    return row;
  });
  appendTable(area, title, ["파라미터", "변경 전", "추천값"], rows, "evidence-changes");
}

function render(recipe: RecommendationReport | null, placeholder = "추천 대기") {
  const fragment = document.createDocumentFragment();
  const moduleChecks = new Set<string>();
  const stages = stagesFor(recipe, placeholder);
  for (const { id, title, stage, fallback } of stages) {
    const source = id === "conformal" ? observationLabel(stage) : null;
    const area = section(id, title, stage?.status, stage?.rule_version, fallback, source);
    if (source && stage?.radius_nm != null) {
      area.append(
        node(
          "p",
          "보정 잔차의 분위수로 정한 예측구간 반경은 " + stage.radius_nm + (recipe?.cv_unit === "normalized" ? "입니다." : " nm입니다."),
          "evidence-note",
        ),
      );
    }
    const checks = stage?.checks || [];
    if (checks.length) {
      for (const check of checks) moduleChecks.add(check.check_id);
      appendChecks(area, title + " 검사 근거", checks);
    } else if (recipe) {
      area.append(
        node(
          "p",
          stage ? "저장된 개별 검사가 없습니다." : "이 실행에는 모듈별 검사 기록이 없습니다.",
          "evidence-empty",
        ),
      );
    }
    if (id === "grounding") appendChanges(area, recipe?.changes);
    fragment.append(area);
  }
  const report = recipe?.validation;
  // Current reports also include field checks. Older reports only saved this flat list.
  const remaining = report?.checks?.filter((check) => !moduleChecks.has(check.check_id)) || [];
  if (remaining.length) {
    const title = stages.some((entry) => entry.stage) ? "추가 검사" : "저장된 검사";
    const area = section("other", title, null, report?.rule_version);
    appendChecks(area, title + " 근거", remaining);
    fragment.append(area);
  }
  byId("validation-evidence").replaceChildren(fragment);
}

window.recipeforgeValidationEvidence = { render };

declare global {
  interface Window {
    recipeforgeValidationEvidence: { render: typeof render };
  }
}
