const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { resolve } = require("node:path");
const { test } = require("node:test");
const { chromium } = require("playwright");

test("the static preview preserves the workspace flow and gallery without an API", async (t) => {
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

  await page.goto(base + "/prototype.html#work");
  await page.waitForURL("**/index.html#work");
  assert.equal(await page.locator("#runtime-label").innerText(), "예시 데이터");
  await page.getByRole("button", { name: "후보 보기" }).click();
  await page.locator("#comparison-surfaces").getByRole("button", { name: "추천안 생성" }).click();
  await page.locator("#comparison-surfaces").getByRole("button", { name: "추천 확정" }).click();
  assert.deepEqual(await page.locator("#values tr").first().locator("td").allTextContents(), [
    "41",
    "42",
    "44",
    "43",
    "42",
  ]);
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 800 });
    const heights = await page.evaluate(() => {
      const body = document.querySelector("#values tr");
      const summary = document.querySelector("#sheet-totals tr");
      return [body.getBoundingClientRect().height, summary.getBoundingClientRect().height];
    });
    assert.deepEqual(heights, width === 390 ? [40, 40] : [32, 32]);
  }
  await page.setViewportSize({ width: 1440, height: 800 });
  await page.getByRole("button", { name: "모델 설정", exact: true }).click();
  assert.equal(await page.getByRole("heading", { name: "모델 서버" }).isVisible(), true);
  assert.equal(await page.getByRole("heading", { name: "모델 선택" }).isVisible(), true);
  assert.equal(await page.getByLabel("API 주소").inputValue(), "http://127.0.0.1:9931/v1");
  assert.equal(await page.getByLabel("기본 모델", { exact: true }).inputValue(), "demo-chat");
  await page.getByLabel("기본 모델", { exact: true }).selectOption("demo-small");
  assert.equal(await page.getByRole("status").getByText("이 탭에 자동 적용됨").isVisible(), true);
  assert.equal(await page.getByRole("tablist", { name: "설정 메뉴" }).count(), 0);

  await page.setViewportSize({ width: 390, height: 800 });
  await page.getByRole("button", { name: "레시피 평가표", exact: true }).click();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);

  await page.goto(base + "/components/");
  await page.waitForFunction(() => document.getElementById("count")?.value === "32");
  await page.getByRole("searchbox").fill("Field");
  assert.ok(await page.locator("#count").evaluate((el) => Number(el.value) < 32));
  assert.deepEqual(errors, []);
});
