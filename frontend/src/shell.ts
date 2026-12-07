import { byId } from "./shared/dom";
type Page = keyof typeof pages;
let currentPage: Page | null = null;
const agentDrawer = byId("agent-drawer");
const agentToggle = byId("agent-toggle");
const wideAgent = matchMedia("(min-width: 1100px)");
const chatInput = byId("chat-input");
const chatScroll = byId("chat-scroll");
const referencePicker = byId("reference-options");
const deleteDialog = byId("thread-delete-dialog");
let returnFromAgent: HTMLElement = agentToggle;

const attachButton = byId("attach-button");
function positionReferencePicker() {
  const anchor = attachButton.getBoundingClientRect();
  referencePicker.style.left = Math.min(anchor.left, Math.max(8, innerWidth - 216)) + "px";
  referencePicker.style.bottom = Math.max(4, innerHeight - anchor.top + 4) + "px";
}
referencePicker.onbeforetoggle = (event) => {
  attachButton.setAttribute("aria-expanded", String(event.newState === "open"));
  if (event.newState === "open") positionReferencePicker();
};
window.addEventListener("resize", () => {
  if (referencePicker.matches(":popover-open")) positionReferencePicker();
});

function openAgent(trigger: HTMLElement = agentToggle) {
  if (!wideAgent.matches && !agentDrawer.matches(":modal")) {
    returnFromAgent = trigger;
    agentDrawer.close();
    agentDrawer.setAttribute("role", "dialog");
    agentDrawer.showModal();
    agentToggle.setAttribute("aria-expanded", "true");
  }
  window.recipeforgeChat?.focus(trigger);
}
function openAgentForMessage() {
  if (!wideAgent.matches && !agentDrawer.matches(":modal")) openAgent(chatInput);
}

function closeAgent(returnFocus = true) {
  if (!agentDrawer.matches(":modal")) return;
  agentDrawer.close();
  agentDrawer.setAttribute("role", "region");
  agentDrawer.open = true;
  agentToggle.setAttribute("aria-expanded", String(wideAgent.matches));
  if (returnFocus) returnFromAgent.focus({ preventScroll: true });
}
wideAgent.addEventListener("change", () => {
  const focused = document.activeElement;
  if (wideAgent.matches) {
    closeAgent(false);
    if (focused instanceof HTMLElement && agentDrawer.contains(focused))
      (focused === byId("close-agent") ? chatInput : focused).focus();
  } else if (focused instanceof HTMLElement && chatScroll.contains(focused)) {
    openAgent();
    focused.focus();
  }
  agentToggle.setAttribute("aria-expanded", String(wideAgent.matches || agentDrawer.matches(":modal")));
});
chatInput.onkeydown = (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  byId("chat-composer").requestSubmit();
};
agentToggle.onclick = () => openAgent();
agentToggle.setAttribute("aria-expanded", String(wideAgent.matches));
byId("close-agent").onclick = () => closeAgent();
agentDrawer.oncancel = (event) => {
  event.preventDefault();
  closeAgent();
};

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !deleteDialog.open && !threads.hidden) {
    event.preventDefault();
    closeThreads(true);
  }
});
const threads = byId("threads");
const historyButton = byId("menu");

function closeThreads(returnFocus = false) {
  if (deleteDialog.open) deleteDialog.close();
  threads.hidden = true;
  historyButton.setAttribute("aria-expanded", "false");
  if (returnFocus) historyButton.focus({ preventScroll: true });
}

