import { byId } from "../shared/dom";

const workspace = byId("workspace");
const chatPanel = window.recipeforgeSidePanel.mount(byId("agent-panel"), {
  label: "대화 패널",
  foldId: "agent-fold",
  splitterId: "work-splitter",
  media: matchMedia("(min-width: 1100px)"),
  sizes: () => ({ initial: 360, min: 280, max: workspace.clientWidth - 360 }),
});
byId("agent-toggle").addEventListener("click", chatPanel.open);
