const assert = require("node:assert/strict");
const { test } = require("node:test");
const { chromium } = require("playwright");
const { startPreview } = require("./static-preview.cjs");

const scope = { scenario_id: "processed", scenario_version: "test-version" };
const prompt = "목표 합성 CD 41 nm의 공차를 nm 단위로 입력해 주세요.";
const questionId = "tolerance-41";
const surface = [
  {
    version: "1.0",
    createSurface: {
      surfaceId: questionId,
      catalogId: "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
    },
  },
  {
    version: "1.0",
    updateDataModel: { surfaceId: questionId, path: "/", value: { tolerance: "" } },
  },
  {
    version: "1.0",
    updateComponents: {
      surfaceId: questionId,
      components: [
        { id: "root", component: "Column", children: ["input", "submit"] },
        { id: "input", component: "TextField", label: prompt, variant: "number", value: { "@path": "/tolerance" } },
        { id: "submit_label", component: "Text", text: "공차 적용" },
        {
          id: "submit",
          component: "Button",
          child: "submit_label",
          action: {
            event: {
              name: "answer",
              context: { question_id: questionId, command: "submit", value: { "@path": "/tolerance" } },
            },
          },
        },
      ],
    },
  },
];

test("an incomplete CD request waits for tolerance and corrects a rejected input inline", async (t) => {
  const origin = await startPreview(t);
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1280, height: 850 } });
  const errors = [];
  const turns = [];
  let comparisonReads = 0;
  let saved = {
    conversation_id: "conv-test", state: "awaiting_input", title: "새 대화",
    revision: 0, messages: [], comparisons: [], reference_scope: scope,
  };
  let comparison;
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    const send = (json, status = 200) => route.fulfill({
      status,
      headers: { "Access-Control-Allow-Origin": origin },
      json,
    });

    if (pathname === "/api/settings/providers") {
      const provider = {
        provider_id: "local", type: "local", protocol: "openai_compatible",
        base_url: "http://127.0.0.1:9931/v1", auth_ref: null, enabled_models: ["test-model"],
      };
      return send({ providers: [provider], default_model: { provider_id: "local", model_id: "test-model" }, revision: 1 });
    }
    if (pathname === "/api/scenarios") return send({ items: [{ ...scope, reference_count: 2, test_count: 1 }] });
    if (pathname === "/api/recipes") return send({ items: [] });
    if (pathname === "/api/conversations") return send(saved);
    if (pathname === "/api/comparisons/cmp-test") {
      comparisonReads += 1;
      return send(comparison);
    }
    if (pathname === "/api/conversations/conv-test/messages") {
      const command = request.postDataJSON();
      turns.push(command);
      if (command.kind === "text") {
        saved = {
          ...saved, state: "awaiting_answer", revision: 1, question_id: questionId,
          question: { field: "tolerance", target: 41, tolerance: null }, message: prompt,
          messages: [{ role: "user", text: command.text }, { role: "assistant", text: prompt }],
          a2ui_messages: surface,
        };
        return send(saved);
      }
      if (Number(command.value) !== 0.2) {
        return send({ error: { code: "tolerance_invalid", field: "value", message: "유효한 공차를 입력하세요." } }, 422);
      }
      const table = {
        columns: [
          ...[1, 2, 3, 4].map(lot => ({ role: "history", lot, recipe_id: "test", recipe_version: "v1" })),
          { role: "prediction", method: "gp_bo", recipe_id: "train", recipe_version: "v1" },
        ],
        rows: [],
      };
      comparison = {
        comparison_id: "cmp-test", comparison_request_id: command.request_id, conversation_id: "conv-test",
        revision: 1, state: "evaluated", table, evaluation: table, test_recipe: { recipe_id: "test", recipe_version: "v1" },
      };
      saved = {
        ...saved, state: "ready", revision: 2, question_id: null, question: null, message: null,
        a2ui_messages: [], comparison_request_id: command.request_id,
        comparisons: [{ comparison_id: "cmp-test", comparison_request_id: command.request_id, state: "evaluated" }],
        messages: [
          ...saved.messages, { role: "user", text: "공차는 ±0.2 nm입니다." },
          { role: "assistant", text: "평가 완료", comparison_id: "cmp-test", comparison_request_id: command.request_id },
        ],
      };
      return send(saved);
    }
    return send({ error: { message: pathname } }, 404);
  });

  await page.goto(origin);
  await page.getByRole("textbox", { name: "에이전트에게 보낼 메시지" }).fill("목표 CD 41인 레시피 찾아줘");
  await page.getByRole("button", { name: "메시지 보내기", exact: true }).click();
  const submit = page.getByRole("button", { name: "공차 적용", exact: true });
  await submit.waitFor();
  assert.equal(comparisonReads, 0);

  const input = page.locator("#chat-log input.a2ui-textfield");
  await input.fill("99");
  await submit.click();
  await page.getByText("유효한 공차를 입력하세요.").waitFor();
  assert.equal(await input.getAttribute("aria-invalid"), "true");
  assert.equal(comparisonReads, 0);

  await input.fill("0.2");
  await submit.click();
  await page.waitForFunction(() => document.getElementById("sheet-status").textContent === "Test LOT 비교");
  assert.equal(comparisonReads, 1);
  assert.deepEqual(turns.map(command => command.kind), ["text", "answer", "answer"]);
  assert.deepEqual(turns.slice(1).map(command => command.expected_revision), [1, 1]);
  assert.equal(Number(turns.at(-1).value), 0.2);
  assert.deepEqual(errors, []);
});


test("a restored retry does not display an older receipt as the current conversation", async (t) => {
  const origin = await startPreview(t);
  const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1280, height: 850 } });
  const requestBody = { kind: "text", text: "첫 질문", attachments: [], expected_revision: 0, request_id: "first" };
  const initial = {
    conversation_id: "conv-retry", title: "첫 질문", state: "awaiting_input",
    revision: 0, messages: [], comparisons: [], reference_scope: scope,
  };
  const original = {
    ...initial, state: "ready", revision: 1,
    messages: [{ role: "user", text: "첫 질문" }, { role: "assistant", text: "첫 응답" }],
  };
  const current = {
    ...original, revision: 2,
    messages: [...original.messages, { role: "user", text: "다음 질문" }, { role: "assistant", text: "최신 응답" }],
  };
  let replayed = false;
  await page.addInitScript(body => {
    sessionStorage.setItem("recipeforge.conversation", "conv-retry");
    sessionStorage.setItem("recipeforge.pending.conv-retry", JSON.stringify(body));
  }, requestBody);
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    const send = json => route.fulfill({ headers: { "Access-Control-Allow-Origin": origin }, json });
    if (pathname === "/api/settings/providers") return send({ providers: [], default_model: null, revision: 0 });
    if (pathname === "/api/scenarios") return send({ items: [{ ...scope, reference_count: 1, test_count: 1 }] });
    if (pathname === "/api/recipes") return send({ items: [] });
    if (pathname === "/api/conversations/conv-retry") return send(replayed ? current : initial);
    if (pathname === "/api/conversations/conv-retry/messages") {
      assert.deepEqual(request.postDataJSON(), requestBody);
      replayed = true;
      return send(original);
    }
    return route.abort();
  });

  await page.goto(origin);
  await page.getByRole("button", { name: "다시 시도", exact: true }).click();
  await page.locator("#chat-log").getByText("최신 응답", { exact: true }).waitFor();
  assert.equal(await page.locator("#chat-log .agent-message").count(), 2);
});
