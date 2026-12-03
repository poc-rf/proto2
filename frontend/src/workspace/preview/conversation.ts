import { byId, node as create } from "../../shared/dom";
import type { ChatMessage } from "../conversation/contracts";
import type { PreviewView } from "./candidates";
import type { PreviewSettings } from "../../settings/contracts";
import type { A2uiLitElement } from "@a2ui/lit";
interface Reference {
  id: string;
  version: string;
}
type PreviewMessage = ChatMessage & {
  references?: Reference[];
  model?: { provider: string; address: string; id: string };
};
type Stage = "empty" | "confirm" | "rank" | "searched" | "proposed" | "evaluate" | "unmatched";
interface PreviewSession {
  stage: Stage;
  tolerance: string;
  draft: string;
  references: Reference[];
  model: string | null;
  messages: PreviewMessage[];
  goal?: string;
  title?: string;
  order?: number;
}

function startPreviewChat(currentSettings: () => PreviewSettings) {
  const { openAgentForMessage, closeAgent, closeThreads } = window.recipeforgeShell;
  const recipe = window.recipeforgePreviewRecipe;
  const initialGoal = "목표 CD 40 nm에 맞는 레시피를 추천해 주세요.";
  const sessions: Record<string, PreviewSession> = {
    current: {
      stage: "confirm",
      tolerance: "1",
      draft: "",
      references: [],
      model: null,
      messages: [
        { role: "user", text: initialGoal, created_at: "2026-01-01T09:00:00+09:00" },
        {
          role: "agent",
          text: "후보를 찾을 허용오차를 입력해 주세요.",
          created_at: "2026-01-01T09:00:04+09:00",
        },
      ],
    },
    previous: {
      stage: "evaluate",
      tolerance: "1",
      draft: "",
      references: [],
      model: null,
      messages: [
        { role: "user", text: initialGoal, created_at: "2026-01-01T08:30:00+09:00" },
        {
          role: "agent",
          text: "Train 셋에서 허용오차 ±1 nm에 맞는 A v1을 찾아 lot4 값을 예측값으로 고정했습니다. 표에서 Test 셋 B v1의 lot1~lot4 이력과 비교할 수 있습니다.",
          created_at: "2026-01-01T08:30:07+09:00",
        },
      ],
    },
  };
  let active = "current";
  let nextThread = 1;
  let nextDraft = 1;

  const chatInput = byId("chat-input");
  const chatScroll = byId("chat-scroll");
  const startExample = byId("start-example");
  const modelPicker = byId("composer-model");
  const referencePicker = byId("reference-options");
  const referenceRecipes = [
    { id: "A", version: "v1" },
    { id: "C", version: "v1" },
  ];
  let renderedThread: string | null = null;

  function referenceLabel(reference: Reference) {
    return reference.id + " " + reference.version;
  }
  function hasDraft(session: PreviewSession) {
    return Boolean(session.draft.trim() || session.references.length);
  }
  function updateDraftActions(session: PreviewSession) {
    const filled = hasDraft(session);
    startExample.hidden = session.stage !== "empty" || filled;
    byId("chat-send").disabled = !filled;
  }
  function refreshDraftTools() {
    const session = sessions[active];
    const savedSettings = currentSettings();
    modelPicker.replaceChildren(...savedSettings.models.map((id) => new Option(id, id)));
    if (!savedSettings.models.length) modelPicker.add(new Option("모델 설정 필요", ""));
    modelPicker.disabled = !savedSettings.models.length;
    modelPicker.value = session.model || savedSettings.base;
    modelPicker.title = modelPicker.value;
    const chips = session.references.map((reference) => {
      const label = referenceLabel(reference);
      const button = create("button", label);
      button.type = "button";
      button.className = "reference-chip";
      button.setAttribute("aria-label", label + " 첨부 해제");
      const icon = byId("close-agent").querySelector("svg");
      if (icon) button.append(icon.cloneNode(true));
      button.onclick = () => toggleReference(reference);
      return button;
    });
    byId("draft-references").replaceChildren(...chips);
    for (const [index, button] of [...referencePicker.querySelectorAll("button")].entries()) {
      button.setAttribute("aria-pressed", String(session.references.includes(referenceRecipes[index])));
    }
    updateDraftActions(session);
  }
  function toggleReference(reference: Reference) {
    const session = sessions[active];
    session.references = session.references.includes(reference)
      ? session.references.filter((item) => item !== reference)
      : [...session.references, reference];
    referencePicker.hidePopover();
    refreshDraftTools();
    chatInput.focus();
  }
  for (const reference of referenceRecipes) {
    const button = create("button", referenceLabel(reference));
    button.type = "button";
    button.className = "reference-option";
    button.onclick = () => toggleReference(reference);
    referencePicker.append(button);
  }
  referencePicker.ontoggle = (event) => {
    if (event.newState === "open") referencePicker.querySelector("button")?.focus();
  };
  modelPicker.onchange = () => {
    sessions[active].model = modelPicker.value;
    modelPicker.title = modelPicker.value;
  };

  function messageElement(message: PreviewMessage) {
    const references = (message.references || []).map((ref) => ({
      label: referenceLabel(ref),
      full: referenceLabel(ref),
    }));
    return window.recipeforgeMessage.create(message, { references });
  }
  function addMessage(
    role: PreviewMessage["role"],
    text: string,
    metadata: Pick<PreviewMessage, "model" | "references"> = {},
  ) {
    const message = { role, text, created_at: new Date().toISOString(), ...metadata };
    sessions[active].messages.push(message);
    byId("chat-log").append(messageElement(message));
    chatScroll.scrollTop = chatScroll.scrollHeight;
  }
  function renderThread() {
    const session = sessions[active];
    if (renderedThread !== active) {
      referencePicker.hidePopover();
      byId("chat-log").replaceChildren(...session.messages.map(messageElement));
      chatScroll.scrollTop = chatScroll.scrollHeight;
      renderedThread = active;
    }
    chatInput.value = session.draft;
    refreshDraftTools();
  }
  function focus(trigger?: Element | null) {
    const focusCondition = sessions[active].stage === "confirm" && trigger !== chatInput;
    (focusCondition ? byId("tolerance") : chatInput).focus();
    chatScroll.scrollTop = chatScroll.scrollHeight;
  }
  function demoReply(text: string, references: Reference[]) {
    const session = sessions[active];
    const stage = session.stage;
    if (!text && references.length) {
      return (
        "첨부한 Train 셋 레시피(" +
        references.map(referenceLabel).join(", ") +
        ")에서 어떤 파라미터를 비교할까요?"
      );
    }
    if (/실측|공정 성능/.test(text))
      return "제공된 데이터에는 CV 실측값이 없습니다. 표시된 목표 CD는 시나리오에서 가정한 값입니다.";
    const goal = text.match(/\bCD\s*([+-]?\d+(?:\.\d+)?)/i);
    if (goal) {
      const limit = text.match(/(?:오차(?:는|를)?\s*(?:[=:]|±)?|±)\s*(\d+(?:\.\d+)?)/);
      session.goal = goal[1];
      session.tolerance = limit?.[1] ?? "";
      const distance = Math.abs(Number(session.goal) - 40);
      const matched = !limit || distance <= Number(session.tolerance);
      const recommend = /추천|제안/.test(text) && !/기존.{0,12}만/.test(text);
      session.stage = recommend ? "proposed" : matched ? "searched" : "unmatched";
      draw();
      if (recommend)
        return "Train 셋 A v1에서 시작한 추천안을 예측 열에 표시했습니다. 확정하면 검증과 Test 셋 평가를 진행합니다.";
      return matched
        ? "Train 셋에서 목표 CD에 가장 가까운 기존 레시피는 A v1입니다. lot4 대표 CD는 40 nm입니다."
        : "Train 셋에서 허용오차에 맞는 레시피를 찾지 못했습니다. 다른 목표 CD나 허용오차를 입력해 주세요.";
    }
    if (stage === "confirm") {
      const tolerance = text.match(/허용\s*오차(?:는|를)?\s*(?:[=:]|±)?\s*(\d+(?:\.\d+)?)\s*nm/i);
      if (tolerance && Number.isFinite(Number(tolerance[1]))) {
        sessions[active].tolerance = tolerance[1];
        sessions[active].stage = "rank";
        draw();
        return "Train 셋에서 목표 CD에 가장 가까운 레시피를 찾았습니다.";
      }
      return "이 시안의 검색 목표는 CD 40 nm입니다. 허용오차를 입력하거나 ‘허용오차 1 nm’처럼 알려주세요.";
    }
    if (stage === "rank") return "Train 셋 A v1의 가정 CD는 목표와 같은 40 nm입니다.";
    if (stage === "proposed")
      return "추천안은 Train 셋 A v1에서 시작했습니다. 예측 열에서 검토하고 추천을 확정할 수 있습니다.";
    if (stage === "searched") return "Train 셋의 기존 레시피 A v1을 찾았습니다. lot4 대표 CD는 40 nm입니다.";
    if (stage === "unmatched") return "다시 검색할 CD 조건을 입력해 주세요.";
    return "lot4 열은 Test 셋 B v1의 최종 설정이고, 예측 열은 Train 셋 A v1의 설정입니다.";
  }
  chatInput.oninput = () => {
    sessions[active].draft = chatInput.value;
    updateDraftActions(sessions[active]);
  };
  byId("chat-composer").onsubmit = (event) => {
    event.preventDefault();
    const text =
      event.submitter === startExample ? byId("example-description").textContent : chatInput.value.trim();
    const session = sessions[active];
    const references = session.references;
    if (!text && !references.length) return;
    openAgentForMessage();
    const savedSettings = currentSettings();
    const model = { provider: savedSettings.provider, address: savedSettings.address, id: modelPicker.value };
    if (session.stage === "empty") {
      delete sessions[active];
      session.order = nextThread++;
      active = "chat-" + session.order;
      sessions[active] = session;
      session.stage = "confirm";
      session.title = text || references.map(referenceLabel).join(", ");
      draw();
    }
    addMessage("user", text, { references });
    addMessage("agent", demoReply(text, references), { model });
    session.draft = "";
    session.references = [];
    chatInput.value = "";
    refreshDraftTools();
    chatInput.focus();
  };
  let disposePreviewCard: (() => void) | null;
  function drawPreviewCard(session: PreviewSession, selectedView?: PreviewView, sourceRecord?: number) {
    disposePreviewCard?.();
    disposePreviewCard = null;
    const host = byId("comparison-surfaces");
    host.replaceChildren();
    const stage = session.stage;
    if (stage !== "rank" && stage !== "proposed") return;
    const card = document.createElement("div");
    const view = selectedView ?? stage;
    const sourceClass =
      view === "sources" ? "comparison-details" : view === "source" ? "comparison-original" : "";
    card.className = "a2ui-surface " + (sourceClass || "comparison-actions");
    if (sourceClass) card.tabIndex = -1;
    host.append(card);
    const prediction = recipe.prediction;
    disposePreviewCard = window.recipeforgePreviewCandidates(
      card,
      view,
      prediction,
      sourceRecord,
      (answer) => {
        if (sessions[active] !== session || session.stage !== stage) return;
        if (answer.command === "confirm_recommendation" && stage === "proposed") {
          session.stage = "evaluate";
          addMessage("user", "추천 확정");
          addMessage("agent", "Test 셋 B v1의 lot1~lot4 이력과 예측값을 표에 표시했습니다.");
          draw();
          closeAgent(false);
          byId("stage-heading").focus({ preventScroll: true });
          return;
        }
        if (answer.command === "sources" || answer.command === "source") {
          const record = Number(answer.record);
          if (answer.command === "source" && !prediction.records.includes(record)) return;
          drawPreviewCard(session, answer.command, record);
          host.querySelector<HTMLElement>(":scope > *")?.focus({ preventScroll: true });
          return;
        }
        if (answer.command === "back") {
          drawPreviewCard(session);
          requestAnimationFrame(() => {
            const trigger = [...host.querySelectorAll<A2uiLitElement>("a2ui-basic-button")].find(
              (button) => button.context?.componentModel?.id === "sources",
            );
            trigger?.querySelector("button")?.focus({ preventScroll: true });
          });
          return;
        }
        if (answer.command !== "candidate") return;
        session.stage = "proposed";
        addMessage("user", "A v1로 추천안 생성");
        addMessage(
          "agent",
          "Train 셋 A v1에서 시작한 추천안을 예측 열에 표시했습니다. 추천을 확정하면 검증과 Test 셋 평가를 진행합니다.",
        );
        draw();
        host.querySelector("button")?.focus({ preventScroll: true });
      },
    );
    requestAnimationFrame(() => {
      if (card.isConnected) card.scrollIntoView({ block: "nearest" });
    });
  }
  function draw() {
    const session = sessions[active];
    const stage = session.stage;
    byId("confirm").hidden = stage !== "confirm";
    byId("tolerance").value = session.tolerance;
    renderThread();
    drawPreviewCard(session);
    const evaluated = stage === "evaluate";
    const showPrediction = stage === "proposed" || evaluated;
    const range = session.tolerance ? " ± " + session.tolerance : "";
    byId("stage-context").textContent = showPrediction
      ? "가정 목표 CD " + (session.goal || "40") + range + " nm"
      : "";
    const scenario = byId("work").querySelector<HTMLElement>(".scenario");
    if (scenario) scenario.hidden = !showPrediction;
    let status = "";
    if (showPrediction) {
      window.recipeforgeSheet.mount(recipe.rows(evaluated), {
        testRecipeId: evaluated ? "B" : undefined,
        sources: [
          ...(evaluated
            ? [
                "Test 셋 · B · v1 · lot1",
                "Test 셋 · B · v1 · lot2",
                "Test 셋 · B · v1 · lot3",
                "Test 셋 · B · v1 · lot4",
              ]
            : ["", "", "", ""]),
          "Train 셋 · A · v1 · lot4",
        ],
        cds: [null, null, null, null, { value: "40", source: "assumed" }],
        predictionOnly: !evaluated,
        ...(evaluated ? recipe.evaluation : {}),
      });
      if (evaluated) status = "공정 성능 미평가 · CV 실측 미제공";
    } else if (stage === "searched") {
      window.recipeforgeSheet.mount(
        recipe.rows(false).map((row) => [row[0], row.at(-1) ?? null]),
        {
          evaluation: false,
          labels: ["A · lot4"],
          sources: ["Train 셋 · A · v1 · lot4"],
          cds: [{ value: "40", source: "assumed" }],
        },
      );
    } else window.recipeforgeSheet.mount([]);
    byId("sheet-status").textContent = status;
  }

  const heading = byId("agent-heading");
  const threads = byId("threads");
  const historyButton = byId("menu");
  historyButton.onclick = () => {
    if (!threads.hidden) {
      closeThreads(true);
      return;
    }
    const entries = Object.entries(sessions)
      .filter(([id, session]) => session.stage !== "empty" || (id !== active && hasDraft(session)))
      .sort(([, a], [, b]) => (b.order || 0) - (a.order || 0))
      .map(([id, session]) => {
        const title =
          session.stage === "empty"
            ? session.draft.trim().slice(0, 72) || session.references.map(referenceLabel).join(", ")
            : session.title || (id === "current" ? "목표 선폭 40 nm" : "이전 평가");
        const button = create("button", title);
        button.type = "button";
        button.className = "entry";
        button.dataset.session = id;
        button.setAttribute("aria-current", String(id === active));
        const labels = {
          empty: "작성 중",
          confirm: "조건 확인 중",
          rank: "후보 선택 중",
          searched: "검색 완료",
          proposed: "추천안 검토 중",
          evaluate: "평가 완료",
          unmatched: "검색 결과 없음",
        };
        button.append(create("small", labels[session.stage]));
        button.onclick = () => {
          openConversation(id);
          heading.textContent = title;
          heading.title = title;
          heading.focus({ preventScroll: true });
        };
        return button;
      });
    byId("thread-list").replaceChildren(...entries);
    threads.hidden = false;
    historyButton.setAttribute("aria-expanded", "true");
    (entries.find((item) => item.dataset.session === active) || entries[0])?.focus({ preventScroll: true });
  };
  function openConversation(name: string) {
    closeThreads();
    if (active !== name) {
      if (sessions[active].stage === "empty" && !hasDraft(sessions[active])) delete sessions[active];
      active = name;
      draw();
    }
  }
  byId("new-chat").onclick = () => {
    const key = "draft-" + nextDraft++;
    sessions[key] = { stage: "empty", tolerance: "1", draft: "", references: [], model: null, messages: [] };
    openConversation(key);
    heading.textContent = "에이전트 대화";
    heading.title = "";
    chatInput.focus();
  };
  byId("tolerance").oninput = () => {
    sessions[active].tolerance = byId("tolerance").value;
  };
  byId("condition-form").onsubmit = (event) => {
    event.preventDefault();
    sessions[active].stage = "rank";
    addMessage("user", "허용오차 ±" + sessions[active].tolerance + " nm로 후보 보기");
    addMessage("agent", "Train 셋에서 목표 CD에 가장 가까운 레시피를 찾았습니다.");
    draw();
  };
  window.addEventListener("recipeforge:preview-models", (event) => {
    const { providerChanged } = event.detail;
    const savedSettings = currentSettings();
    for (const session of Object.values(sessions)) {
      if (providerChanged || !session.model || !savedSettings.models.includes(session.model))
        session.model = null;
    }
    refreshDraftTools();
  });
  window.recipeforgeChat = { focus };
  draw();
}

if (!window.recipeforgeRuntime.connected && !window.recipeforgeRuntime.datasetView) {
  const currentSettings = window.recipeforgeSettings.current;
  if (!currentSettings) throw new Error("미리보기 모델 설정을 불러올 수 없습니다.");
  startPreviewChat(currentSettings);
}
