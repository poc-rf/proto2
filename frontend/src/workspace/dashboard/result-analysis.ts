import type {
  TargetAnalysis,
  Adjustments,
  LotMatches,
  ProgressPoint,
  Progress,
  MoveEvidence,
  RecommendationReport,
} from "./types";
import { node } from "../../shared/dom";

type Metric = [string, ...(string | HTMLElement)[]];

const { kind, compareNumbers, formatCD } = window.recipeforgeParameterValues;
const smallCD = new Intl.NumberFormat("en", {
  notation: "scientific",
  maximumSignificantDigits: 3,
  useGrouping: false,
});
const percent = new Intl.NumberFormat("ko", { maximumFractionDigits: 2 });
const count = new Intl.NumberFormat("ko");

function plottable(raw: string): raw is `${number}` {
  const value = Number(raw);
  return kind(raw) === "number" && Number.isFinite(value) && (value !== 0 || compareNumbers(raw, "0") === 0);
}

function cdReading(raw: string, boundaries: (string | null)[] = [], unit = " nm") {
  const value = node("span", raw);
  value.dataset.raw = raw;
  value.title = raw + unit;
  if (!plottable(raw)) return value;
  const rounded = formatCD(raw);
  const text = rounded === "0" && compareNumbers(raw, "0") !== 0 ? smallCD.format(raw) : rounded;
  // Compare exact decimals only to decide how many digits to show near a saved boundary.
  if (
    kind(text) !== "number" ||
    compareNumbers(text, raw) === 0 ||
    boundaries.some(
      (bound) =>
        bound != null &&
        kind(bound) === "number" &&
        compareNumbers(text, bound) !== compareNumbers(raw, bound),
    )
  )
    return value;
  const preview = node("span", "≈" + text);
  preview.setAttribute("aria-hidden", "true");
  value.replaceChildren(preview, node("span", raw, "result-exact-reading"));
  return value;
}

function panel(title: string, id: string, terms: string) {
  const article = node("article");
  const header = node("header");
  const heading = node("h3", title);
  heading.id = "dashboard-result-" + id;
  article.setAttribute("aria-labelledby", heading.id);
  article.dataset.searchTerms = "결과 분석 " + id + " " + terms;
  header.append(heading);
  article.append(header);
  return article;
}

function reading(label: string, value: string | number | HTMLElement | null, unit?: string) {
  const line = node("p", null, "result-reading");
  const amount = node("strong");
  amount.append(typeof value === "number" ? String(value) : (value ?? "—"));
  line.append(node("small", label), amount);
  if (value != null && unit) line.append(node("small", unit));
  return line;
}

function metrics(rows: Metric[]) {
  const list = node("dl", null, "result-metrics");
  for (const [label, ...values] of rows) {
    const item = node("dd");
    item.append(...values);
    item.title = values
      .map((value) =>
        typeof value === "string" ? value : value.dataset.raw || value.title || value.textContent,
      )
      .join("");
    list.append(node("dt", label), item);
  }
  return list;
}

function targetPanel(target: TargetAnalysis | undefined, empty: string, normalized: boolean) {
  const unit = normalized ? "" : " nm";
  const card = panel("목표 CD 오차", "target_spec", "합성 CD 예측 허용 범위");
  if (!target) {
    card.append(node("p", empty, "result-placeholder"));
    return card;
  }
  const verdict = node(
    "span",
    target.in_spec == null ? "허용오차 미지정" : target.in_spec ? "범위 이내" : "범위 초과",
    "analysis-verdict",
  );
  verdict.dataset.verdict = target.in_spec == null ? "unavailable" : target.in_spec ? "pass" : "fail";
  card.querySelector("header")!.append(verdict);
  card.append(reading("절대오차", cdReading(target.absolute_error_nm, [target.tolerance_nm]), "nm"));
  const rows: Metric[] = [
    [normalized ? "목표 합성 CV" : "목표 CD", target.target_nm + unit],
    [normalized ? "추천 합성 CV" : "추천 합성 CD", cdReading(target.predicted_nm, [target.lower_nm, target.upper_nm], unit), unit],
  ];
  if (target.lower_nm != null && target.upper_nm != null) {
    rows.push(["허용 범위", target.lower_nm + " – " + target.upper_nm + unit]);
  }
  card.append(metrics(rows));
  return card;
}

