import { byId } from "../shared/dom";
import { requestFailure } from "../shared/request-error";
import type { RecommendationReport } from "./dashboard/types";
import type { ComparisonResult } from "./conversation/contracts";
type RecommendationPage = "dashboard" | "validation";
type RecommendationSource = Pick<ComparisonResult, "comparison_id" | "conversation_id" | "revision"> & {
  prediction_source_ref: string;
};

const api = window.recipeforgeRuntime;
const context = byId("recommendation-context");
const status = byId("dashboard-analysis-status");
const retry = byId("dashboard-read-retry");
let page: RecommendationPage | null = null;
let source: RecommendationSource | null = null;
let report: RecommendationReport | null = null;
let pending: AbortController | null = null;
let failure = "";

const isRecord = (value: unknown) => typeof value === "object" && value !== null && !Array.isArray(value);
const isRecordList = (value: unknown) => Array.isArray(value) && value.every(isRecord);

function validateReport(detail: RecommendationReport) {
  const analysis = detail.result_analysis;
  const evidence = analysis?.move_evidence;
  const progress = analysis?.progress;
  const matches = analysis?.lot4_matches;
  const checks = [
    detail.validation?.checks,
    ...Object.values(detail.validation?.modules ?? {}).map((stage) => stage?.checks),
  ];
  // Missing optional sections occur in older reports. Check the structures that each view traverses.
  if (
    typeof detail.updated_at !== "string" ||
    !Number.isFinite(Date.parse(detail.updated_at)) ||
    (evidence?.status === "evaluated" &&
      (!isRecordList(evidence.steps) || !evidence.steps.every((step) => isRecordList(step.move)))) ||
    (progress?.status === "evaluated" && !isRecordList(progress.points)) ||
    (matches?.status === "evaluated" && (!isRecord(matches.changed) || !isRecord(matches.retained))) ||
    checks.some((list) => list != null && !isRecordList(list))
  ) {
    throw new Error("저장된 추천 보고서 형식을 확인할 수 없습니다.");
  }
}

function render() {
  if (!page) return;
  const busy = Boolean(pending);
  const placeholder = failure ? "조회 실패" : busy ? "불러오는 중" : "추천 대기";
  const tolerance = report?.tolerance_nm == null ? "" : " ± " + report.tolerance_nm;
  const normalized = report?.cv_unit === "normalized";
  const target = report ? report.target_cd_nm + tolerance + (normalized ? "" : " nm") : "";
  const runId = report?.comparison_id.replace(/^cmp-/, "").slice(0, 8);
  byId("dashboard-run-name").textContent = report ? "추천 " + runId : "추천 실행";
  byId("dashboard-run-badge").hidden = !report;
  byId("dashboard-run-color").hidden = !report;
  byId("dashboard-run-target").textContent = report ? (normalized ? "목표 합성 CV " : "목표 CD ") + target : "";
  retry.hidden = !failure;
  if (failure) status.textContent = failure;
  else if (busy) status.textContent = "추천 결과를 불러오는 중…";
  else if (report) status.textContent = "";
  else
    status.textContent = api.connected
      ? "대화에서 추천안을 확정하면 검증 결과가 표시됩니다."
      : "로컬 서버에서 대화의 추천 결과를 확인할 수 있습니다.";
  if (page === "validation") {
    byId("validation-evidence").setAttribute("aria-busy", String(busy));
    window.recipeforgeValidationEvidence.render(report, placeholder);
  } else {
    window.recipeforgeRecommendationWorkspace.render(report, placeholder, busy, target);
  }
}

async function load() {
  const expected = source;
  if (!expected) return;
  const controller = new AbortController();
  pending = controller;
  failure = "";
  render();
  try {
    const detail = await api.request<RecommendationReport>(
      "/api/workspace/recommendations/" + encodeURIComponent(expected.comparison_id),
      { signal: controller.signal },
    );
    if (controller.signal.aborted) return;
    if (
      !isRecord(detail) ||
      detail.comparison_id !== expected.comparison_id ||
      detail.conversation_id !== expected.conversation_id ||
      detail.prediction_source_ref !== expected.prediction_source_ref
    ) {
      throw new Error("이 대화의 추천과 검증 결과의 식별자가 다릅니다.");
    }
    validateReport(detail);
    report = detail;
    pending = null;
    render();
  } catch (error) {
    if (controller.signal.aborted) return;
    report = null;
    pending = null;
    failure = requestFailure(error).message || "검증 결과를 불러오지 못했습니다.";
    render();
  }
}

function update() {
  if (page && source && !report && !pending && !failure) void load();
  else render();
}

function setSource(next: RecommendationSource | null) {
  if (
    source?.conversation_id === next?.conversation_id &&
    source?.comparison_id === next?.comparison_id &&
    source?.revision === next?.revision &&
    source?.prediction_source_ref === next?.prediction_source_ref
  )
    return;
  pending?.abort();
  pending = null;
  source = next;
  report = null;
  failure = "";
  update();
}

retry.onclick = () => {
  if (source && !pending) void load();
};
window.recipeforgeActiveComparison.subscribe((result) => {
  const ref =
    result &&
    (result.state === "fixed" || result.state === "evaluated") &&
    ["gp_bo", "train_lot4"].includes(result.prediction_snapshot?.kind ?? "")
      ? result.prediction_snapshot?.provenance?.source_ref
      : null;
  setSource(
    ref && result
      ? {
          comparison_id: result.comparison_id,
          conversation_id: result.conversation_id,
          revision: result.revision,
          prediction_source_ref: ref,
        }
      : null,
  );
});
const recommendationView = {
  open(nextPage: RecommendationPage) {
    page = nextPage;
    byId(page + "-run-slot").append(context);
    update();
  },
  close() {
    page = null;
  },
};

window.recipeforgeConversationRecommendation = recommendationView;

declare global {
  interface Window {
    recipeforgeConversationRecommendation: typeof recommendationView;
  }
}