byId("close-threads").onclick = () => closeThreads(true);
const gear = byId("settings-link");
const pages = {
  work: { button: byId("resume-current"), heading: byId("stage-heading") },
  dashboard: { button: byId("dashboard-link"), heading: byId("dashboard-heading") },
  validation: { button: byId("validation-link"), heading: byId("validation-heading") },
  settings: { button: gear, heading: byId("settings-heading") },
  datasets: { button: byId("dataset-link"), heading: byId("dataset-page-heading") },
};
function syncPage() {
  const hash = location.hash.slice(1);
  const page = Object.hasOwn(pages, hash) ? (hash as Page) : "work";
  if (page === currentPage) return;
  const previous = currentPage;
  currentPage = page;
  if (previous === "datasets") window.recipeforgeDatasets.close();
  if (previous === "settings") window.recipeforgeSettings?.close?.();
  const isRunView = page === "dashboard" || page === "validation";
  if (!isRunView && (previous === "dashboard" || previous === "validation"))
    window.recipeforgeConversationRecommendation.close();
  const inWorkspace = page !== "settings";
  if (!inWorkspace) {
    closeThreads();
    closeAgent(false);
    referencePicker.hidePopover();
  }
  for (const [id, { button }] of Object.entries(pages)) {
    byId(id).hidden = id !== page;
    button.setAttribute("aria-current", id === page ? "page" : "false");
  }
  byId("workspace").hidden = !inWorkspace;
  agentToggle.hidden = !inWorkspace;
  if (page === "datasets") window.recipeforgeDatasets.open();
  document.querySelector<HTMLAnchorElement>(".skip")!.href = "#" + page;
  if (page === "settings") {
    pages.settings.heading.focus({ preventScroll: true });
    window.recipeforgeSettings?.open();
  } else {
    if (isRunView) window.recipeforgeConversationRecommendation.open(page);
    if (previous) pages[page].heading.focus({ preventScroll: true });
  }
}
function navigate(page: Page) {
  if (currentPage !== page) {
    history.pushState(page === "settings" ? { recipeforgeSettings: true } : null, "", "#" + page);
    syncPage();
  } else pages[page].heading.focus({ preventScroll: true });
}
pages.work.button.onclick = () => navigate("work");
pages.dashboard.button.onclick = () => navigate("dashboard");
pages.validation.button.onclick = () => navigate("validation");
pages.datasets.button.onclick = () => navigate("datasets");
gear.onclick = () => {
  if (currentPage !== "settings") navigate("settings");
  else if (history.state?.recipeforgeSettings) history.back();
  else {
    history.replaceState(null, "", "#work");
    syncPage();
  }
};
window.addEventListener("popstate", syncPage);
window.addEventListener("hashchange", syncPage);
const launcher = byId("app-menu-button");
const appMenu = byId("app-menu");
const destinations = Array.from(appMenu.querySelectorAll<HTMLElement>('[role="menuitem"]'));
function setAppMenu(open: boolean, index = 0) {
  appMenu.hidden = !open;
  launcher.setAttribute("aria-expanded", String(open));
  if (open) destinations.at(index)?.focus();
}
launcher.onclick = () => setAppMenu(Boolean(appMenu.hidden));
launcher.onkeydown = (event) => {
  if (["ArrowDown", "ArrowUp"].includes(event.key)) {
    event.preventDefault();
    setAppMenu(true, event.key === "ArrowUp" ? -1 : 0);
  }
};
appMenu.onkeydown = (event) => {
  const index = destinations.findIndex((item) => item === document.activeElement);
  const next: Record<string, number | undefined> = {
    ArrowDown: (index + 1) % destinations.length,
    ArrowUp: (index + destinations.length - 1) % destinations.length,
    Home: 0,
    End: destinations.length - 1,
  };
  const destination = next[event.key];
  if (destination !== undefined) {
    event.preventDefault();
    destinations[destination]?.focus();
  } else if (["Escape", "Tab"].includes(event.key)) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
    }
    setAppMenu(false);
    launcher.focus();
  }
};
for (const event of ["pointerdown", "focusin"]) {
  document.addEventListener(event, (e) => {
    if (!(e.target instanceof Element)) return;
    if (!threads.hidden && !e.target.closest("#threads, #menu")) closeThreads();
    if (!appMenu.hidden && !launcher.parentElement?.contains(e.target)) setAppMenu(false);
  });
}
appMenu.onclick = (event) => {
  const selected = event.target instanceof Element && event.target.closest('[role="menuitem"]');
  if (!selected) return;
  setAppMenu(false);
  launcher.focus();
  navigate("work");
};
function showTestEvaluation() {
  closeAgent(false);
  navigate("work");
}

const shell = { openAgentForMessage, closeAgent, closeThreads, showTestEvaluation };
declare global {
  interface Window {
    recipeforgeShell: typeof shell;
  }
}
window.recipeforgeShell = shell;
document.addEventListener("DOMContentLoaded", syncPage, { once: true });
