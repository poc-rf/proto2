import { byId, node as el } from "../../shared/dom";
import { requestFailure } from "../../shared/request-error";
import { readPendingRequest } from "./pending-request";
import type { AnswerContext, SurfaceMessage } from "../../a2ui-runtime";
import type { ModelRef } from "../../settings/contracts";
import type {
  ChatMessage,
  ChatRecord,
  ChatSession,
  ChatTurn,
  ComparisonResult,
  ConversationSummary,
  DatasetSelection,
  MessageCommand,
  RecipeRef,
  ScenarioRef,
} from "./contracts";

(() => {
  "use strict";
  const app = window.recipeforgeRuntime;
  if (!app.connected) return;
  const activeComparison = window.recipeforgeActiveComparison;
  byId("runtime-label").hidden = true;

  const input = byId("chat-input");
  const heading = byId("agent-heading");
  const modelPicker = byId("composer-model");
  const form = byId("chat-composer");
  const startExample = byId("start-example");
  const sendButton = byId("chat-send");
  const attachButton = byId("attach-button");
  const picker = byId("reference-options");
  const list = byId("thread-list");
  const surfaces = byId("live-surfaces");
  const scroll = byId("chat-scroll");
  const outgoing = document.createElement("div");
  outgoing.className = "outgoing-message";
  outgoing.setAttribute("aria-live", "polite");
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  status.className = "live-chat-status";
  scroll.append(outgoing, status);
  const sessions = new Map<string, ChatSession>();
  const historyUrl = "/api/conversations?history_only=true";
  const draftKey = "unsent";
  const states = { awaiting_input: "입력 대기", awaiting_answer: "조건 확인 중", ready: "조건 확인 완료" };
  let current: string | null = null;
  let navigation = 0;
  let menuRequest = 0;
  let renderVersion = 0;
  let cleanups: (() => void)[] = [];
  let displayed: ChatRecord | null | undefined;
  let questionArea: HTMLElement | null = null;

  const changedQuestion = el("p", "선택한 데이터셋으로 새 메시지를 보내세요.");
  changedQuestion.className = "context";
  changedQuestion.setAttribute("role", "status");
  changedQuestion.hidden = true;
  const creating = window.recipeforgeMessage.waiting("대화를 여는 중");
  const interpreting = window.recipeforgeMessage.waiting("모델의 조건 해석을 기다리는 중");
  const validating = window.recipeforgeMessage.waiting("입력한 조건을 확인하는 중");
  const comparing = app.waitingIndicator("레시피 비교 결과를 조회하는 중");

  const id = app.randomUUID;
  const address = (cid: string) => "/api/conversations/" + encodeURIComponent(cid);
  const label = (ref: RecipeRef) => ref.recipe_id + " · " + ref.recipe_version;
  const sameRef = (a: RecipeRef, b: RecipeRef) =>
    a.recipe_id === b.recipe_id && a.recipe_version === b.recipe_version;
  const summaryLabel = (ref: RecipeRef) =>
    ref.recipe_id +
    " · " +
    (ref.recipe_version.length > 12 ? ref.recipe_version.slice(0, 8) : ref.recipe_version);
  const referenceBatchSize = 100;
  const referenceSearch = el("input");
  referenceSearch.type = "search";
  referenceSearch.placeholder = "Train 셋 레시피 검색";
  referenceSearch.setAttribute("aria-label", referenceSearch.placeholder);
  const referenceList = el("div");
  const moreReferences = el("button", "더 보기");
  moreReferences.type = "button";
  moreReferences.className = "reference-more";
  picker.replaceChildren(byId("reference-heading"), referenceSearch, referenceList, moreReferences);

  const atEnd = () => scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 4;

  function setStatus(content: string | Node | null = "", retry: (() => void) | null = null, reveal = false) {
    if (content instanceof Node && status.firstChild === content) return;
    const followEnd = reveal || atEnd();
    status.replaceChildren();
    if (!content) return;
    status.append(content instanceof Node ? content : el("span", content));
    if (retry) {
      const button = el("button", "다시 시도");
      button.type = "button";
      button.className = "plain";
      button.onclick = () => {
        input.focus({ preventScroll: true });
        retry();
      };
      status.append(button);
    }
    if (followEnd) scroll.scrollTop = scroll.scrollHeight;
  }

  function session(cid: string): ChatSession {
    if (!sessions.has(cid))
      sessions.set(cid, {
        text: "",
        attachments: [],
        refs: [],
        scope: null,
        pending: null,
        turn: null,
        error: "",
        retry: null,
        failedExample: null,
        model: null,
        record: null,
      });
    return sessions.get(cid)!;
  }

  const active = () => (current ? session(current) : null);
  const focus = () => input.focus({ preventScroll: true });
  const focusTitle = () => heading.focus({ preventScroll: true });
  const modelKey = (model: ModelRef) => JSON.stringify([model.provider_id, model.model_id]);

  function selectedModel(chat: ChatSession | null) {
    const { choices = [], defaultModel = null } = window.recipeforgeSettings?.composerModels?.() ?? {};
    const chosen = chat?.model && choices.find(({ ref }) => modelKey(ref) === chat.model);
    if (chat && !chosen) chat.model = null;
    return { choices, ref: chosen ? chosen.ref : defaultModel };
  }

  function renderModels() {
    const { choices, ref } = selectedModel(active());
    modelPicker.replaceChildren(...choices.map((choice) => new Option(choice.label, modelKey(choice.ref))));
    if (!choices.length) modelPicker.add(new Option("모델 설정 필요", ""));
    modelPicker.value = ref ? modelKey(ref) : "";
    modelPicker.disabled = !choices.length;
    modelPicker.title = ref?.model_id ?? "설정에서 모델을 활성화하세요.";
  }
  window.addEventListener("recipeforge:models", renderModels);

  const datasets = window.recipeforgeDatasetPicker(active, (chat) => {
    chat.pending = null;
    chat.retry = null;
    chat.error = "";
    chat.failedExample = null;
    void loadRefs(chat, referenceScope(chat));
    refresh();
  });

  function referenceScope(chat: ChatSession) {
    return datasets.selection(chat)?.train || chat.record?.reference_scope || null;
  }

  function sameDatasets(left?: DatasetSelection | null, right?: DatasetSelection | null) {
    return (["train", "test"] as const).every(
      (role) =>
        left?.[role]?.scenario_id === right?.[role]?.scenario_id &&
        left?.[role]?.scenario_version === right?.[role]?.scenario_version,
    );
  }

  function questionScopeChanged(chat: ChatSession | null) {
    if (!chat?.datasetsEdited || !chat.datasets || !chat.record?.question_id) return false;
    const scope = chat.record.reference_scope;
    const original = chat.record.dataset_selection || { train: scope, test: scope };
    return !sameDatasets(chat.datasets, original);
  }

  function composer(chat: ChatSession | null) {
    const available = chat && !chat.turn;
    const canStop = chat?.turn && !chat.turn.controller.signal.aborted;
    const record = chat?.record;
    const isNew =
      !record ||
      (record.state === "awaiting_input" &&
        !record.messages.length &&
        !record.question_id &&
        !record.comparisons?.length);
    startExample.hidden =
      !isNew ||
      !available ||
      Boolean(input.value.trim() || chat.attachments.length || chat.pending || chat.failedExample);
    const buttonType = canStop ? "button" : "submit";
    if (sendButton.type !== buttonType) {
      sendButton.type = buttonType;
      sendButton.setAttribute("aria-label", canStop ? "응답 중단" : "메시지 보내기");
      sendButton.querySelector("use")!.setAttribute("href", canStop ? "#icon-stop" : "#icon-send");
      sendButton.querySelector(".tip")!.textContent = canStop ? "응답 중단" : "보내기";
    }
    sendButton.disabled = !canStop && (!available || (!input.value.trim() && !chat.attachments.length));
    attachButton.disabled = !available || !chat.refs.length;
    const chips = (chat?.attachments || []).map((ref) => {
      const button = el("button", summaryLabel(ref) + " ×");
      button.type = "button";
      button.className = "reference-chip";
      button.title = label(ref);
      button.setAttribute("aria-label", label(ref) + " 첨부 해제");
      button.disabled = !available;
      button.onclick = () => toggleAttachment(ref);
      return button;
    });
    byId("draft-references").replaceChildren(...chips);
  }

  function toggleAttachment(ref: RecipeRef) {
    const chat = active();
    if (!chat || chat.turn) return;
    chat.attachments = chat.attachments.some((item) => sameRef(item, ref))
      ? chat.attachments.filter((item) => !sameRef(item, ref))
      : [...chat.attachments, ref];
    chat.pending = null;
    picker.hidePopover();
    composer(chat);
    focus();
  }

  function showReferences(chat: ChatSession | null) {
    const refs = chat?.refs || [];
    referenceSearch.hidden = refs.length <= referenceBatchSize;
    const query = referenceSearch.hidden ? "" : referenceSearch.value.trim().toLowerCase();
    const matches = query ? refs.filter((ref) => label(ref).toLowerCase().includes(query)) : refs;
    referenceList.replaceChildren();
    if (!matches.length) referenceList.textContent = "검색 결과가 없습니다.";
    let shown = 0;
    function appendBatch() {
      const fragment = document.createDocumentFragment();
      for (const ref of matches.slice(shown, shown + referenceBatchSize)) {
        const button = el("button", summaryLabel(ref));
        button.type = "button";
        button.className = "reference-option";
        button.title = label(ref);
        button.setAttribute(
          "aria-pressed",
          String(chat?.attachments.some((selected) => sameRef(selected, ref))),
        );
        button.onclick = () => toggleAttachment(ref);
        fragment.append(button);
      }
      const first = fragment.querySelector("button");
      shown += fragment.childElementCount;
      referenceList.append(fragment);
      moreReferences.hidden = shown >= matches.length;
      return first;
    }
    moreReferences.onclick = () => appendBatch()?.focus();
    appendBatch();
  }

  function referenceChoices(chat: ChatSession | null) {
    if (picker.matches(":popover-open")) showReferences(chat);
    composer(chat);
  }

  async function loadRefs(chat: ChatSession, scope: ScenarioRef | null) {
    const key = scope ? JSON.stringify([scope.scenario_id, scope.scenario_version]) : "";
    if (chat.scope === key) {
      referenceChoices(chat);
      return;
    }
    chat.scope = key;
    chat.refs = [];
    chat.attachments = [];
    referenceChoices(chat);
    if (!scope) return;
    try {
      const query = new URLSearchParams({ ...scope, set: "reference" });
      const { items } = await app.request<{ items: RecipeRef[] }>("/api/recipes?" + query);
      if (chat.scope !== key) return;
      chat.refs = items.map(({ recipe_id, recipe_version }) => ({ recipe_id, recipe_version }));
      if (chat === active()) referenceChoices(chat);
    } catch (cause) {
      const error = requestFailure(cause);
      if (chat !== active() || chat.scope !== key) return;
      chat.scope = null;
      setStatus(error.message, () => loadRefs(chat, scope));
    }
  }

  function surface(
    host: HTMLElement,
    messages: SurfaceMessage[] | undefined,
    handler: ((ctx: AnswerContext) => void) | undefined,
    version: number,
    questionField?: string,
  ) {
    if (!Array.isArray(messages) || !messages.length) return;
    const area = el("div");
    area.className = handler ? "a2ui-surface" : "a2ui-surface a2ui-reference";
    if (questionField) area.dataset.questionField = questionField;
    host.append(area);
    if (handler) {
      questionArea = area;
      host.append(changedQuestion);
    }
    try {
      cleanups.push(window.recipeforgeA2ui.mountSurface(area, messages, handler));
    } catch {
      if (version === renderVersion)
        area.textContent = "입력 화면을 표시할 수 없습니다. 대화를 다시 열어 주세요.";
    }
  }

  function messageRow(msg: ChatMessage, showText = true) {
    const references = (msg.attachments || []).map((ref) => ({ label: summaryLabel(ref), full: label(ref) }));
    const row = window.recipeforgeMessage.create(
      {
        ...msg,
        created_at: msg.comparison_updated_at || msg.created_at,
      },
      { showText, references, hasReferenceView: Boolean(msg.reference_a2ui_messages?.length) },
    );
    if (msg.comparison_request_id) row.dataset.comparisonRequest = msg.comparison_request_id;
    if (msg.comparison_id) row.dataset.comparisonId = msg.comparison_id;
    return row;
  }

  function showResult(result: ComparisonResult) {
    const chat = active();
    if (!chat || chat.record?.conversation_id !== result.conversation_id) return false;
    const requestId = result.comparison_request_id;
    const log = byId("chat-log");
    let row = [...log.querySelectorAll<HTMLElement>(":scope > *")].findLast(
      (row) =>
        (requestId && row.dataset.comparisonRequest === requestId) ||
        (result.comparison_id && row.dataset.comparisonId === result.comparison_id),
    );
    if (!row && requestId && requestId === chat.record.comparison_request_id) {
      // Early saved conversations can have a confirmed request without an assistant row.
      row = messageRow({ role: "assistant", comparison_request_id: requestId });
      log.append(row);
    }
    if (!row) return false;
    window.recipeforgeMessage.setResult(row, result);
    return true;
  }

  function chatLog(chat: ChatSession | null) {
    const version = ++renderVersion;
    questionArea = null;
    cleanups.forEach((dispose) => dispose());
    cleanups = [];
    const state = chat?.record;
    const messages = state?.messages || [];
    const log = byId("chat-log");
    log.replaceChildren();
    surfaces.replaceChildren();
    const shownCards = new Set<string>();
    function cards(target: HTMLElement, frames?: SurfaceMessage[]) {
      const key = frames?.find((frame) => "createSurface" in frame)?.createSurface.surfaceId;
      if (key && !shownCards.has(key)) {
        shownCards.add(key);
        surface(target, frames, undefined, version);
      }
    }
    let currentQuestionMessage = false;
    for (const [index, msg] of messages.entries()) {
      const latestQuestion =
        msg.role === "assistant" &&
        index === messages.length - 1 &&
        state?.question_id &&
        state.a2ui_messages?.length &&
        msg.text === state.message;
      if (latestQuestion) currentQuestionMessage = true;
      const row = messageRow(msg, !latestQuestion);
      const body = row.querySelector<HTMLElement>(".message-body")!;
      if (latestQuestion) {
        surface(
          body,
          state.a2ui_messages,
          (data) => answerQuestion(chat, data),
          version,
          state.question?.field,
        );
      }
      cards(body, msg.reference_a2ui_messages);
      if (row.childNodes.length) log.append(row);
    }
    if (state?.question_id && !currentQuestionMessage) {
      surface(
        surfaces,
        state.a2ui_messages,
        (data) => answerQuestion(chat, data),
        version,
        state.question?.field,
      );
    }
    cards(surfaces, state?.reference_a2ui_messages);
    requestAnimationFrame(() => {
      if (version === renderVersion) scroll.scrollTop = scroll.scrollHeight;
    });
  }

  function refresh(reveal = false) {
    const chat = active();
    const title =
      chat?.record?.title || chat?.localTitle || (chat && draftTitle(chat.text, chat.attachments));
    heading.textContent = title || "에이전트 대화";
    heading.title = title || "";
    datasets.render();
    input.value = chat?.text || "";
    if (displayed !== (chat?.record || null)) {
      displayed = chat?.record || null;
      chatLog(chat);
    }
    if (questionArea) {
      questionArea.hidden = questionScopeChanged(chat);
      changedQuestion.hidden = !questionArea.hidden;
    }
    const turn = chat?.turn;
    const unsaved =
      turn &&
      (turn.body.expected_revision === undefined ||
        (chat?.record?.revision ?? 0) <= turn.body.expected_revision);
    const bubbles = (unsaved ? [turn.bubble, turn.reply] : [chat?.failedExample]).filter(
      (bubble): bubble is HTMLElement => bubble != null,
    );
    if (
      bubbles.length !== outgoing.childElementCount ||
      bubbles.some((el, i) => el !== outgoing.children[i])
    ) {
      outgoing.replaceChildren(...bubbles);
    }
    referenceChoices(chat);
    renderModels();
    const comparisonWaiting = Boolean(chat?.comparisonPending);
    const progress =
      turn && !turn.controller.signal.aborted ? turn.progress : comparisonWaiting ? comparing : null;
    setStatus(chat?.error || progress, chat?.retry, reveal);
  }

  function storeId(cid: string) {
    try {
      sessionStorage.setItem("recipeforge.conversation", cid);
    } catch {
      /* Storage disabled. */
    }
  }

  function rememberRequest(cid: string | null | undefined, body: MessageCommand | null = null) {
    if (!cid) return;
    try {
      const key = "recipeforge.pending." + cid;
      if (body) sessionStorage.setItem(key, JSON.stringify(body));
      else sessionStorage.removeItem(key);
    } catch {
      /* Network retries still work in memory when tab storage is unavailable. */
    }
  }

  function restoreRequest(record: ChatRecord) {
    const cid = record.conversation_id;
    const chat = session(cid);
    if (chat.turn || chat.pending) return;
    let body: MessageCommand | null;
    try {
      body = readPendingRequest(sessionStorage.getItem("recipeforge.pending." + cid));
    } catch {
      return;
    }
    if (!body || body.expected_revision === undefined) return;
    const confirmation = record.confirmation_request;
    const result = record.comparisons?.find(
      (item) => item.comparison_request_id === record.comparison_request_id,
    );
    const waitingForResult =
      record.revision === body.expected_revision + 1 &&
      ((record.state === "ready" && record.comparison_input?.agent_tool && !result) ||
        (confirmation?.request_id === body.request_id &&
          record.comparisons?.some(
            (item) => item.comparison_id === confirmation.comparison_id && item.state === "proposed",
          )));
    if (record.revision !== body.expected_revision && !waitingForResult) {
      rememberRequest(cid);
      return;
    }
    chat.pending = body;
    chat.error = "이전에 전송한 요청의 응답을 확인하지 못했습니다.";
    chat.retry = () => dispatch(chat, body);
    if (body.kind === "text" && record.revision === body.expected_revision) {
      chat.text = body.text;
      chat.attachments = [...(body.attachments || [])];
    }
  }

  function selectConversation(key: string, storedId = key) {
    const previous = active();
    if (previous?.localId && !previous.localTitle && !previous.text.trim() && !previous.attachments.length) {
      sessions.delete(previous.localId);
    }
    current = key;
    storeId(storedId);
  }

  function install(record: ChatRecord, switching = false) {
    const cid = record.conversation_id;
    const chat = session(cid);
    if (chat.record && record.revision < chat.record.revision) {
      if (!switching) return;
      record = chat.record;
    } else {
      chat.record = record;
      if (
        record.dataset_selection &&
        (!chat.datasetsEdited || sameDatasets(chat.datasets, record.dataset_selection))
      ) {
        chat.datasets = record.dataset_selection;
        chat.datasetsEdited = false;
      }
    }
    if (record.messages.length) chat.failedExample = null;
    if (record.messages.length && chat.localId) {
      sessions.delete(chat.localId);
      if (current === chat.localId) {
        current = cid;
        storeId(cid);
      }
      delete chat.localId;
      delete chat.localTitle;
    }
    if (switching) {
      selectConversation(cid);
      picker.hidePopover();
      datasets.close();
    }
    if (current !== cid) return;
    refresh();
    const comparisonId = activeComparison.selectConversation(record);
    void loadRefs(chat, referenceScope(chat));
    if (comparisonId) void loadComparison(chat, record, comparisonId);
  }

  async function loadComparison(chat: ChatSession, record: ChatRecord, comparisonId: string) {
    if (chat.comparisonPending === record) return;
    // The message endpoint executes the selected tool. Opening a thread only reads saved results.
    chat.comparisonPending = record;
    const visible = () => chat === active() && chat.record === record;
    if (visible() && !chat.turn && !chat.error) setStatus(comparing);
    try {
      const result = await app.request<ComparisonResult>(
        "/api/comparisons/" + encodeURIComponent(comparisonId),
      );
      if (visible()) activeComparison.accept(result);
    } catch (cause) {
      const error = requestFailure(cause);
      if (visible() && !chat.turn) setStatus(error.message, () => loadComparison(chat, record, comparisonId));
    } finally {
      if (chat.comparisonPending === record) {
        chat.comparisonPending = null;
        if (chat === active() && status.firstChild === comparing) setStatus();
      }
    }
  }

  async function openThread(cid: string, shouldFocus = true) {
    const seq = ++navigation;
    try {
      const record = await app.request<ChatRecord>(address(cid));
      if (seq !== navigation) return;
      if (!byId("threads").hidden) window.recipeforgeShell.closeThreads(true);
      restoreRequest(record);
      install(record, true);
      if (shouldFocus) focusTitle();
    } catch (cause) {
      const error = requestFailure(cause);
      if (seq !== navigation) return;
      if (error.status === 404) create(shouldFocus);
      else setStatus(error.message, () => openThread(cid, shouldFocus));
    }
  }

  function openLocal(key: string, focusAfterOpen?: () => void) {
    ++navigation;
    selectConversation(key, draftKey);
    if (!byId("threads").hidden) window.recipeforgeShell.closeThreads(true);
    picker.hidePopover();
    datasets.close();
    refresh();
    const chat = session(key);
    activeComparison.selectConversation(chat.record);
    void loadRefs(chat, referenceScope(chat));
    focusAfterOpen?.();
  }

  function draftTitle(text: string, attachments: RecipeRef[]) {
    return text.trim().slice(0, 72) || attachments.map(summaryLabel).join(", ");
  }

  function create(shouldFocus = true) {
    const requestId = id();
    const key = "local-" + requestId;
    const draft = session(key);
    draft.localId = key;
    draft.createRequest = requestId;
    openLocal(key, shouldFocus ? focus : undefined);
  }

  function historyEntry(title: string, subtitle: string, key: string, open: () => void) {
    const button = el("button", title || "새 대화");
    button.className = "entry";
    button.type = "button";
    button.setAttribute("aria-current", String(key === current));
    button.append(el("small", subtitle));
    button.onclick = open;
    return button;
  }

  function otherLocalEntries(saved: ConversationSummary[] = []) {
    const savedIds = new Set(saved.map((item) => item.conversation_id));
    const entries = [];
    for (const [key, chat] of sessions) {
      if (
        key !== chat.localId ||
        key === current ||
        (chat.record && savedIds.has(chat.record.conversation_id))
      )
        continue;
      const title = chat.localTitle || draftTitle(chat.text, chat.attachments);
      if (!title) continue;
      const status = chat.turn ? "응답 대기" : chat.retry ? "다시 시도" : "작성 중";
      entries.push(
        historyEntry(title, status, key, () => {
          if (chat.localId) openLocal(chat.localId, focusTitle);
          else if (chat.record) void openThread(chat.record.conversation_id);
        }),
      );
    }
    return entries.reverse();
  }

  async function history() {
    const menu = byId("menu");
    const threads = byId("threads");
    if (!threads.hidden) {
      window.recipeforgeShell.closeThreads(true);
      return;
    }
    threads.hidden = false;
    menu.setAttribute("aria-expanded", "true");
    const seq = ++menuRequest;
    const loading = app.waitingIndicator("불러오는 중");
    loading.setAttribute("role", "status");
    list.replaceChildren(...otherLocalEntries(), loading);
    try {
      const { items } = await app.request<{ items: ConversationSummary[] }>(historyUrl);
      if (threads.hidden || seq !== menuRequest) return;
      list.replaceChildren(
        ...otherLocalEntries(items),
        ...items.map((item) =>
          historyEntry(item.title, states[item.state] || "", item.conversation_id, () =>
            openThread(item.conversation_id),
          ),
        ),
      );
      if (!list.childElementCount) list.append(el("span", "저장된 대화가 없습니다."));
      list.querySelector<HTMLElement>('[aria-current="true"],button')?.focus({ preventScroll: true });
    } catch (cause) {
      const error = requestFailure(cause);
      if (!threads.hidden && seq === menuRequest) {
        list.replaceChildren(...otherLocalEntries(), el("span", error.message));
      }
    }
  }

  function restoreDraft(chat: ChatSession, turn: ChatTurn) {
    if (turn.tookDraft && !turn.draftEdited && turn.body.kind === "text") {
      chat.text = turn.body.text;
      if (chat.scope === turn.scope) chat.attachments = [...turn.body.attachments];
    }
  }

  function finishTurn(chat: ChatSession, turn: ChatTurn, record: ChatRecord | null, cancelled: boolean) {
    if (chat.turn !== turn) return;
    const { body } = turn;
    rememberRequest(turn.cid);
    if (cancelled) restoreDraft(chat, turn);
    chat.turn = null;
    chat.pending = null;
    chat.retry = null;
    chat.error = cancelled ? "응답을 중단했습니다." : "";
    const previous = chat.record;
    // Cancelling advances only the revision. Keep the engineer's unsent A2UI field values.
    if (
      cancelled &&
      body.kind === "answer" &&
      record &&
      record.question_id === body.question_id &&
      displayed === previous &&
      previous &&
      previous.revision === body.expected_revision &&
      record.revision === body.expected_revision + 1
    )
      displayed = record;
    if (record) install(record);
    if (chat === active()) {
      if (!record || current === chat.localId || (previous && previous.revision > record.revision)) refresh();
      focus();
    }
  }

  async function cancelMessage(cid: string, body: MessageCommand) {
    const path = address(cid);
    try {
      return await app.request<{ cancelled: boolean; conversation: ChatRecord }>(path + "/messages/cancel", {
        body,
      });
    } catch (cause) {
      const error = requestFailure(cause);
      if (error.code !== "stale_revision") throw error;
      return { cancelled: true, conversation: await app.request<ChatRecord>(path) };
    }
  }

  async function stop(chat: ChatSession) {
    const turn = chat.turn;
    if (chat !== active() || !turn || turn.cancelling) return;
    turn.controller.abort();
    if (!turn.cid) {
      finishTurn(chat, turn, null, true);
      return;
    }
    turn.cancelling = true;
    chat.retry = null;
    chat.error = "응답을 중단하는 중";
    refresh();
    focus();
    try {
      const result = await cancelMessage(turn.cid, turn.body);
      finishTurn(chat, turn, result.conversation, result.cancelled);
    } catch {
      turn.cancelling = false;
      chat.error = "응답 중단 여부를 확인할 수 없습니다.";
      chat.retry = () => stop(chat);
      if (active() === chat) refresh();
    }
  }

  sendButton.onclick = (event) => {
    const chat = active();
    if (chat?.turn) {
      event.preventDefault();
      void stop(chat);
    }
  };

  async function dispatch(chat: ChatSession, body: MessageCommand, fromExample = false) {
    if (!chat || chat.turn || chat !== active()) return;
    if (chat.localId && body.kind === "text") chat.localTitle = draftTitle(body.text, body.attachments);
    chat.pending = body;
    const tookDraft =
      !fromExample &&
      body.kind === "text" &&
      chat.text === body.text &&
      JSON.stringify(chat.attachments) === JSON.stringify(body.attachments);
    const bubble =
      body.kind === "text"
        ? messageRow({ ...body, role: "user", created_at: new Date().toISOString() })
        : null;
    const turn: ChatTurn = {
      body,
      controller: new AbortController(),
      cid: null,
      cancelling: false,
      draftEdited: false,
      scope: chat.scope,
      tookDraft,
      bubble,
      progress: creating,
    };
    chat.failedExample = null;
    const { signal } = turn.controller;
    chat.turn = turn;
    chat.error = "";
    chat.retry = null;
    if (tookDraft) {
      chat.text = "";
      chat.attachments = [];
    }
    refresh(true);
    let cid = chat.record?.conversation_id;
    try {
      if (loadingDefaults && body.kind === "text") {
        const defaults = await loadingDefaults;
        if (signal.aborted) return;
        if (!body.model_ref && defaults.model) body.model_ref = defaults.model;
        if (!body.dataset_selection && defaults.datasets) body.dataset_selection = defaults.datasets;
      }
      if (!cid) {
        const created = await app.request<ChatRecord>("/api/conversations", {
          body: { request_id: chat.createRequest },
          signal,
        });
        if (signal.aborted) return;
        chat.record = created;
        cid = created.conversation_id;
        sessions.set(cid, chat);
      }
      const record = chat.record;
      if (!record) throw new Error("대화를 열 수 없습니다.");
      body.expected_revision ??= record.revision;
      turn.cid = cid;
      if (chat === active()) storeId(cid);
      rememberRequest(cid, body);
      turn.progress = body.kind === "text" && !record.question_id ? interpreting : validating;
      if (chat === active()) setStatus(turn.progress);
      let updated = await app.request<ChatRecord>(address(cid) + "/messages", {
        body,
        signal,
        stream: {
          result: "conversation",
          update(event) {
            if (
              signal.aborted ||
              chat.turn !== turn ||
              (chat.record?.revision ?? 0) > (body.expected_revision ?? 0)
            )
              return;
            const blocks = event.type === "blocks" && event.blocks.length ? event.blocks : null;
            const delta = event.type === "delta" ? event.text : "";
            if (!blocks && !delta) return;
            const follow = chat === active() && atEnd();
            if (!turn.reply) {
              turn.reply = messageRow({ role: "assistant" });
              turn.progress = null;
              if (chat === active()) refresh();
            }
            if (blocks) {
              window.recipeforgeMessage.setResult(
                turn.reply,
                { comparison_reply: blocks },
                Boolean(turn.hasBlocks),
              );
              turn.hasBlocks = true;
            } else if (!turn.hasBlocks) {
              window.recipeforgeMessage.appendDelta(turn.reply, delta);
            }
            if (follow) scroll.scrollTop = scroll.scrollHeight;
          },
        },
      });
      if (signal.aborted) return;
      if (chat.record && chat.record.revision > updated.revision)
        updated = await app.request<ChatRecord>(address(cid), { signal });
      if (!signal.aborted) finishTurn(chat, turn, updated, false);
    } catch (cause) {
      const error = requestFailure(cause);
      if (signal.aborted) return;
      if (cid && error.status === 409) {
        chat.pending = null;
        try {
          const latest = await app.request<ChatRecord>(address(cid), { signal });
          if (!signal.aborted) install(latest);
        } catch {
          /* Can be recovered from history. */
        }
        if (signal.aborted) return;
      }
      restoreDraft(chat, turn);
      chat.turn = null;
      if (fromExample && !chat.record?.messages.length) chat.failedExample = turn.bubble;
      if (error.status && error.status < 500) {
        chat.pending = null;
        rememberRequest(cid);
      }
      chat.error = error.message;
      chat.retry = !error.status || error.status >= 500 ? () => dispatch(chat, body, fromExample) : null;
      if (chat === active()) {
        refresh();
        const field =
          error.status === 422 &&
          error.field === "value" &&
          body.kind === "answer" &&
          chat.record?.question_id === body.question_id &&
          questionArea?.querySelector<HTMLElement>(".a2ui-textfield");
        if (field && questionArea) {
          chat.error = "";
          setStatus();
          let note = questionArea.querySelector<HTMLElement>(".a2ui-field-error");
          if (!note) {
            note = el("div");
            note.className = "a2ui-field-error";
            note.id = "current-answer-error";
            note.setAttribute("role", "alert");
            questionArea.append(note);
            field.setAttribute("aria-errormessage", note.id);
            field.setAttribute("aria-invalid", "true");
            const fieldError = note;
            field.addEventListener(
              "input",
              () => {
                fieldError.remove();
                field.removeAttribute("aria-invalid");
                field.removeAttribute("aria-errormessage");
              },
              { once: true },
            );
          }
          note.textContent = error.message;
          field.focus();
        }
      }
    }
  }

  function answerQuestion(chat: ChatSession | null, context: AnswerContext) {
    if (
      !chat?.record ||
      chat !== active() ||
      context.question_id !== chat.record.question_id ||
      chat.turn ||
      questionScopeChanged(chat)
    )
      return;
    const prior = chat.pending;
    const reusable =
      prior?.kind === "answer" &&
      prior.question_id === context.question_id &&
      JSON.stringify(prior.value) === JSON.stringify(context.value);
    void dispatch(
      chat,
      reusable
        ? prior
        : {
            request_id: id(),
            expected_revision: chat.record.revision,
            kind: "answer",
            question_id: context.question_id,
            value: context.value,
          },
    );
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    const chat = active();
    const fromExample = event.submitter === startExample;
    const text = fromExample ? byId("example-description").textContent : input.value;
    if (!chat || chat.turn || (!text.trim() && !chat.attachments.length)) return;
    window.recipeforgeShell.openAgentForMessage();
    const selected = datasets.selection(chat);
    if (selected && (!selected.train || !selected.test)) {
      datasets.open();
      setStatus("Train 셋과 Test 셋을 모두 선택하세요.");
      return;
    }
    const model = selectedModel(chat).ref;
    if (fromExample && !chat.text.trim()) chat.text = "";
    const body = {
      kind: "text" as const,
      text,
      attachments: [...chat.attachments],
      ...(model ? { model_ref: model } : {}),
      ...(selected ? { dataset_selection: selected } : {}),
    };
    const old = chat.pending;
    const same =
      old?.kind === "text" &&
      old.text === body.text &&
      JSON.stringify(old.attachments) === JSON.stringify(body.attachments) &&
      JSON.stringify(old.dataset_selection) === JSON.stringify(body.dataset_selection);
    void dispatch(chat, same ? old : { request_id: id(), ...body }, fromExample);
    if (fromExample) focus();
  };
  input.oninput = () => {
    const chat = active();
    if (!chat) return;
    chat.text = input.value;
    if (chat.turn) chat.turn.draftEdited = true;
    else if (!chat.failedExample) {
      chat.pending = null;
      chat.error = "";
      chat.retry = null;
      setStatus();
    }
    composer(chat);
  };
  modelPicker.addEventListener("change", () => {
    const chat = active();
    if (chat) {
      chat.model = modelPicker.value;
      modelPicker.title = selectedModel(chat).ref?.model_id ?? "";
      if (!chat.turn) chat.pending = null;
    }
  });
  referenceSearch.oninput = () => showReferences(active());
  referenceSearch.onkeydown = (event) => {
    if (event.key === "Enter") event.preventDefault();
  };
  picker.addEventListener("beforetoggle", (event) => {
    referenceSearch.value = "";
    if (event.newState === "open") showReferences(active());
    else {
      referenceList.replaceChildren();
      moreReferences.onclick = null;
    }
  });
  picker.ontoggle = (event) => {
    if (event.newState === "open") {
      (referenceSearch.hidden ? referenceList.querySelector("button") : referenceSearch)?.focus();
    }
  };
  byId("menu").onclick = history;
  byId("new-chat").onclick = () => create();
  window.recipeforgeChat = { active: () => active()?.record || null, focus, showResult };

  let loadingDefaults: Promise<{ model?: ModelRef | null; datasets: DatasetSelection | null }> | null =
    Promise.all([window.recipeforgeSettings?.ready, datasets.load()]).then(() => {
      loadingDefaults = null;
      const chat = active();
      if (chat) void loadRefs(chat, referenceScope(chat));
      return { model: selectedModel(null).ref, datasets: datasets.selection(null) };
    });
  let selected: string | null = null;
  try {
    selected = sessionStorage.getItem("recipeforge.conversation");
  } catch {
    /* Storage disabled. */
  }
  refresh();
  if (selected && selected !== draftKey) void openThread(selected, false);
  else create(false);
})();
