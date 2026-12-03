import type { ValidationStage, RecommendationReport, Verdict } from "./types";
import { node } from "../../shared/dom";

const { badge, stagesFor, observationLabel, verdicts } = window.recipeforgeValidationReport;
const { kind, compareNumbers, formatCD } = window.recipeforgeParameterValues;

function cd(value: string) {
  const display = formatCD(value);
  return display === "0" && compareNumbers(String(value), "0") !== 0 ? String(value) : display;
}

function reading(body: HTMLElement, label: string, value: string, exact?: string) {
  const group = node("div", null, "validation-reading");
  const metric = node("strong", value);
  if (exact) metric.title = exact;
  group.append(node("span", label), metric);
  body.append(group);
}

function stat(body: HTMLElement, label: string, value: string, exact?: string) {
  const line = node("div", null, "validation-stat");
  const metric = node("span", value);
  if (exact) metric.title = exact;
  line.append(node("span", label), metric);
  body.append(line);
}

function grounding(body: HTMLElement, stage: ValidationStage) {
  const checks = stage.checks || [];
  if (!checks.length) return;
  const counts = new Map<Verdict, number>();
  for (const check of checks) counts.set(check.status, (counts.get(check.status) || 0) + 1);
  reading(body, "통과한 검사", (counts.get("pass") || 0) + " / " + checks.length + "건");
  const track = node("div", null, "validation-distribution");
  track.setAttribute("aria-hidden", "true");
  for (const [status, count] of counts) {
    const bar = node("span");
    bar.dataset.verdict = status;
    bar.style.flexGrow = String(count);
    track.append(bar);
  }
  body.append(track);
  const exceptions = (["fail", "not_evaluated"] as const)
    .filter((status) => counts.has(status))
    .map((status) => verdicts[status] + " " + counts.get(status) + "건");
  if (exceptions.length) body.append(node("small", exceptions.join(" · "), "validation-meta"));
}

function physics(body: HTMLElement, stage: ValidationStage, recipe: RecommendationReport) {
  const unit = recipe.cv_unit === "normalized" ? "" : " nm";
  const actual = stage.recomputed_cd_nm,
    recorded = recipe.predicted_cd_nm;
  if (actual == null || kind(actual) !== "number") return;
  const hasRecord = kind(recorded) === "number";
  // Preserve the distinction when the compact readings would round to the same CD.
  const sameDisplay =
    hasRecord && cd(actual) === cd(recorded) && compareNumbers(String(actual), String(recorded)) !== 0;
  reading(body, unit ? "재계산 합성 CD" : "재계산 합성 CV", (sameDisplay ? actual : cd(actual)) + unit, actual + unit);
  if (hasRecord) stat(body, unit ? "기록 CD" : "기록 CV", (sameDisplay ? recorded : cd(recorded)) + unit, recorded + unit);
}

function conformal(body: HTMLElement, stage: ValidationStage, recipe: RecommendationReport) {
  const unit = recipe.cv_unit === "normalized" ? "" : " nm";
  if (stage.coverage) {
    reading(body, stage.holdout_count != null ? "독립 Train 시험 구간 내" : "선택한 Test LOT 구간 내", stage.coverage.covered + " / " + stage.coverage.total + "건");
  }
  const bounds = stage.interval_nm;
  if (
    Array.isArray(bounds) &&
    bounds.length === 2 &&
    bounds.every((v) => kind(v) === "number") &&
    compareNumbers(String(bounds[0]), String(bounds[1])) <= 0
  ) {
    const sameDisplay =
      cd(bounds[0]) === cd(bounds[1]) && compareNumbers(String(bounds[0]), String(bounds[1])) !== 0;
    const range = (sameDisplay ? bounds : bounds.map(cd)).join(" – ") + unit;
    stat(body, "예측구간", range, bounds.join(" – ") + unit);
  }
  if (stage.target_relation) {
    const labels = { contained: "전체 포함", overlap: "일부 겹침", disjoint: "겹치지 않음" };
    reading(body, "목표 허용범위와 관계", labels[stage.target_relation]);
  }
  const context = [observationLabel(stage)];
  if (stage.calibration_count != null) context.push("보정 " + stage.calibration_count + "건");
  if (context.some(Boolean))
    body.append(node("small", context.filter(Boolean).join(" · "), "validation-meta"));
}

const summaries = {
  grounding: { primary: "change_grounding", render: grounding },
  physics_round_trip: { primary: "forward_round_trip", render: physics },
  conformal: { primary: "conformal", render: conformal },
};

function panels(recipe: RecommendationReport | null, placeholder = "추천 대기") {
  const fragment = document.createDocumentFragment();
  for (const { id, title, stage, fallback } of stagesFor(recipe, placeholder)) {
    const { primary, render } = summaries[id];
    const panel = node("article", null, "validation-panel");
    const header = node("header");
    const heading = node("h3", title);
    heading.id = "validation-title-" + id;
    panel.setAttribute("aria-labelledby", heading.id);
    panel.dataset.validationModule = id;
    panel.dataset.searchTerms = "검증 " + id;
    header.append(heading, badge(stage?.status, fallback));
    panel.append(header);
    if (stage && recipe) {
      const body = node("div", null, "validation-panel-body");
      render(body, stage, recipe);
      if (stage.status !== "pass") {
        const checks = (stage.checks || []).filter((check) => check.status === stage.status);
        const reason = checks.find((check) => check.check_id === primary) || checks[0];
        if (reason?.message) {
          const summary = node("p", reason.message, "validation-reason");
          summary.title = reason.message;
          body.append(summary);
        }
      }
      if (!body.childElementCount) body.append(node("p", "저장된 요약 수치 없음", "validation-reason"));
      panel.append(body);
    }
    fragment.append(panel);
  }
  return fragment;
}

window.recipeforgeValidationSummary = { panels };

declare global {
  interface Window {
    recipeforgeValidationSummary: { panels: typeof panels };
  }
}
