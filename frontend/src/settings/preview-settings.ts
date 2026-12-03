import { byId } from "../shared/dom";
import type { PreviewSettings, PreviewModelChange } from "./contracts";

(() => {
  "use strict";
  if (window.recipeforgeRuntime.connected || window.recipeforgeRuntime.datasetView) return;

  let savedSettings: PreviewSettings = {
    provider: "local",
    address: "http://127.0.0.1:8080/v1",
    models: ["demo-chat", "demo-small"],
    base: "demo-chat",
  };
  const checks = Array.from(document.querySelectorAll<HTMLInputElement>('input[name="model"]'));
  function activeModels() {
    return checks.filter((input) => input.checked).map((input) => input.value);
  }
  function updateDefault(preferred: string) {
    const selected = activeModels();
    byId("default-model").replaceChildren(...selected.map((id) => new Option(id, id)));
    if (selected.includes(preferred)) byId("default-model").value = preferred;
    byId("default-model").disabled = !selected.length;
  }
  const settingsNavigation = window.recipeforgeSettingsNavigation;
  let demoLookupTimer: number | undefined;
  function openSettings() {
    clearTimeout(demoLookupTimer);
    byId("model-lookup-status").textContent = "";
    byId("settings-feedback").textContent = "";
    byId("address").value = savedSettings.address;
    checks.forEach((input) => {
      input.checked = savedSettings.models.includes(input.value);
    });
    settingsNavigation.setModelsAvailable(true);
    updateDefault(savedSettings.base);
  }
  byId("address").oninput = () => {
    settingsNavigation.setModelsAvailable(false);
    byId("model-lookup-status").textContent = "";
    byId("settings-feedback").textContent = "";
    clearTimeout(demoLookupTimer);
    demoLookupTimer = window.setTimeout(() => {
      if (!byId("settings").hidden && byId("address").validity.valid) loadDemoModels();
    }, 400);
  };
  function loadDemoModels() {
    clearTimeout(demoLookupTimer);
    demoLookupTimer = undefined;
    if (!byId("address").reportValidity()) return;
    const sameProvider = byId("address").value === savedSettings.address;
    if (byId("models").hidden) {
      checks.forEach((input) => {
        input.checked = sameProvider && savedSettings.models.includes(input.value);
      });
      settingsNavigation.setModelsAvailable(true);
      updateDefault(sameProvider ? savedSettings.base : "");
      if (!sameProvider) savePreviewSettings();
    }
    byId("model-lookup-status").textContent = `모델 ${checks.length}개를 불러왔습니다.`;
  }
  byId("load-models").onclick = loadDemoModels;
  checks.forEach((input) => {
    input.onchange = () => {
      updateDefault(byId("default-model").value);
      savePreviewSettings();
    };
  });
  byId("default-model").onchange = savePreviewSettings;
  byId("settings-form").onsubmit = (event) => event.preventDefault();
  function savePreviewSettings() {
    const providerChanged = savedSettings.address !== byId("address").value;
    savedSettings = {
      provider: window.recipeforgeRuntime.isLoopbackAddress(byId("address").value) ? "local" : "internal",
      address: byId("address").value,
      models: activeModels(),
      base: byId("default-model").value,
    };
    window.dispatchEvent(
      new CustomEvent<PreviewModelChange>("recipeforge:preview-models", { detail: { providerChanged } }),
    );
    byId("settings-feedback").textContent = "이 탭에 자동 적용됨";
  }
  window.recipeforgeSettings = {
    current: () => savedSettings,
    open: openSettings,
    close() {
      if (demoLookupTimer && byId("address").validity.valid) loadDemoModels();
      clearTimeout(demoLookupTimer);
      demoLookupTimer = undefined;
    },
  };
})();
