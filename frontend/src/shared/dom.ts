import type { PageElements } from "./page-elements";

export function byId<K extends keyof PageElements>(id: K): HTMLElementTagNameMap[PageElements[K]];
export function byId<T extends HTMLElement = HTMLElement>(id: string): T;
export function byId(id: string): HTMLElement {
  const element = document.getElementById(id);
  if (!element) throw new Error("화면에 필요한 요소가 없습니다: " + id);
  return element;
}

export function node<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text?: string | number | null,
  className?: string,
): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  if (text != null) element.textContent = String(text);
  if (className) element.className = className;
  return element;
}
