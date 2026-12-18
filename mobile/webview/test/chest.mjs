import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright-core";
import { html } from "../bundle.ts";
import { Session, opening, allowNavigation } from "../session.ts";

const problem = {
  version: 1,
  attempt: "a7",
  component: "chestChoice",
  clue: "海賊の宝は星の印の箱にある。どちらかな？",
  choices: [
    { id: "left", icon: "moon" },
    { id: "right", icon: "star" },
  ],
};
const attempt = problem.attempt;
const move = { attempt, operation: "a".repeat(32), choice: "left" };
const choose = { type: "choose", ...move };
const ready = { type: "ready", attempt };
const close = { type: "close", attempt };
const boot = { type: "boot" };
const receive = (s, event, url = "about:blank") => s.receive(url, JSON.stringify(event));

test("配布データと遷移先を限定する", () => {
  for (const patch of [
    { version: true },
    { version: 2 },
    { answer: "left" },
    { component: "script" },
    { attempt: "a\n" },
    { attempt: "a".repeat(65) },
    { clue: "</script>" },
    { choices: [...problem.choices].reverse() },
    { choices: [null, null] },
    { choices: [problem.choices[0], { id: "right", icon: "moon" }] },
    { choices: [problem.choices[0], { ...problem.choices[1], key: "x" }] },
    { choices: Object.assign([...problem.choices], { toJSON: () => ["secret"] }) },
  ])
    assert.equal(opening({ ...problem, ...patch }, "pair"), null);
  for (const mode of [null, ["flip"], "Pair", {}]) assert.equal(opening(problem, mode), null);
  for (const url of ["file:///x", "https://x", "tel:1", "intent:x", "about:blank#x", "data:,1"])
    assert.equal(allowNavigation(url), false);
});

test("古い試行、順序違い、余分な項目、再送を拒否する", () => {
  const s = new Session(opening(problem, "pair"));
  assert.equal(receive(s, ready), null);
  assert.equal(receive(s, boot, "https://x"), null);
  assert.equal(receive(s, boot).type, "boot");
  assert.equal(receive(s, boot), null);
  assert.equal(receive(s, choose), null);
  assert.equal(receive(s, { ...ready, attempt: "old" }), null);
  assert.deepEqual(receive(s, ready), ready);
  for (const bad of [
    ready,
    null,
    [],
    { ...close, attempt: "old" },
    { ...close, operation: "x" },
    { ...choose, choice: "x" },
    { ...choose, operation: "a" },
    { ...choose, key: 1 },
    { ...choose, attempt: "old" },
  ])
    assert.equal(receive(s, bad), null);
  for (const raw of ["{", "x".repeat(2048), '{"type":"close","attempt":"old","attempt":"a7"}'])
    assert.equal(s.receive("about:blank", raw), null);
  assert.deepEqual(receive(s, choose), choose);
  assert.equal(receive(s, choose), null);
  for (const patch of [
    { attempt: "old" },
    { operation: "b".repeat(32) },
    { choice: "right" },
    { correct: 1 },
    { score: 0 },
  ])
    assert.equal(s.result({ ...move, correct: false, ...patch }), null);
  assert.deepEqual(receive(s, close), close);
  assert.equal(receive(s, close), null);
  assert.equal(s.result({ ...move, correct: false }), null);
});

for (const mode of ["pair", "flip"])
  test(mode + " 同梱HTMLを開いて判定し閉じる", async (t) => {
    const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const requests = [];
    await page.route("**/*", (route) => {
      requests.push(route.request().url());
      return route.abort();
    });
    await page.evaluate(() => {
      window.queue = [];
      window.ReactNativeWebView = { postMessage: (data) => queue.push(data) };
      window.blocked = [];
    });
    await page.setContent(html);
    await page.evaluate(() =>
      addEventListener("securitypolicyviolation", (e) => blocked.push(e.effectiveDirective)),
    );
    const s = new Session(opening(problem, mode));
    async function next() {
      await page.waitForFunction(() => queue.length, null, { timeout: 2500 });
      return s.receive(page.url(), await page.evaluate(() => queue.shift()));
    }
    const send = (data) =>
      page.evaluate(
        ({ data, mode }) => {
          (mode === "pair" ? document : window).dispatchEvent(new MessageEvent("message", { data }));
        },
        { data, mode },
      );
    assert.deepEqual(await next(), boot);
    assert.equal(await page.locator("main").isVisible(), false);
    await send(s.start);
    assert.deepEqual(await next(), ready);
    if (mode === "flip") {
      await page.click("#next");
      await page.click("#confirm");
    } else await page.click("#boxes button:first-child");
    const { type, ...selection } = await next();
    assert.equal(type, "choose");
    assert.equal(selection.choice, mode === "pair" ? "left" : "right");
    const result = { ...selection, correct: mode === "flip" };
    await send(JSON.stringify({ ...result, operation: "old" }));
    assert.match(await page.innerText("[role=status]"), /開けています/);
    await send(s.result(result));
    assert.equal(s.result(result), null);
    assert.deepEqual(await next(), { type: "applied", ...selection });
    assert.match(await page.innerText("[role=status]"), result.correct ? /^正解/ : /^不正解/);
    assert.deepEqual(await page.evaluate(() => blocked), []);
    assert.equal(
      await page.evaluate(
        () =>
          !!(
            window.open ||
            navigator.mediaDevices ||
            navigator.geolocation ||
            window.indexedDB ||
            window.localStorage
          ),
      ),
      false,
    );
    await page.evaluate(async () => {
      await fetch("https://outside.invalid").catch(() => {});
      new Image().src = "https://outside.invalid/image";
      const script = document.createElement("script");
      script.textContent = "window.leaked=true";
      document.body.append(script);
    });
    await page.waitForFunction(() => blocked.length >= 3, null, { timeout: 2000 });
    assert.deepEqual(await page.evaluate(() => blocked.sort()), [
      "connect-src",
      "img-src",
      "script-src-elem",
    ]);
    assert.equal(await page.evaluate(() => window.leaked), undefined);
    assert.deepEqual(requests, []);
    await page.click("#close");
    assert.deepEqual(await next(), close);
  });
