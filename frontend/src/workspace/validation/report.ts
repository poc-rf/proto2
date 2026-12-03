import type { Verdict, StageId, RecommendationReport, ValidationStage } from "../dashboard/types";
import { node } from "../../shared/dom";

const verdicts = { pass: "통과", fail: "실패", not_evaluated: "미평가" };

function badge(status?: Verdict | null, fallback = "상태 미제공") {
  const element = node("span", (status && verdicts[status]) || fallback, "analysis-verdict");
  element.dataset.verdict = status || "unavailable";
  return element;
}

function observationLabel(stage?: ValidationStage) {
  const source = stage?.observation_source;
  if (source === "synthetic") return "관측값 · 합성 CD (PoC)";
  if (source === "measured") return "관측값 · 실측 CD";
  return "";
}

const stages: { id: StageId; title: string }[] = [
  { id: "grounding", title: "그라운딩" },
  { id: "physics_round_trip", title: "물리 라운드트립" },
  { id: "conformal", title: "컨포멀" },
];

function stagesFor(recipe: RecommendationReport | null, placeholder = "추천 대기") {
  return stages.map((definition) => {
    const stage = recipe?.validation?.modules?.[definition.id];
    return { ...definition, stage, fallback: stage ? "상태 미제공" : recipe ? "기록 없음" : placeholder };
  });
}

window.recipeforgeValidationReport = { badge, stagesFor, observationLabel, verdicts };

declare global {
  interface Window {
    recipeforgeValidationReport: {
      badge: typeof badge;
      stagesFor: typeof stagesFor;
      observationLabel: typeof observationLabel;
      verdicts: typeof verdicts;
    };
  }
}
