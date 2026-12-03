import { node } from "../../shared/dom";
import type { Activity, ChatMessage, ExecutionStep, MessageResult, ReplyBlock } from "./contracts";
import type { ModelRef } from "../../settings/contracts";
interface DisplayOptions {
  showText?: boolean;
  references?: { label: string; full: string }[];
  hasReferenceView?: boolean;
}
declare global {
  interface Window {
    recipeforgeMessage: {
      create(message: ChatMessage, options?: DisplayOptions): HTMLElement;
      setResult(row: HTMLElement, result: MessageResult, append?: boolean): void;
      appendDelta(row: HTMLElement, text: string): void;
      waiting(message: string): HTMLElement;
    };
  }
}

// Shared by the live Workspace and its offline preview.
(() => {
  "use strict";
  const clock = new Intl.DateTimeFormat("ko-KR", { hour: "numeric", minute: "2-digit" });
  const fullClock = new Intl.DateTimeFormat("ko-KR", { dateStyle: "full", timeStyle: "medium" });
  const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 1 });
  const svgNS = "http://www.w3.org/2000/svg";

  function setTime(row: HTMLElement, value?: string) {
    const time = row.querySelector("time");
    if (!value || !time) return;
    const date = new Date(value);
    if (!date || !Number.isFinite(date.getTime())) return;
    time.dateTime = value;
    time.textContent = clock.format(date);
    time.title = fullClock.format(date);
    time.hidden = false;
  }

  function activityPanel(row: HTMLElement) {
    const existing = row.querySelector(".message-activity");
    if (existing) return existing;
    const panel = node("details", null, "message-activity");
    const summary = node("summary", null, "activity-toggle");
    summary.append(node("span", "처리 기록"), node("span", null, "activity-count"));
    const steps = node("ol", null, "activity-timeline");
    steps.setAttribute("aria-label", "응답 처리 순서");
    panel.append(summary, steps);
    row.querySelector(".message-author")!.after(panel);
    return panel;
  }

  const recorded = (value: unknown): value is number =>
    typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
  const hasText = (value: unknown): value is string => typeof value === "string" && value.trim().length > 0;

  function showModelActivity(row: HTMLElement, model: ModelRef | null | undefined, stats: Activity = {}) {
    const item = node("li", null, "activity-model");
    const facts = node("div", null, "activity-facts");
    if (model && hasText(model.model_id)) {
      const modelName = node("span", model.model_id, "activity-model-name");
      modelName.title = [model.provider_id, model.model_id].filter(Boolean).join(" · ");
      facts.append(modelName);
    }
    if (recorded(stats.duration_ms)) {
      const duration =
        stats.duration_ms < 1000 ? stats.duration_ms + " ms" : number.format(stats.duration_ms / 1000) + "초";
      facts.append(node("span", "모델 처리 " + duration));
    }
    for (const [key, label] of [
      ["prompt_tokens", "입력"],
      ["completion_tokens", "출력"],
      ["reasoning_tokens", "추론"],
    ] as const) {
      if (recorded(stats[key])) facts.append(node("span", label + " " + number.format(stats[key]) + " 토큰"));
    }
    if (facts.childElementCount) item.append(facts);
    if (hasText(stats.interpretation_summary))
      item.append(node("p", stats.interpretation_summary, "activity-output"));

    const summary = hasText(stats.reasoning_summary);
    const reasoning = summary ? stats.reasoning_summary : stats.reasoning_content;
    if (hasText(reasoning)) {
      const detail = node("details", null, "activity-reasoning");
      const text = node("div", reasoning, "activity-reasoning-text");
      text.tabIndex = 0;
      detail.append(node("summary", summary ? "모델 추론 요약" : "모델 추론 기록"), text);
      if (stats.reasoning_truncated) detail.append(node("p", "저장된 부분까지 표시합니다.", "activity-note"));
      item.append(detail);
    }
    if (stats.finish_reason === "length")
      item.append(node("p", "출력 토큰 한도에 도달했습니다.", "activity-note"));
    if (!item.childElementCount) return;
    item.prepend(node("strong", "모델 응답", "activity-label"));
    activityPanel(row).querySelector<HTMLOListElement>(".activity-timeline")!.append(item);
  }

  function setSteps(row: HTMLElement, steps?: ExecutionStep[]) {
    if (!Array.isArray(steps)) return;
    const valid = steps.filter((step) => hasText(step?.label));
    if (!valid.length && !row.querySelector(".message-activity")) return;
    const panel = activityPanel(row);
    const sequence = panel.querySelector<HTMLOListElement>(".activity-timeline")!;
    sequence.querySelectorAll(".activity-step").forEach((step) => step.remove());
    for (const step of valid) {
      const item = node("li", null, "activity-step");
      item.append(node("strong", step.label, "activity-label"));
      for (const [key, label] of [
        ["input_summary", "입력"],
        ["output_summary", "결과"],
      ] as const) {
        if (!hasText(step[key])) continue;
        const line = node("p", null, "activity-io");
        line.append(node("span", label, "activity-io-label"), document.createTextNode(step[key]));
        item.append(line);
      }
      sequence.append(item);
    }
    panel.querySelector<HTMLElement>(".activity-count")!.textContent = valid.length
      ? valid.length + "단계"
      : "";
    if (!sequence.childElementCount) panel.remove();
  }

  async function writeClipboard(text: string, parent: HTMLElement) {
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {
        /* Some local browsers only allow a selection-based copy. */
      }
    }
    const field = node("textarea", null, "message-copy-source");
    field.value = text;
    field.readOnly = true;
    const focused = document.activeElement;
    parent.append(field);
    field.select();
    try {
      return document.execCommand("copy");
    } finally {
      field.remove();
      if (focused instanceof HTMLElement) focused.focus({ preventScroll: true });
    }
  }

  function copyButton(author: string, value: () => string) {
    const button = node("button", null, "message-copy");
    button.type = "button";
    const label = author + " 메시지 복사";
    button.setAttribute("aria-label", label);
    button.title = label;
    const icon = document.createElementNS(svgNS, "svg");
    const use = document.createElementNS(svgNS, "use");
    icon.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#icon-copy");
    icon.append(use);
    const feedback = node("span", null, "message-copy-feedback");
    feedback.setAttribute("role", "status");
    button.append(icon, feedback);
    let reset: ReturnType<typeof setTimeout> | undefined;
    button.onclick = async () => {
      let copied = false;
      try {
        copied = await writeClipboard(value(), button.parentElement!);
      } catch {
        /* Report the failed action on this message. */
      }
      clearTimeout(reset);
      const result = copied ? "복사됨" : "복사 실패";
      feedback.textContent = result;
      button.title = result;
      use.setAttribute("href", copied ? "#icon-check" : "#icon-copy");
      reset = setTimeout(() => {
        feedback.textContent = "";
        button.title = label;
        use.setAttribute("href", "#icon-copy");
      }, 1800);
    };
    return button;
  }

  const authorName = (user: boolean) => (user ? "엔지니어" : "RecipeForge");
  const authorHeader = (user: boolean) => node("header", authorName(user), "message-author");

  function waiting(message: string) {
    const row = node("div", null, "agent-message");
    row.append(authorHeader(false), window.recipeforgeRuntime.waitingIndicator(message));
    return row;
  }

  function appendProse(element: HTMLElement, text: string) {
    const runs = text.split(/([±+−-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?[ \t\u00a0]+nm)\b/gi);
    runs.forEach((run, index) => element.append(index % 2 ? node("span", run, "cd-reading") : run));
  }

  function paragraph(text: string) {
    const element = document.createElement("p");
    appendProse(element, text);
    return element;
  }

  function renderComparison(body: HTMLElement, blocks: ReplyBlock[], append = false) {
    if (!append) body.replaceChildren();
    for (const block of blocks) {
      if (body.hasChildNodes()) body.append("\n\n");
      body.append(paragraph(block.text));
    }
  }

  // references contain a compact display label and the full version for copy.
  function create(
    {
      role,
      text = "",
      comparison_reply,
      created_at,
      activity: stats,
      model_ref,
      execution_steps,
    }: ChatMessage,
    { showText = true, references = [], hasReferenceView = false }: DisplayOptions = {},
  ) {
    const user = role === "user";
    const author = authorName(user);
    const row = node("article", null, "conversation-message " + (user ? "speech" : "agent-message"));
    row.setAttribute("aria-label", author + (user ? " 메시지" : " 응답"));
    row.append(authorHeader(user));
    if (!user) {
      showModelActivity(row, model_ref, stats || {});
      setSteps(row, execution_steps);
    }
    const body = node("div", null, "message-body");
    const message = node(user ? "p" : "div", null, "message-text");
    if (user) message.textContent = text;
    else if (comparison_reply?.length) renderComparison(message, comparison_reply);
    else if (text) {
      for (const part of text.split(/(\r?\n(?:[ \t]*\r?\n)+)/)) {
        message.append(part.trim() ? paragraph(part) : part);
      }
    }
    const hasContent = Boolean(text || comparison_reply?.length);
    message.hidden = !showText || !hasContent;
    body.append(message);
    for (const item of references) {
      const chip = node("span", item.label, "message-context");
      chip.title = item.full;
      body.append(chip);
    }
    row.append(body);
    const footer = node("footer", null, "message-meta");
    const time = node("time");
    time.hidden = true;
    const copy = copyButton(author, () =>
      [
        message.textContent,
        ...references.map((item) => item.full),
        ...Array.from(body.querySelectorAll<HTMLElement>(".a2ui-reference"), (view) => view.innerText.trim()),
      ]
        .filter(Boolean)
        .join("\n"),
    );
    copy.hidden = !hasContent && !references.length && !hasReferenceView;
    footer.append(time, copy);
    row.append(footer);
    setTime(row, created_at);
    return row;
  }

  function setResult(row: HTMLElement, result: MessageResult, append = false) {
    const body = row.querySelector<HTMLElement>(".message-text")!;
    if (result.comparison_reply?.length) {
      body.hidden = false;
      renderComparison(body, result.comparison_reply, append);
      row.querySelector<HTMLButtonElement>(".message-copy")!.hidden = false;
    }
    setSteps(row, result.execution_steps);
    setTime(row, result.updated_at);
  }

  function appendDelta(row: HTMLElement, text: string) {
    const message = row.querySelector<HTMLElement>(".message-text")!;
    if (!message.firstElementChild) {
      const line = document.createElement("p");
      line.append(document.createTextNode(""));
      message.append(line);
      message.hidden = false;
      row.querySelector<HTMLButtonElement>(".message-copy")!.hidden = false;
    }
    const first = message.firstElementChild?.firstChild;
    if (first instanceof Text) first.appendData(text);
  }

  window.recipeforgeMessage = { create, setResult, waiting, appendDelta };
})();