function adjustmentsPanel(adjustments: Adjustments | undefined, empty: string) {
  const card = panel("파라미터 변경 수", "epsilon_constraint", "최소 변경 키 후보 탐색");
  if (!adjustments) {
    card.append(node("p", empty, "result-placeholder"));
    return card;
  }
  card.append(reading("Train 시작점 대비", adjustments.recommended_changes, "개 변경"));
  const rows: Metric[] = [];
  if (adjustments.status === "evaluated") {
    const tied =
      (adjustments.optimal_count ?? 0) > 1 ? " · 후보 " + adjustments.optimal_count + "개 동률" : "";
    rows.push([
      "범위 내 최소 변경",
      adjustments.minimum_changes == null ? "충족 후보 없음" : adjustments.minimum_changes + "개" + tied,
    ]);
    rows.push(["허용 범위 내 후보", adjustments.feasible_count + " / " + adjustments.candidate_count + "개"]);
  } else {
    rows.push([
      "범위 내 최소 변경",
      adjustments.status === "no_tolerance" ? "허용오차 미지정" : "분석 자료 부족",
    ]);
    rows.push(["확인한 후보", adjustments.candidate_count + "개"]);
  }
  card.append(metrics(rows));
  if (adjustments.scope !== "full_trace")
    card.append(node("p", "확인 가능한 후보 기록만 비교", "result-note"));
  return card;
}

function lot4MatchesPanel(matches: LotMatches | undefined, empty: string) {
  const card = panel("Test lot4 파라미터 일치율", "lot4_matches", "변경 유지 키 일치 수 평가");
  if (matches?.status !== "evaluated") {
    card.append(node("p", matches?.reason || empty, "result-placeholder"));
    return card;
  }
  for (const [label, group] of [
    ["변경한 키", matches.changed],
    ["유지한 키", matches.retained],
  ] as const) {
    const row = node("div", null, "match-group");
    const tally = group.total
      ? count.format(group.matched) + " / " + count.format(group.total) + "개"
      : "0개";
    row.append(
      node("strong", label),
      node("span", tally),
      node("b", group.total ? percent.format(group.percent ?? 0) + "%" : "해당 없음"),
    );
    if (group.total) {
      const track = node("div", null, "match-track");
      track.setAttribute("aria-hidden", "true");
      const bar = node("span");
      bar.style.width = group.percent + "%";
      track.append(bar);
      row.append(track);
    }
    if (group.unavailable) row.append(node("small", "미평가 " + count.format(group.unavailable) + "개 포함"));
    card.append(row);
  }
  if (matches.passed != null) {
    const matched = matches.changed.matched + matches.retained.matched;
    const total = matches.changed.total + matches.retained.total;
    card.append(node("p", `전체 ${count.format(matched)} / ${count.format(total)}개 · ${matches.passed ? "통과" : "미달"} (90% 기준)`, "result-note"));
  }
  if (matches.excluded) {
    const note = matches.passed == null ? "개 제외" : "개 · 전체 분모에 포함";
    card.append(node("p", "미평가 " + count.format(matches.excluded) + note, "result-note"));
  }
  return card;
}

const trialLabel = (trial: number) => (trial === 0 ? "시작점" : trial + "회차");

function progressChart(points: ProgressPoint[], tolerance: string | null, unit: string) {
  if (
    !points.length ||
    !points.every((point) => plottable(point.best_error_nm)) ||
    (tolerance != null && !plottable(tolerance))
  )
    return null;
  const first = points[0],
    last = points[points.length - 1];
  const figure = node("figure", null, "error-sparkline");
  const caption = node("figcaption");
  const endpoints = node("span");
  endpoints.append(cdReading(first.best_error_nm, [tolerance], unit));
  if (last.trial) endpoints.append(" → ", cdReading(last.best_error_nm, [tolerance], unit));
  caption.append(node("span", unit ? "누적 최저 오차 (nm)" : "누적 최저 오차"), endpoints);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 200 34");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  const maximum = Math.max(Number(first.best_error_nm), Number(tolerance));
  const x = (trial: number) => (last.trial ? 2 + (196 * trial) / last.trial : 100);
  const y = (value: string) => (maximum ? 32 - 30 * (Number(value) / maximum) : 32);
  function path(d: string, className: string) {
    const line = document.createElementNS(svg.namespaceURI, "path");
    line.setAttribute("d", d);
    line.setAttribute("class", className);
    svg.append(line);
  }
  if (tolerance != null) path("M0 " + y(tolerance) + "h200", "spark-threshold");
  let line = "M" + x(first.trial) + " " + y(first.best_error_nm);
  for (const point of points.slice(1)) line += "H" + x(point.trial) + "V" + y(point.best_error_nm);
  path(line, "spark-trace");
  const end = document.createElementNS(svg.namespaceURI, "circle");
  end.setAttribute("cx", String(x(last.trial)));
  end.setAttribute("cy", String(y(last.best_error_nm)));
  end.setAttribute("r", "1.8");
  svg.append(end);
  const description = [trialLabel(first.trial) + " " + first.best_error_nm + unit];
  if (last.trial) description.push(trialLabel(last.trial) + " " + last.best_error_nm + unit);
  if (tolerance != null) description.push("허용오차 " + tolerance + unit + " (점선)");
  figure.title = description.join(" · ");
  figure.setAttribute("aria-label", "누적 최저 오차. " + figure.title);
  figure.append(caption, svg);
  return figure;
}

