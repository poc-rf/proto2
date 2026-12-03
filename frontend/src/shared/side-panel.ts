interface PanelSizes {
  initial: number;
  min: number;
  max: number;
  rail?: number;
}
interface PanelOptions {
  label: string;
  foldId: string;
  splitterId: string;
  sizes(): PanelSizes;
  media?: MediaQueryList;
}
interface DragState {
  id: number;
  x: number;
  width: number;
  previousWidth?: number;
  folded: boolean;
}

function mountSidePanel(panel: HTMLElement, { label, foldId, splitterId, sizes, media }: PanelOptions) {
  const parent = panel.parentElement;
  if (!parent) throw new Error("A side panel requires a grid container");
  const host = parent;
  const side = panel.dataset.side;
  const sign = side === "left" ? 1 : -1;
  const header = panel.querySelector<HTMLElement>(".side-panel-header");
  if (!header) throw new Error("Missing side panel header");
  const button = document.createElement("button");
  button.id = foldId;
  button.type = "button";
  button.className = "icon-button panel-fold";
  button.setAttribute("aria-controls", panel.id);
  const chevron = document.createElement("span");
  chevron.className = "chevron";
  chevron.setAttribute("aria-hidden", "true");
  const tip = document.createElement("span");
  tip.className = "tip";
  tip.setAttribute("aria-hidden", "true");
  button.append(chevron, tip);
  if (side === "left") header.append(button);
  else header.prepend(button);

  const splitter = document.createElement("div");
  splitter.id = splitterId;
  splitter.className = "panel-splitter";
  splitter.dataset.side = side;
  splitter.setAttribute("role", "separator");
  splitter.setAttribute("aria-orientation", "vertical");
  splitter.setAttribute("aria-label", label + " 너비");
  splitter.setAttribute("aria-controls", panel.id);
  splitter.setAttribute("aria-valuemin", "0");
  splitter.tabIndex = 0;
  panel.after(splitter);

  let preferredWidth: number | undefined;
  let folded = false;
  let drag: DragState | null = null;

  function render(animate = false) {
    const enabled = !media || media.matches;
    button.hidden = splitter.hidden = !enabled;
    host.classList.toggle("side-panel-motion", enabled && animate);
    if (!enabled) {
      panel.removeAttribute("data-folded");
      return;
    }
    if (host.hidden || panel.hidden) return;
    const { initial, min, max, rail = 36 } = sizes();
    const closed = folded || max < min;
    const width = closed ? rail : Math.min(max, Math.max(min, preferredWidth ?? initial));
    const moveFocus = closed && !panel.hasAttribute("data-folded") && panel.contains(document.activeElement);
    host.style.setProperty("--side-panel-width", width + "px");
    panel.toggleAttribute("data-folded", closed);
    const description = label + (closed ? " 펼치기" : " 접기");
    button.setAttribute("aria-label", description);
    button.setAttribute("aria-expanded", String(!closed));
    tip.textContent = description;
    splitter.style.gridArea = getComputedStyle(panel).gridArea;
    splitter.setAttribute("aria-valuemax", String(Math.max(0, max)));
    splitter.setAttribute("aria-valuenow", String(closed ? 0 : width));
    splitter.setAttribute("aria-valuetext", closed ? "접힘" : width + "픽셀");
    if (moveFocus) button.focus({ preventScroll: true });
  }
  function resize(width: number, previousWidth?: number) {
    const { min, max } = sizes();
    folded = width < min;
    // A snap restores the pre-gesture width. Compact fixed-width rails keep the desktop preference.
    if (folded) preferredWidth = previousWidth;
    else if (max > min) preferredWidth = Math.min(max, width);
    render();
  }
  function toggle() {
    folded = !panel.hasAttribute("data-folded");
    render(true);
  }
  button.onclick = () => {
    toggle();
    button.focus({ preventScroll: true });
  };
  splitter.onkeydown = (event) => {
    const { min, max } = sizes();
    const current = panel.getBoundingClientRect().width;
    const step = event.shiftKey ? 80 : 24;
    switch (event.key) {
      case "Enter":
        toggle();
        break;
      case "Home":
        folded = true;
        render(true);
        break;
      case "End":
        resize(max, preferredWidth);
        break;
      case "ArrowRight":
      case "ArrowLeft": {
        const delta = (event.key === "ArrowRight" ? step : -step) * sign;
        resize(panel.hasAttribute("data-folded") && delta > 0 ? min : current + delta, preferredWidth);
        break;
      }
      default:
        return;
    }
    event.preventDefault();
  };
  splitter.onpointerdown = (event) => {
    if (drag || !event.isPrimary || event.button !== 0) return;
    event.preventDefault();
    splitter.focus({ preventScroll: true });
    host.classList.remove("side-panel-motion");
    drag = {
      id: event.pointerId,
      x: event.clientX,
      width: panel.getBoundingClientRect().width,
      previousWidth: preferredWidth,
      folded,
    };
    splitter.setPointerCapture(event.pointerId);
    host.classList.add("panel-dragging");
  };
  splitter.onpointermove = (event) => {
    if (drag?.id === event.pointerId)
      resize(drag.width + (event.clientX - drag.x) * sign, drag.previousWidth);
  };
  function endDrag(event: PointerEvent | null, canceled = false) {
    if (!drag || (event && drag.id !== event.pointerId)) return;
    const saved = drag;
    drag = null;
    if (canceled) {
      preferredWidth = saved.previousWidth;
      folded = saved.folded;
      render();
    }
    if (splitter.hasPointerCapture(saved.id)) splitter.releasePointerCapture(saved.id);
    host.classList.remove("panel-dragging");
  }
  splitter.onpointerup = (event) => endDrag(event);
  splitter.onpointercancel = splitter.onlostpointercapture = (event) => endDrag(event, true);
  function refresh() {
    if (host.hidden || panel.hidden || (media && !media.matches)) endDrag(null, true);
    render();
  }
  media?.addEventListener("change", refresh);
  new ResizeObserver(refresh).observe(host);
  new MutationObserver(refresh).observe(panel, { attributes: true, attributeFilter: ["hidden"] });
  refresh();
  return {
    refresh,
    open() {
      folded = false;
      render();
    },
  };
}

declare global {
  interface Window {
    recipeforgeSidePanel: { mount: typeof mountSidePanel };
  }
}
window.recipeforgeSidePanel = { mount: mountSidePanel };
