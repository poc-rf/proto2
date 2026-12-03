import { byId } from "../shared/dom";

(() => {
  const settings = byId("settings");
  const sidebar = byId("settings-panel");
  const compact = matchMedia("(max-width: 660px)");
  const panel = window.recipeforgeSidePanel.mount(sidebar, {
    label: "설정 메뉴",
    foldId: "settings-fold",
    splitterId: "settings-splitter",
    sizes: () =>
      compact.matches
        ? { initial: 48, min: 48, max: 48, rail: 40 }
        : { initial: 196, min: 160, max: Math.min(360, settings.clientWidth - 320) },
  });
  const tablist = byId("settings-tabs");
  const tabs = [...tablist.querySelectorAll<HTMLElement>('[role="tab"]')];
  const panelFor = (tab: HTMLElement) => byId(tab.getAttribute("aria-controls") || "");

  function select(tab: HTMLElement, focus = false) {
    for (const item of tabs) {
      const selected = item === tab;
      item.setAttribute("aria-selected", String(selected));
      item.tabIndex = selected ? 0 : -1;
      panelFor(item).hidden = !selected;
    }
    if (focus) {
      if (sidebar.hasAttribute("data-folded")) {
        const heading = panelFor(tab).querySelector("h2");
        if (!heading) return;
        heading.tabIndex = -1;
        heading.focus();
      } else tab.focus();
    }
  }
  for (const tab of tabs) {
    tab.onclick = () => select(tab);
    tab.onkeydown = (event) => {
      const index = tabs.indexOf(tab);
      const positions: Record<string, number> = {
        ArrowDown: (index + 1) % tabs.length,
        ArrowUp: (index + tabs.length - 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      };
      const next = positions[event.key];
      if (next === undefined) return;
      event.preventDefault();
      select(tabs[next], true);
    };
  }
  const server = byId("settings-tab-server");
  const models = byId("settings-tab-models");
  byId("settings-go-models").onclick = () => select(models, true);
  byId("settings-go-server").onclick = () => {
    select(server);
    byId("address").focus();
  };
  byId("settings-form").addEventListener(
    "invalid",
    (event) => {
      const target = event.target;
      if (!(target instanceof Node)) return;
      const tab = tabs.find((item) => panelFor(item).contains(target));
      if (tab) select(tab);
    },
    true,
  );

  function setModelsAvailable(available: boolean) {
    byId("models").hidden = !available;
    byId("settings-models-empty").hidden = available;
    byId("settings-go-models").hidden = !available;
  }
  function enter() {
    select(server);
    panel.refresh();
    const headingVisible = !sidebar.hasAttribute("data-folded") && !compact.matches;
    byId(headingVisible ? "settings-heading" : "settings-fold").focus();
  }
  window.recipeforgeSettingsNavigation = { enter, showServer: () => select(server), setModelsAvailable };
})();