function progressPanel(progress: Progress | undefined, empty: string, normalized: boolean) {
  const unit = normalized ? "" : " nm";
  const card = panel(normalized ? "탐색 회차별 합성 CV 오차" : "탐색 회차별 CD 오차", "progress", "GP-BO 후보 누적 최저 허용 범위 오차 감소율");
  if (!progress) {
    card.append(node("p", empty, "result-placeholder"));
    return card;
  }
  if (progress.improvement_percent != null) {
    card.append(reading("시작 대비 오차 감소율", percent.format(progress.improvement_percent) + "%"));
  }
  const complete = progress.status === "evaluated";
  const chart = complete && progressChart(progress.points, progress.tolerance_nm, unit);
  const rows: Metric[] = [];
  if (chart) card.append(chart);
  else {
    const bounds = [progress.tolerance_nm];
    if (progress.start_error_nm != null)
      rows.push(["시작점 오차", cdReading(progress.start_error_nm, bounds, unit), unit]);
    if (progress.recommended_error_nm != null)
      rows.push(["추천 오차", cdReading(progress.recommended_error_nm, bounds, unit), unit]);
  }
  if (complete) {
    const first = progress.first_in_spec_trial;
    const reached =
      progress.tolerance_nm == null
        ? "허용오차 미지정"
        : first == null
          ? "미도달"
          : first === 0
            ? "시작점에서 충족"
            : trialLabel(first);
    rows.push(["최초 허용 범위 진입", reached]);
  }
  if (rows.length) card.append(metrics(rows));
  if (!complete) card.append(node("p", "회차별 탐색 기록이 충분하지 않습니다.", "result-placeholder"));
  return card;
}

function moveEvidencePanel(evidence: MoveEvidence | undefined, empty: string) {
  const card = panel(
    "추천 조정의 Train 관측 빈도",
    "move_evidence",
    "변경 조합 출발값 동시 전환 횟수 추천 경로",
  );
  const last = evidence?.status === "evaluated" && evidence.steps.at(-1);
  if (!last) {
    const reason =
      evidence?.status === "no_changes"
        ? "Train 시작점의 파라미터를 그대로 사용했습니다."
        : evidence
          ? "추천 경로의 Train 전환 빈도 기록이 충분하지 않습니다."
          : empty;
    card.append(node("p", reason, "result-placeholder"));
    return card;
  }
  const frequency = reading(
    "최종 조정 관측 수 / 관측 기회",
    count.format(last.event_count) + " / " + count.format(last.opportunities),
    "건",
  );
  frequency.title =
    "같은 그룹에서 해당 조합이 관측된 횟수 / 출발값이 일치하고 전후 값이 기록된 Train lot 전환 수";
  const moves = last.move.map((move) => move.parameter_key + " " + move.before + " → " + move.after);
  const summary = node("span", moves[0] + (moves.length > 1 ? " 외 " + (moves.length - 1) + "개" : ""));
  summary.title = moves.join(" · ");
  if (moves.length > 1) {
    // Screen readers receive every key belonging to this single observed combination.
    const visible = node("span", summary.textContent);
    visible.setAttribute("aria-hidden", "true");
    summary.replaceChildren(visible, node("span", summary.title, "result-exact-reading"));
  }
  card.append(
    frequency,
    metrics([
      ["선택 경로", trialLabel(last.parent_trial) + " → " + trialLabel(last.trial)],
      ["조정 파라미터", summary],
    ]),
  );
  return card;
}

function panels(recipe: RecommendationReport | null, placeholder: string) {
  const report = recipe?.result_analysis;
  const empty = report?.unavailable_reason || (recipe ? "분석 기록 없음" : placeholder);
  const result = document.createDocumentFragment();
  result.append(
    targetPanel(report?.target, empty, recipe?.cv_unit === "normalized"),
    adjustmentsPanel(report?.adjustments, empty),
    lot4MatchesPanel(report?.lot4_matches, empty),
    progressPanel(report?.progress, empty, recipe?.cv_unit === "normalized"),
    moveEvidencePanel(report?.move_evidence, empty),
  );
  return result;
}

window.recipeforgeResultAnalysis = { panels };

declare global {
  interface Window {
    recipeforgeResultAnalysis: { panels: typeof panels };
  }
}
