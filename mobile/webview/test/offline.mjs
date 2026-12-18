import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright-core";
import { html } from "../bundle.ts";

test("単一 HTML で起動し、不可視のまま準備完了を通知しない", async (t) => {
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.context().setOffline(true);
  await page.evaluate(() => {
    window.events = [];
    window.ReactNativeWebView = { postMessage: (data) => events.push(JSON.parse(data)) };
  });
  await page.setContent(html);
  assert.deepEqual(await page.evaluate(() => events), [{ type: "boot" }]);
  await page.evaluate(() => {
    document.body.hidden = true;
    window.dispatchEvent(
      new MessageEvent("message", {
        data: JSON.stringify({
          mode: "pair",
          problem: {
            version: 1,
            attempt: "a",
            component: "chestChoice",
            clue: "海賊の宝は月の印の箱にある。どちらかな？",
            choices: [
              { id: "left", icon: "moon" },
              { id: "right", icon: "star" },
            ],
          },
        }),
      }),
    );
  });
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))),
  );
  assert.deepEqual(await page.evaluate(() => events), [{ type: "boot" }, { type: "failure" }]);
});

test("不正な問題では開かず、判定待ちでも終了できる", async (t) => {
  const browser = await chromium.launch({ executablePath: process.env.BUILDIA_CHROMIUM });
  t.after(() => browser.close());
  const problem = {
    version: 1,
    attempt: "a",
    component: "chestChoice",
    clue: "海賊の宝は月の印の箱にある。どちらかな？",
    choices: [
      { id: "left", icon: "star" },
      { id: "right", icon: "moon" },
    ],
  };
  for (const bad of [true, false]) {
    const page = await browser.newPage();
    await page.evaluate(() => {
      window.events = [];
      window.ReactNativeWebView = { postMessage: (data) => events.push(JSON.parse(data)) };
    });
    await page.setContent(html);
    await page.evaluate(
      (problem) => {
        window.dispatchEvent(
          new MessageEvent("message", { data: JSON.stringify({ problem, mode: "pair" }) }),
        );
      },
      bad ? { ...problem, key: "forbidden" } : problem,
    );
    await page.waitForFunction(() => events.length === 2, null, { timeout: 2500 });
    if (bad) {
      assert.equal(await page.evaluate(() => events[1].type), "failure");
      assert.equal(await page.isVisible("main"), false);
    } else {
      await page.click("#boxes button:last-child");
      await page.click("#close");
      const notices = await page.evaluate(() => events);
      assert.deepEqual(
        notices.map((e) => e.type),
        ["boot", "ready", "choose", "close"],
      );
      const { type, ...move } = notices[2];
      await page.evaluate((move) => {
        document.dispatchEvent(
          new MessageEvent("message", { data: JSON.stringify({ ...move, correct: true }) }),
        );
      }, move);
      assert.equal(await page.isVisible("main"), false);
      assert.deepEqual(await page.evaluate(() => events), notices);
    }
  }
});
