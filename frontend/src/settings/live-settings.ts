import { byId as el } from "../shared/dom";
import { requestFailure } from "../shared/request-error";
import type { RequestOptions } from "../runtime";
import type { Endpoint, Settings, Provider } from "./contracts";

type ModelList = { status: "unsupported" } | { status: "supported"; models: { id: string; label: string }[] };

// The local server supplies persisted settings. Opening the design file uses its standalone sample.
(() => {
  if (!window.recipeforgeRuntime?.connected) return;

  const form = el("settings-form");
  const endpointInput = el("address");
  const defaultInput = el("default-model");
  const modelList = el("model-options");
  const lookupStatus = el("model-lookup-status");
  const loading = window.recipeforgeRuntime.waitingIndicator("모델 목록을 불러오는 중");
  const feedback = el("settings-feedback");
  let state: Settings = { providers: [], default_model: null, revision: 0 };
  let sequence = 0;
  let lookup: string | null = null;
  let lookupPromise: Promise<void> | undefined;
  let lookupTimer: number | undefined;
  let writes = Promise.resolve();
  let writeNumber = 0;
  let conflictEpoch = 0;
  let connectionEdited = false;
  const composerModels = () => ({
    choices: state.providers.flatMap((provider) =>
      provider.enabled_models.map((model) => ({
        ref: { provider_id: provider.provider_id, model_id: model },
        label: model + (state.providers.length > 1 ? " · " + provider.base_url : ""),
      })),
    ),
    defaultModel: state.default_model,
  });
  const publishModels = () => window.dispatchEvent(new Event("recipeforge:models"));
  function showFeedback(message: string) {
    feedback.textContent = message;
    feedback.hidden = !message;
  }
  function report(message: string) {
    lookupStatus.replaceChildren();
    showFeedback(message);
  }
  function requestProviders<T = Settings>(suffix = "", options: RequestOptions = {}) {
    return window.recipeforgeRuntime.request<T>("/api/settings/providers" + suffix, {
      errorMessage: "모델 설정을 읽을 수 없습니다.",
      ...options,
    });
  }
  const normalized = () => endpointInput.value.trim().replace(/\/+$/, "");
  const stored = () => state.providers.find((p) => p.base_url === normalized());
  const currentEndpoint = (): Endpoint => ({
    type: stored()?.type || (window.recipeforgeRuntime.isLoopbackAddress(normalized()) ? "local" : "inhouse"),
    protocol: "openai_compatible",
    base_url: normalized(),
    auth_ref: el("auth-field").hidden ? null : el("auth-ref").value.trim() || null,
  });
  const checked = () =>
    Array.from(modelList.querySelectorAll<HTMLInputElement>("input:checked"), (item) => item.value);
  const listedModels = () =>
    Array.from(
      modelList.querySelectorAll<HTMLInputElement>('input[type="checkbox"]'),
      (input) => input.value,
    );
  function updateDefault(wanted: string | null | undefined) {
    const ids = checked();
    defaultInput.replaceChildren(...ids.map((m) => new Option(m, m)));
    if (wanted && ids.includes(wanted)) defaultInput.value = wanted;
    defaultInput.disabled = !ids.length;
  }
  function drawModels(
    ids: string[],
    enabled: string[],
    preferred: string | null | undefined,
    manual = false,
  ) {
    modelList.replaceChildren();
    const available = new Set([...ids, ...enabled]);
    for (const id of available) {
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = id;
      input.checked = enabled.includes(id);
      const label = document.createElement("label");
      label.className = "check";
      const name = document.createElement("span");
      name.className = "settings-model-name";
      name.textContent = id;
      label.append(input, name);
      modelList.append(label);
    }
    window.recipeforgeShowModels(manual || available.size > 0);
    updateDefault(preferred);
  }
  function addManualEntry() {
    const manual = document.createElement("div");
    manual.className = "settings-manual-model";
    const field = document.createElement("input");
    field.setAttribute("aria-label", "추가할 모델 ID");
    field.placeholder = "모델 ID";
    const add = document.createElement("button");
    add.type = "button";
    add.className = "plain";
    add.textContent = "모델 추가";
    add.onclick = () => {
      const id = field.value.trim();
      if (!id) return;
      drawModels([...listedModels(), id], [...checked(), id], defaultInput.value, true);
      modelList.append(manual);
      field.value = "";
      field.focus();
      queueSave();
    };
    field.onkeydown = (event) => {
      if (event.key !== "Enter" || event.isComposing) return;
      event.preventDefault();
      add.click();
    };
    manual.append(field, add);
    modelList.append(manual);
  }
  modelList.onchange = (event) => {
    if (!(event.target instanceof HTMLInputElement) || !event.target.matches('input[type="checkbox"]'))
      return;
    updateDefault(defaultInput.value);
    queueSave();
  };
  defaultInput.onchange = () => queueSave();
  form.onsubmit = (event) => event.preventDefault();
  function edit(provider: Provider | null | undefined) {
    endpointInput.value = provider?.base_url || "";
    el("auth-ref").value = provider?.auth_ref || "";
    el("auth-field").hidden = !provider?.auth_ref;
    drawModels(provider?.enabled_models || [], provider?.enabled_models || [], state.default_model?.model_id);
  }
  async function open() {
    if (lookup && connectionEdited) {
      const prior = sequence;
      await lookupPromise;
      if (prior !== sequence || el("settings").hidden) return;
    }
    clearTimeout(lookupTimer);
    lookup = null;
    connectionEdited = false;
    edit(null);
    const ticket = ++sequence;
    report("");
    try {
      await writes;
      if (ticket !== sequence) return;
      const saved = await requestProviders();
      if (ticket !== sequence) return;
      state = saved;
      const p = state.providers.find((provider) => provider.provider_id === state.default_model?.provider_id)
        ?? state.providers.at(-1);
      el("saved-addresses").replaceChildren(
        ...state.providers.map((item) => new Option(item.base_url, item.base_url)),
      );
      edit(p);
      publishModels();
      if (p) await load();
    } catch (e) {
      if (ticket === sequence) report(requestFailure(e).message);
    }
  }
  const invalidate = () => {
    ++sequence;
    lookup = null;
    connectionEdited = true;
    drawModels([], [], null);
    report("");
  };
  function scheduleLookup() {
    clearTimeout(lookupTimer);
    lookupTimer = window.setTimeout(() => {
      if (!el("settings").hidden && endpointInput.validity.valid) void load();
    }, 400);
  }
  endpointInput.oninput = () => {
    invalidate();
    const prior = stored();
    el("auth-ref").value = prior?.auth_ref || "";
    el("auth-field").hidden = !prior?.auth_ref;
    scheduleLookup();
  };
  el("auth-ref").oninput = () => {
    invalidate();
    scheduleLookup();
  };
  function load() {
    clearTimeout(lookupTimer);
    lookupTimer = undefined;
    if (!endpointInput.reportValidity()) return;
    const endpoint = currentEndpoint();
    const key = JSON.stringify(endpoint);
    if (lookup === key) return lookupPromise;
    lookup = key;
    lookupPromise = discover(endpoint);
    return lookupPromise;
  }
  async function discover(endpoint: Endpoint) {
    const ticket = ++sequence;
    try {
      report("");
      lookupStatus.append(loading);
      const result = await requestProviders<ModelList>("/models", { body: endpoint });
      if (ticket !== sequence) return;
      const saved = state.providers.find((p) => p.type === endpoint.type && p.base_url === endpoint.base_url);
      const hasDraft = !el("models").hidden;
      const firstModel = result.status === "supported" ? result.models[0]?.id : undefined;
      const initialize = state.revision === 0 && saved?.provider_id === "llama-app" && !state.default_model;
      const enabled = initialize && firstModel ? [firstModel] : hasDraft ? checked() : saved?.enabled_models || [];
      const preferred = hasDraft ? defaultInput.value : state.default_model?.model_id;
      if (result.status === "unsupported") {
        drawModels(hasDraft ? listedModels() : enabled, enabled, preferred, true);
        addManualEntry();
        report("");
        lookupStatus.textContent =
          "제공자가 목록 조회를 지원하지 않습니다. 아래에서 모델 ID를 직접 입력하세요.";
      } else {
        drawModels(
          result.models.map((m) => m.id),
          enabled,
          preferred,
        );
        report("");
        lookupStatus.textContent = result.models.length
          ? `모델 ${result.models.length}개를 불러왔습니다.`
          : "연결됐지만 제공자가 반환한 모델이 없습니다.";
      }
      if (connectionEdited || (initialize && firstModel)) {
        connectionEdited = false;
        queueSave(!(initialize && firstModel));
      }
    } catch (e) {
      if (ticket !== sequence) return;
      if (endpoint.type === "inhouse" && requestFailure(e).code === "provider_auth_failed") {
        el("auth-field").hidden = false;
        if (!el("settings").hidden) {
          el("auth-ref").focus();
        }
      }
      report(requestFailure(e).message);
    } finally {
      if (ticket === sequence) lookup = null;
    }
  }
  el("load-models").onclick = load;
  function close() {
    if (connectionEdited && (lookup || lookupTimer) && endpointInput.validity.valid) {
      void load();
      return;
    }
    clearTimeout(lookupTimer);
    lookupTimer = undefined;
    ++sequence;
    lookup = null;
  }
  async function persist(endpoint: Endpoint, selection: { models: string[]; base: string } | null) {
    const previous = state.providers.find((provider) => provider.base_url === endpoint.base_url);
    const id = previous?.provider_id || "provider-" + window.recipeforgeRuntime.randomUUID();
    const enabled = selection?.models ?? previous?.enabled_models ?? [];
    const entry = { ...endpoint, provider_id: id, enabled_models: enabled };
    const providers = [...state.providers.filter((provider) => provider.provider_id !== id), entry];
    let preferred = state.default_model;
    if (selection?.base) {
      preferred = { provider_id: id, model_id: selection.base };
    } else if (
      !providers.some(
        (p) =>
          preferred &&
          p.provider_id === preferred.provider_id &&
          p.enabled_models.includes(preferred.model_id),
      )
    ) {
      const first = providers.find((p) => p.enabled_models.length);
      preferred = first ? { provider_id: first.provider_id, model_id: first.enabled_models[0] } : null;
    }
    const result = await requestProviders("", {
      method: "PUT",
      body: {
        expected_revision: state.revision,
        request_id: window.recipeforgeRuntime.randomUUID(),
        providers,
        default_model: preferred,
      },
    });
    state = result;
    publishModels();
  }

  function queueSave(connectionOnly = false) {
    const endpoint = currentEndpoint();
    const selection = connectionOnly ? null : { models: checked(), base: defaultInput.value };
    const number = ++writeNumber;
    const epoch = conflictEpoch;
    showFeedback("저장 중…");
    // Each PUT uses the revision returned by the preceding write, even after the editor closes.
    writes = writes.then(async () => {
      if (epoch !== conflictEpoch) return;
      try {
        await persist(endpoint, selection);
        if (number === writeNumber) showFeedback("자동 저장됨");
      } catch (error) {
        const conflict = requestFailure(error).code === "stale_revision";
        if (conflict) ++conflictEpoch;
        let recovered = false;
        try {
          state = await requestProviders();
          publishModels();
          recovered = true;
        } catch {
          /* The next edit can retry when the server is reachable. */
        }
        if (!conflict && number !== writeNumber) return;
        if (recovered && !el("settings").hidden && normalized() === endpoint.base_url) {
          const provider = stored();
          const manual = !!modelList.querySelector(".settings-manual-model");
          const enabled = provider?.enabled_models ?? [];
          const ids = new Set([...listedModels(), ...enabled]);
          if (provider) el("auth-ref").value = provider.auth_ref || "";
          connectionEdited = !provider;
          drawModels([...ids], enabled, state.default_model?.model_id, manual);
          if (manual) addManualEntry();
        }
        showFeedback(
          conflict
            ? "다른 창에서 설정이 변경되었습니다. 선택을 다시 확인하세요."
            : "자동 저장을 확인할 수 없습니다. " + requestFailure(error).message,
        );
      }
    });
  }
  const ready = requestProviders()
    .then((saved) => {
      if (saved.revision >= state.revision) state = saved;
      publishModels();
    })
    .catch((error: unknown) => {
      report(requestFailure(error).message);
    });
  window.recipeforgeSettings = { open, close, ready, composerModels };
})();
