// Basic Catalog controls use light DOM. Preserve their local state while navigating tabs and modals.
const focusable =
  'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]';

export function attachSurfaceNavigation(host: HTMLElement): () => void {
  let dialog: HTMLElement | null = null;
  let opener: HTMLElement | null = null;

  function containFocus(event: FocusEvent) {
    if (dialog && event.target instanceof Node && !dialog.contains(event.target)) {
      dialog.querySelector<HTMLButtonElement>(".a2ui-modal-close")?.focus();
    }
  }

  function synchronize() {
    for (const tab of host.querySelectorAll<HTMLElement>(".a2ui-tab-button")) {
      tab.tabIndex = tab.getAttribute("aria-selected") === "true" ? 0 : -1;
    }
    for (const panel of host.querySelectorAll<HTMLElement>(".a2ui-tab-content")) panel.tabIndex = 0;
    for (const trigger of host.querySelectorAll<HTMLElement>(".a2ui-modal-trigger")) {
      const control = trigger.querySelector<HTMLElement>(focusable);
      if (control) {
        if (document.activeElement === trigger) control.focus();
        trigger.removeAttribute("role");
        trigger.removeAttribute("tabindex");
        trigger.removeAttribute("aria-haspopup");
      } else {
        trigger.tabIndex = 0;
        trigger.setAttribute("role", "button");
      }
      (control || trigger).setAttribute("aria-haspopup", "dialog");
    }
    const open = Array.from(host.querySelectorAll<HTMLElement>(".a2ui-modal-content")).at(-1) || null;
    if (open === dialog) return;
    const restore = dialog && !host.contains(dialog) && opener?.isConnected ? opener : null;
    dialog = open;
    if (open) {
      const trigger = open
        .closest(".a2ui-modal-wrapper")
        ?.querySelector<HTMLElement>(":scope > .a2ui-modal-trigger");
      opener = trigger?.querySelector<HTMLElement>(focusable) ?? trigger ?? null;
      const close = open.querySelector<HTMLButtonElement>(".a2ui-modal-close");
      close?.setAttribute("aria-label", "닫기");
      (restore && open.contains(restore) ? restore : close)?.focus();
      document.addEventListener("focusin", containFocus);
    } else {
      document.removeEventListener("focusin", containFocus);
      restore?.focus();
      opener = null;
    }
  }

  function keydown(event: KeyboardEvent) {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
    if (dialog && event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      dialog.querySelector<HTMLButtonElement>(".a2ui-modal-close")?.click();
      return;
    }
    if (dialog && event.key === "Tab") {
      const controls = Array.from(dialog.querySelectorAll<HTMLElement>(focusable)).filter(
        (el) => el.tabIndex >= 0 && el.getClientRects().length,
      );
      if (controls.length && document.activeElement === (event.shiftKey ? controls[0] : controls.at(-1))) {
        event.preventDefault();
        (event.shiftKey ? controls.at(-1) : controls[0])?.focus();
      }
      return;
    }
    if (!(event.target instanceof HTMLElement)) return;
    if (event.target.matches('.a2ui-modal-trigger[role="button"]') && ["Enter", " "].includes(event.key)) {
      event.preventDefault();
      event.target.click();
      return;
    }
    const tab = event.target.closest<HTMLElement>(".a2ui-tab-button");
    if (!tab?.parentElement || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const tabs = [...tab.parentElement.querySelectorAll<HTMLElement>(".a2ui-tab-button")];
    const offset = event.key === "ArrowLeft" ? -1 : 1;
    const index =
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? tabs.length - 1
          : (tabs.indexOf(tab) + offset + tabs.length) % tabs.length;
    event.preventDefault();
    tabs[index].focus();
    tabs[index].click();
  }

  const observer = new MutationObserver(synchronize);
  observer.observe(host, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["aria-selected"],
  });
  host.addEventListener("keydown", keydown);
  synchronize();
  return () => {
    observer.disconnect();
    host.removeEventListener("keydown", keydown);
    document.removeEventListener("focusin", containFocus);
  };
}
