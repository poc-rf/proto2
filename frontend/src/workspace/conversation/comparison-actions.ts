import { byId as el, node } from "../../shared/dom";
import { requestFailure } from "../../shared/request-error";
import type { AnswerContext, SurfaceMessage } from "../../a2ui-runtime";
import type { ComparisonResult, RecipeRef } from "./contracts";
import type { A2uiLitElement } from "@a2ui/lit";
import type { RecipeTable, TableCell, TableColumn } from "../evaluation/types";
type CommandPath = "/confirmation" | "/candidate" | "/evaluation";
type RevisionBody = { request_id: string; expected_revision: number } & Partial<RecipeRef>;
interface Command {
  id: string;
  path: CommandPath;
  body: RevisionBody;
  busy?: boolean;
}
interface SourceDetails {
  a2ui_messages: SurfaceMessage[];
  table: RecipeTable;
}
interface SourceRecord {
  source_a2ui_messages: SurfaceMessage[];
  recipe_version: string;
  source_attribution?: string;
  source: string;
  source_file_sha256?: string;
  source_sha256: string;
}

// The chat owns comparison commands. The sheet shows the saved recipe parameters.
(() => {
  "use strict";
  if (!window.recipeforgeRuntime?.connected) return;
  const cards = el("comparison-surfaces");
  const summary = node("div", "");
  const actions = node("div", "");
  const detail = node("div", "");
  const feedback = node("div", "");
  const original = node("div", "");
  summary.className = "live-comparison-message";
  actions.className = "comparison-actions";
  detail.className = "a2ui-surface comparison-details";
  const sourceViews = node("div", "");
  sourceViews.id = "candidate-sources";
  sourceViews.append(detail, original);
  detail.tabIndex = -1;
  detail.hidden = true;
  original.className = "a2ui-surface comparison-original";
  original.tabIndex = -1;
  original.setAttribute("role", "region");
  original.setAttribute("aria-label", "Train 셋 레시피 원본 값");
  feedback.className = "live-chat-status";
  feedback.setAttribute("role", "status");
  cards.append(summary, actions, sourceViews, feedback);
  const activeComparison = window.recipeforgeActiveComparison;
  type Unmount = (() => void) | null;
  let disposeActions: Unmount = null,
    disposeDetail: Unmount = null,
    disposeOriginal: Unmount = null;
  let sourceSequence = 0,
    detailSequence = 0;
  const commands = new Map<string, Command>();
  function requestComparison<T = ComparisonResult>(id: string, suffix = "", body?: RevisionBody) {
    return window.recipeforgeRuntime.request<T>("/api/comparisons/" + encodeURIComponent(id) + suffix, {
      body,
      errorMessage: "비교를 처리하지 못했습니다.",
    });
  }

  function mount(host: HTMLElement, frames: SurfaceMessage[], handler: (context: AnswerContext) => void) {
    // Each SDK lifetime owns its Lit render container, including its DOM markers.
    const surface = document.createElement("div");
    host.replaceChildren(surface);
    return window.recipeforgeA2ui.mountSurface(surface, frames, handler);
  }

  function note(text = "", retry?: () => void) {
    feedback.replaceChildren();
    if (text) feedback.append(node("span", text));
    if (retry) {
      const button = node("button", "다시 시도");
      button.type = "button";
      button.className = "plain";
      button.onclick = retry;
      feedback.append(button);
    }
  }

  function pendingNote(text: string) {
    feedback.replaceChildren(window.recipeforgeRuntime.waitingIndicator(text));
  }

  function clearOriginal() {
    ++sourceSequence;
    disposeOriginal?.();
    disposeOriginal = null;
    original.replaceChildren();
    original.hidden = true;
  }

  function clearDetail() {
    ++detailSequence;
    clearOriginal();
    disposeDetail?.();
    disposeDetail = null;
    detail.replaceChildren();
    detail.hidden = true;
    actions.hidden = false;
    actions
      .querySelector<HTMLElement>('[aria-controls="candidate-sources"]')
      ?.setAttribute("aria-expanded", "false");
  }

  function clearCards() {
    clearDetail();
    disposeActions?.();
    disposeActions = null;
    summary.textContent = "";
    actions.replaceChildren();
    feedback.replaceChildren();
    actions.inert = false;
    actions.removeAttribute("aria-busy");
  }

  function revealSource(region: HTMLElement) {
    region.hidden = false;
    const content = region.firstElementChild;
    if (!content) return;
    content.classList.add("source-reveal");
    const [entry] = content.getAnimations();
    const clear = () => content.classList.remove("source-reveal");
    if (entry) entry.finished.then(clear, clear);
    else clear();
  }

  detail.addEventListener("change", () => {
    clearOriginal();
    note();
  });

  async function openSources(result: ComparisonResult, referenceIndex: number | null = null) {
    const fromDetails = actions.hidden;
    clearDetail();
    actions.hidden = fromDetails;
    pendingNote("원본 선택지를 불러오는 중");
    const seq = detailSequence;
    const valid = () => activeComparison.current === result && seq === detailSequence;
    try {
      const query = new URLSearchParams({ revision: String(result.revision) });
      if (referenceIndex !== null) query.set("reference_index", String(referenceIndex));
      const data = await requestComparison<SourceDetails>(result.comparison_id, "/details/sources?" + query);
      if (!valid()) return;
      const frames = data.a2ui_messages,
        surfaceId = frames.find((frame) => "createSurface" in frame)?.createSurface.surfaceId;
      disposeDetail = mount(detail, frames, (ctx) =>
        respond(result, surfaceId, ctx, { referenceIndex, table: data.table }),
      );
      actions.hidden = true;
      revealSource(detail);
      actions
        .querySelector<HTMLElement>('[aria-controls="candidate-sources"]')
        ?.setAttribute("aria-expanded", "true");
      note();
      detail.focus({ preventScroll: true });
      detail.scrollIntoView({ block: "nearest" });
    } catch (cause) {
      const error = requestFailure(cause);
      if (!valid()) return;
      if (error.status === 409) {
        try {
          const latest = await requestComparison(result.comparison_id);
          if (valid() && activeComparison.accept(latest)) return;
        } catch {
          /* Keep the read-only retry available. */
        }
      }
      if (valid()) {
        actions.hidden = false;
        note(error.message, () => openSources(result, referenceIndex));
      }
    }
  }

  function optionIndex(value: unknown, length: number) {
    if (!Array.isArray(value) || value.length !== 1 || typeof value[0] !== "string") return -1;
    const match = /^option:(0|[1-9]\d*)$/.exec(value[0]);
    const index = match ? Number(match[1]) : -1;
    return index < length ? index : -1;
  }

  async function openOriginal(col: TableColumn, cell: TableCell, referenceIndex: number | null = null) {
    clearOriginal();
    pendingNote("원본을 불러오는 중");
    const result = activeComparison.current,
      seq = ++sourceSequence;
    if (!result || !col.provenance?.source_ref || cell.source_record == null) {
      note("원본 출처를 확인할 수 없습니다.");
      return;
    }
    const query = new URLSearchParams({
      source_ref: col.provenance.source_ref,
      source_record: String(cell.source_record),
    });
    if (referenceIndex !== null) query.set("reference_index", String(referenceIndex));
    try {
      const record = await requestComparison<SourceRecord>(result.comparison_id, "/source-record?" + query);
      if (seq !== sourceSequence || activeComparison.current !== result) return;
      note();
      disposeDetail?.();
      disposeDetail = null;
      detail.replaceChildren();
      detail.hidden = true;
      const content = node("div", "");
      original.replaceChildren(content);
      const frames = record.source_a2ui_messages,
        surfaceId = frames.find((frame) => "createSurface" in frame)?.createSurface.surfaceId;
      disposeOriginal = mount(content, frames, (ctx) => respond(result, surfaceId, ctx));
      const info = document.createElement("details");
      const list = node("dl", "");
      list.className = "record";
      for (const [label, value] of [
        ["레시피 버전", record.recipe_version],
        ["출처", record.source_attribution || record.source],
        ["원본 SHA-256", record.source_file_sha256 ?? record.source_sha256],
      ])
        list.append(node("dt", label), node("dd", value));
      const summary = node("summary", "출처 자세히");
      summary.className = "a2ui-button a2ui-button-default";
      info.append(summary, list);
      content.append(info);
      revealSource(original);
      requestAnimationFrame(() => {
        if (seq !== sourceSequence || activeComparison.current !== result) return;
        original.focus({ preventScroll: true });
        original.scrollIntoView({ block: "start" });
      });
    } catch (cause) {
      const error = requestFailure(cause);
      if (seq !== sourceSequence || activeComparison.current !== result) return;
      note(error.message, () => openOriginal(col, cell, referenceIndex));
    }
  }

  async function run(command: Command) {
    const { id, body, path } = command;
    const valid = () => {
      const current = activeComparison.current;
      return current?.comparison_id === id && current.revision === body.expected_revision;
    };
    if (!valid() || command.busy) return;
    command.busy = true;
    actions.inert = true;
    actions.setAttribute("aria-busy", "true");
    pendingNote(
      {
        "/confirmation": "추천을 확정하고 검증과 Test 셋 평가를 진행하는 중",
        "/candidate": "선택한 Train 셋을 기준으로 예측을 준비하는 중",
        "/evaluation": "Test 셋의 lot1~lot4 이력과 비교하는 중",
      }[path],
    );
    try {
      const updated = await requestComparison(id, path, body);
      if (valid() && activeComparison.accept(updated)) {
        if (updated.state === "evaluated") {
          if (el("agent-drawer").matches(":modal")) el("close-agent").click();
          el("stage-heading").focus({ preventScroll: true });
        } else {
          requestAnimationFrame(() => {
            if (activeComparison.current === updated)
              actions.querySelector("button")?.focus({ preventScroll: true });
          });
        }
      }
      if (commands.get(id) === command) commands.delete(id);
    } catch (cause) {
      const error = requestFailure(cause);
      if (error.status === 409 && valid()) {
        try {
          const latest = await requestComparison(id);
          if (valid() && activeComparison.accept(latest)) return;
        } catch {
          /* Retry retains the original request ID. */
        }
      }
      if (valid()) note(error.message, () => run(command));
    } finally {
      command.busy = false;
      if (valid()) {
        actions.inert = false;
        actions.removeAttribute("aria-busy");
      }
    }
  }

  function respond(
    result: ComparisonResult,
    surfaceId: string | undefined,
    context: AnswerContext,
    sourceSelection: { referenceIndex?: number | null; table?: RecipeTable } = {},
  ) {
    if (result !== activeComparison.current || !context || context.question_id !== surfaceId || actions.inert)
      return;
    if (context.command === "dismiss") {
      clearDetail();
      note();
      actions
        .querySelector<HTMLElement>('[aria-controls="candidate-sources"]')
        ?.focus({ preventScroll: true });
      return;
    }
    if (context.command === "sources" && result.state === "ranked") {
      void openSources(result);
      return;
    }
    if (context.command === "choose_source" && result.state === "ranked") {
      const index = optionIndex(context.column, result.scores.length + (result.baseline ? 1 : 0));
      if (index < 0) {
        note("원본 레시피를 선택하세요.");
        return;
      }
      void openSources(result, index);
      return;
    }
    if (context.command === "source") {
      const table = sourceSelection.table || result.table;
      const row = table.rows[optionIndex(context.row, table.rows.length)];
      const columnIndex = optionIndex(context.column, table.columns.length);
      if (!row || columnIndex < 0) {
        note("원본 레시피와 파라미터를 선택하세요.");
        return;
      }
      if (!row.cells[columnIndex]) {
        clearOriginal();
        note("이 레시피에 해당 항목이 없습니다.");
        return;
      }
      void openOriginal(table.columns[columnIndex], row.cells[columnIndex], sourceSelection.referenceIndex);
      return;
    }
    if (context.command === "confirm_recommendation" && result.state === "proposed") {
      submit(result, "/confirmation");
      return;
    }
    if (context.command === "evaluate" && result.state === "fixed") {
      const targets = result.evaluation_targets ?? [];
      const selection = targets[optionIndex(context.value, targets.length)];
      if (selection) submit(result, "/evaluation", selection);
      else note("평가할 Test 레시피를 선택하세요.");
      return;
    }
    if (context.command === "candidate" && result.state === "ranked" && result.agent_tool !== "search") {
      const selection = result.eligible[optionIndex(context.value, result.eligible.length)];
      if (!selection) {
        note("예측에 사용할 Train 셋 레시피를 선택하세요.");
        return;
      }
      submit(result, "/candidate", selection);
    }
  }

  function submit(result: ComparisonResult, path: CommandPath, selection?: RecipeRef) {
    if (result !== activeComparison.current || actions.inert) return;
    const id = result.comparison_id;
    let command = commands.get(id);
    if (command?.busy) return;
    if (
      !command ||
      command.body.expected_revision !== result.revision ||
      command.path !== path ||
      command.body.recipe_id !== selection?.recipe_id ||
      command.body.recipe_version !== selection?.recipe_version
    ) {
      const requestId =
        path === "/confirmation"
          ? "confirm-" + id + "-" + result.revision
          : window.recipeforgeRuntime.randomUUID();
      command = {
        id,
        path,
        body: { request_id: requestId, expected_revision: result.revision, ...selection },
      };
      commands.set(id, command);
    }
    void run(command);
  }

  function display(result: ComparisonResult | null) {
    if (!result) {
      clearCards();
      window.recipeforgeComparisonSheet.render(null);
      return;
    }
    const scroll = el("chat-scroll");
    const followEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 4;
    clearCards();
    window.recipeforgeComparisonSheet.render(result);
    const frames = result.candidate_a2ui_messages || [];
    if (
      (result.comparison_reply?.length || result.execution_steps?.length) &&
      !window.recipeforgeChat?.showResult?.(result)
    ) {
      summary.append(
        window.recipeforgeMessage.create({
          role: "assistant",
          comparison_reply: result.comparison_reply,
          created_at: result.updated_at,
          execution_steps: result.execution_steps,
        }),
      );
    }
    actions.classList.toggle("a2ui-surface", Boolean(frames.length));
    if (frames.length) {
      const surfaceId = frames.find((frame) => "createSurface" in frame)?.createSurface.surfaceId;
      try {
        disposeActions = mount(actions, frames, (ctx) => respond(result, surfaceId, ctx));
        if (result.state === "ranked")
          requestAnimationFrame(() => {
            if (activeComparison.current !== result) return;
            const control = [...actions.querySelectorAll<A2uiLitElement>("a2ui-basic-button")].find(
              (component) => component.context?.componentModel?.id === "sources",
            );
            const trigger = control?.querySelector("button");
            trigger?.setAttribute("aria-controls", sourceViews.id);
            trigger?.setAttribute("aria-expanded", String(!detail.hidden));
          });
      } catch {
        note("후보 입력 화면을 불러올 수 없습니다. 대화 이력에서 다시 열어 주세요.");
      }
    } else if (result.state === "fixed" && result.test_recipe && !result.agent_tool) {
      const evaluate = node("button", "Test 셋 이력과 비교");
      evaluate.type = "button";
      evaluate.className = "action";
      evaluate.onclick = () => submit(result, "/evaluation");
      actions.append(evaluate);
    }
    if (followEnd)
      requestAnimationFrame(() => {
        if (result === activeComparison.current && cards.offsetHeight)
          scroll.scrollTop += cards.getBoundingClientRect().top - scroll.getBoundingClientRect().top;
      });
    const pending = commands.get(result.comparison_id);
    if (pending && pending.body.expected_revision < result.revision) commands.delete(result.comparison_id);
    else if (pending?.busy) {
      actions.inert = true;
      actions.setAttribute("aria-busy", "true");
    }
  }

  activeComparison.subscribe(display);
})();
