import { copyFile, cp, mkdir, readFile, readdir, realpath, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import { parse, type DefaultTreeAdapterTypes } from "parse5";

const root = path.dirname(fileURLToPath(import.meta.url));
const assets = path.join(root, "public");
const output = path.join(root, "dist");
// HTML declares the entry scripts and the element IDs consumed by application code.
const pages = ["index.html", "components/index.html"].map((page) =>
  path.join(assets, page),
);
const ids = new Map<string, string>();
const entries = new Map<string, string>();
for (const page of pages) {
  const tree = parse(await readFile(page, "utf8"));
  function inspect(node: DefaultTreeAdapterTypes.Node) {
    if ("tagName" in node && node.namespaceURI === "http://www.w3.org/1999/xhtml") {
      const attribute = (name: string) => node.attrs.find((attr) => attr.name === name)?.value;
      const id = attribute("id");
      if (id) {
        if (ids.has(id) && ids.get(id) !== node.tagName) throw new Error("Conflicting element ID: " + id);
        ids.set(id, node.tagName);
      }
      if (node.tagName === "script") {
        const src = attribute("src");
        if (!src) throw new Error("Expected a local compiled script in " + page);
        const file = src.startsWith("/") ? path.join(assets, src) : path.resolve(path.dirname(page), src);
        const relative = path.relative(assets, file).split(path.sep).join("/");
        if (relative.startsWith("..") || !relative.endsWith(".js")) throw new Error("Invalid asset: " + src);
        const name = relative.slice(0, -3);
        entries.set(name, "src/" + name + ".ts");
      }
    }
    if ("childNodes" in node) node.childNodes.forEach(inspect);
  }
  inspect(tree);
}
const typeFile = path.join(root, "src/shared/page-elements.d.ts");
const elementTypes = [
  "// Generated from the page templates by build.mts.",
  "export interface PageElements {",
  ...[...ids.keys()].sort().map((id) => '  "' + id + '": "' + ids.get(id) + '";'),
  "}",
  "",
].join("\n");
if (process.argv.includes("--check-types")) {
  if ((await readFile(typeFile, "utf8")) !== elementTypes) {
    throw new Error("DOM types are stale. Run pnpm generate:types.");
  }
  process.exit(0);
}
if (process.argv.includes("--generate-types")) {
  await writeFile(typeFile, elementTypes);
  process.exit(0);
}

const apiOrigin = new URL(process.env.PROTO2_API_ORIGIN ?? "http://127.0.0.1:4187");
if (!["http:", "https:"].includes(apiOrigin.protocol) ||
    apiOrigin.href !== apiOrigin.origin + "/") {
  throw new Error("PROTO2_API_ORIGIN must be an HTTP(S) origin without a path, query, or credentials.");
}
await rm(output, { recursive: true, force: true });
await cp(assets, output, { recursive: true });
await mkdir(path.join(output, "workspace"), { recursive: true });
await copyFile(path.join(output, "index.html"), path.join(output, "workspace/index.html"));
await copyFile(path.join(output, "index.html"), path.join(output, "prototype.html"));
await mkdir(path.join(output, "licenses"), { recursive: true });
// Publish the exact schema implemented by the offline renderer alongside the bundle.
const sdk = path.dirname(fileURLToPath(import.meta.resolve("@a2ui/web_core/v1_0")));
const catalogDir = path.join(output, "a2ui");
await mkdir(catalogDir, { recursive: true });
await copyFile(path.join(sdk, "schemas/catalogs/basic/catalog.json"), path.join(catalogDir, "catalog.json"));
await copyFile(path.join(sdk, "schemas/common_types.json"), path.join(catalogDir, "common_types.json"));
entries.delete("a2ui-runtime");
const banner = "// Generated from frontend/src by esbuild.";
await build({
  absWorkingDir: root,
  entryPoints: Object.fromEntries(entries),
  define: { RECIPEFORGE_API_ORIGIN: JSON.stringify(apiOrigin.origin) },
  bundle: true,
  format: "iife",
  target: "es2022",
  charset: "utf8",
  outdir: output,
  legalComments: "none",
  banner: { js: banner },
});
const result = await build({
  absWorkingDir: root,
  entryPoints: ["src/a2ui-runtime.ts"],
  bundle: true,
  minify: true,
  format: "iife",
  globalName: "recipeforgeA2ui",
  target: "es2022",
  legalComments: "none",
  metafile: true,
  outfile: path.join(output, "a2ui-runtime.js"),
  banner: { js: banner + "\n/* Third-party licenses: licenses/a2ui-runtime.txt */" },
});

const licenses = new Map<string, string>();
for (const input of Object.keys(result.metafile.inputs)) {
  if (!input.includes("node_modules/")) continue;
  let dir = path.dirname(await realpath(path.resolve(root, input)));
  while (!dir.endsWith("node_modules")) {
    const files = await readdir(dir);
    if (files.includes("package.json")) {
      const pkg = JSON.parse(await readFile(path.join(dir, "package.json"), "utf8"));
      if (pkg.name && pkg.version) {
        const key = pkg.name + "@" + pkg.version;
        if (!licenses.has(key)) {
          const notices = files
            .filter((name) => /^(LICENSE|LICENCE|COPYING|NOTICE)([-.].*)?$/i.test(name))
            .sort();
          if (!notices.length && !pkg.license) throw new Error("Missing license for " + key);
          const text = await Promise.all(notices.map((name) => readFile(path.join(dir, name), "utf8")));
          licenses.set(key, [key + " (" + pkg.license + ")", ...text].join("\n"));
        }
        break;
      }
    }
    dir = path.dirname(dir);
  }
}
await writeFile(
  path.join(output, "licenses/a2ui-runtime.txt"),
  [...licenses.keys()]
    .sort()
    .map((key) => licenses.get(key))
    .join("\n\n"),
);
