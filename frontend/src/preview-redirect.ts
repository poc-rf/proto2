import { byId } from "./shared/dom";

const entry = new URL(byId("app").href);
entry.search = location.search;
entry.hash = location.hash;
location.replace(entry.href);
