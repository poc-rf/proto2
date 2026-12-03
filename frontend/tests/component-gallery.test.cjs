const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { resolve } = require("node:path");
const { test } = require("node:test");
const { chromium } = require("playwright");

test("the component gallery loads and filters without an API", async (t) => {
  const server = spawn(
    "python3",
    ["-u", "-m", "http.server", "0", "--bind", "127.0.0.1", "--directory", resolve(__dirname, "../dist")],
    { stdio: ["ignore", "pipe", "ignore"] },
  );
  t.after(() => server.kill());
  const port = await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.once("exit", (code) => reject(new Error("Static preview stopped: " + code)));
    server.stdout.once("data", (chunk) => {
      const port = /port (\d+)/.exec(chunk.toString())?.[1];
      if (port) resolve(port);
      else reject(new Error(chunk.toString()));
    });
  });
  const base = `http://127.0.0.1:${port}`;
  const browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
  });
  t.after(() => browser.close());

  const errors = [];
  const page = await browser.newPage({ viewport: { width: 1440, height: 800 } });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    const pathname = new URL(response.url()).pathname;
    if (response.status() >= 400 && pathname !== "/favicon.ico") {
      errors.push(response.status() + " " + pathname);
    }
  });
  await page.route("**/api/**", (route) => {
    errors.push("Unexpected API request: " + route.request().url());
    return route.abort();
  });

  await page.goto(base + "/components/");
  await page.waitForFunction(() => document.getElementById("count")?.value === "32");
  await page.getByRole("searchbox").fill("Field");
  assert.ok(await page.locator("#count").evaluate((el) => Number(el.value) < 32));
  assert.deepEqual(errors, []);
});
