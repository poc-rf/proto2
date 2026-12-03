import { byId } from "../shared/dom";
import type { SurfaceMessage } from "../a2ui-runtime";

interface GalleryEntry {
  name: string;
  label: string;
  category: string;
  variants: {
    name: string;
    label: string;
    messages: SurfaceMessage[];
    transitions?: Record<string, string>;
  }[];
}

(() => {
  "use strict";

  const search = byId("filter");
  const groups = byId("groups");
  const navigation = byId("categories");
  const notice = byId("notice");
  const categories = new Map(
    Object.entries({
      input: "입력과 선택",
      action: "동작",
      data: "데이터 표시",
      feedback: "상태와 피드백",
      navigation: "탐색",
      recipe: "레시피",
      layout: "레이아웃",
      content: "콘텐츠",
      media: "미디어",
    }),
  );
  const items: { entry: GalleryEntry; key: string; card: HTMLElement; mount(): void }[] = [];
  const sections = new Map<string, HTMLElement>();
  const links = new Map<string, HTMLAnchorElement>();
  const dispose: (() => void)[] = [];
  let category = "";
  function paramUrl(key: string) {
    const url = new URL(location.href);
    if (key) url.searchParams.set("category", key);
    else url.searchParams.delete("category");
    if (search.value.trim()) url.searchParams.set("q", search.value.trim());
    else url.searchParams.delete("q");
    return url;
  }
  function filter() {
    const term = search.value.trim().toLocaleLowerCase();
    let count = 0;
    for (const item of items) {
      item.card.hidden = Boolean((category && item.entry.category !== category) || !item.key.includes(term));
      if (!item.card.hidden) {
        item.mount();
        count++;
      }
    }
    for (const section of sections.values()) {
      section.hidden = !section.querySelector(".sample:not([hidden])");
      const heading = section.querySelector("h2");
      if (heading) heading.hidden = Boolean(category);
    }
    for (const [key, link] of links) {
      link.href = paramUrl(key).href;
      if (key === category) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    byId("heading").textContent = categories.get(category) || "전체 컴포넌트";
    byId("count").value = String(count);
    notice.textContent = count ? "" : "검색 결과가 없습니다.";
    notice.hidden = count > 0;
  }
  function navigate() {
    const params = new URLSearchParams(location.search);
    const requested = params.get("category") ?? "";
    category = sections.has(requested) ? requested : "";
    search.value = params.get("q") || "";
    filter();
  }
  function categoryLink(key: string, label: string, count: number) {
    const link = document.createElement("a");
    const number = document.createElement("span");
    number.textContent = String(count);
    link.append(label, number);
    link.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
      event.preventDefault();
      history.pushState(null, "", link.href);
      navigate();
      window.scrollTo(0, 0);
    });
    links.set(key, link);
    navigation.append(link);
  }
  function showValue(value: unknown): string {
    if (Array.isArray(value)) return value.map(showValue).join(", ");
    if (value && typeof value === "object") return JSON.stringify(value);
    return String(value ?? "");
  }
  function addCard(entry: GalleryEntry, section: HTMLElement) {
    const card = byId("component-card").content.firstElementChild?.cloneNode(true);
    if (!(card instanceof HTMLElement)) throw new Error("갤러리 카드 템플릿을 확인하세요.");
    const heading = card.querySelector("h3");
    const code = card.querySelector("code");
    const select = card.querySelector("select");
    const host = card.querySelector<HTMLElement>(".a2ui-surface");
    const output = card.querySelector("output");
    if (!heading || !code || !select || !host || !output)
      throw new Error("갤러리 카드 표시 영역을 확인하세요.");
    card.dataset.name = entry.name;
    heading.textContent = entry.label;
    code.textContent = entry.name;
    select.setAttribute("aria-label", entry.label + " 표현");
    for (const style of entry.variants) select.add(new Option(style.label, style.name));
    select.hidden = entry.variants.length < 2;
    if (entry.category === "recipe") host.classList.add("a2ui-reference");
    let unmount: (() => void) | undefined;
    const mount = () => {
      unmount?.();
      unmount = undefined;
      output.textContent = "";
      const variant = entry.variants[select.selectedIndex];
      try {
        unmount = window.recipeforgeA2ui.mountSurface(host, variant.messages, (event) => {
          const next = event.command && variant.transitions?.[event.command];
          if (next && entry.variants.some((item) => item.name === next)) {
            select.value = next;
            mount();
            requestAnimationFrame(() =>
              host.querySelector<HTMLButtonElement>(".a2ui-button:not(:disabled)")?.focus(),
            );
            return;
          }
          if (host.querySelector('input[type="password"]')) {
            output.textContent = "입력을 확인했습니다.";
            return;
          }
          const detail = Object.entries(event)
            .filter(([key]) => key !== "question_id")
            .map(([key, value]) =>
              key === "value" || key === "command" ? showValue(value) : key + " = " + showValue(value),
            )
            .filter(Boolean)
            .join(" · ");
          output.textContent = detail ? "실행 결과 · " + detail : "실행 완료";
        });
      } catch {
        output.textContent = "이 표현을 불러오지 못했습니다.";
      }
    };
    select.addEventListener("change", mount);
    section.append(card);
    const key = [
      entry.name,
      entry.label,
      categories.get(entry.category),
      ...entry.variants.map((v) => v.label),
    ]
      .join(" ")
      .toLocaleLowerCase();
    items.push({
      entry,
      key,
      card,
      mount: () => {
        if (!unmount) mount();
      },
    });
    dispose.push(() => unmount?.());
  }
  async function load() {
    const runtime = window.recipeforgeRuntime;
    const catalog = runtime.connected ? "/api/ui-library" : "/components/catalog.json";
    const { items: entries } = await runtime.request<{ items: GalleryEntry[] }>(catalog);
    categoryLink("", "전체", entries.length);
    for (const entry of entries)
      if (!categories.has(entry.category)) categories.set(entry.category, entry.category);
    for (const [key, label] of categories) {
      const matches = entries.filter((entry) => entry.category === key);
      if (!matches.length) continue;
      categoryLink(key, label, matches.length);
      const section = document.createElement("section");
      section.className = "group";
      const heading = document.createElement("h2");
      heading.textContent = label;
      const list = document.createElement("div");
      list.className = "samples";
      section.append(heading, list);
      groups.append(section);
      sections.set(key, section);
      for (const entry of matches) addCard(entry, list);
    }
    navigate();
  }
  search.addEventListener("input", () => {
    history.replaceState(null, "", paramUrl(category));
    filter();
  });
  window.addEventListener("popstate", navigate);
  window.addEventListener("pagehide", (event) => {
    if (!event.persisted) dispose.forEach((stop) => stop());
  });
  load().catch(() => {
    notice.textContent = "컴포넌트를 불러오지 못했습니다. 페이지를 새로고침해 주세요.";
  });
})();
